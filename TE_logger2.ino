/*
 * TE Signal Logger
 * Target: Arduino Uno R3 (16MHz, 2KB SRAM)
 * Signal: ~60Hz, ~620µs ON, ~16040µs OFF (post level-shift → 0–5V)
 * Output: /te_log.csv on FAT32 SD card
 *
 * Pin assignments:
 *   Pin 2  — TE signal input (INT0, post level-shift)
 *   Pin 10 — SD CS
 *   Pin 11 — SD MOSI
 *   Pin 12 — SD MISO
 *   Pin 13 — SD SCK
 */

#include <SPI.h>
#include <SD.h>

// ---------------------------------------------------------------------------
// Configuration
// ---------------------------------------------------------------------------
#define TE_PIN          2       // INT0
#define SD_CS_PIN       10
#define BAUD_RATE       115200  // FIX: was 9600 (macro was also never used in Serial.begin)

// Ring buffer — 8 bytes per record; 24 records = 192 bytes
// 24 records = ~400ms headroom at 60Hz, enough to absorb SD write latency spikes
#define BUF_SIZE        24

// Flush to SD every this many rows (keeps write calls cheap)
#define FLUSH_EVERY     60      // ~1 second of data

// Sentinel values written to CSV when an overflow/drop is detected
#define SENTINEL_TS     0UL
#define SENTINEL_ON     0UL
#define SENTINEL_OFF    0UL

// ---------------------------------------------------------------------------
// Ring buffer
// ---------------------------------------------------------------------------
struct Record {
  uint32_t on_us;
  uint32_t off_us;
};

static volatile Record  ringBuf[BUF_SIZE];
static volatile uint8_t bufHead = 0;   // ISR writes here
static volatile uint8_t bufTail = 0;   // main loop reads here
static volatile bool     overflow = false;

// Inline helpers — called only from main loop (interrupts disabled for peek)
static inline uint8_t bufCount() {
  uint8_t h, t;
  noInterrupts();
  h = bufHead; t = bufTail;
  interrupts();
  return (uint8_t)(h - t);          // wraps naturally on uint8 with BUF_SIZE≤256
}

static inline bool bufEmpty() { return bufCount() == 0; }

// ---------------------------------------------------------------------------
// ISR state
// ---------------------------------------------------------------------------
static volatile uint32_t lastRiseTime = 0;
static volatile uint32_t lastFallTime = 0;
static volatile bool      firstEdge   = true;

// ---------------------------------------------------------------------------
// ISR — fires on CHANGE (both edges)
// Keep this minimal: timestamp + buffer push only.
// ---------------------------------------------------------------------------
void teISR() {
  uint32_t now = micros();
  bool high = (PIND & (1 << PD2)) != 0;   // read pin 2 directly from port register

  if (firstEdge) {
    // Anchor timing; don't emit a record for the very first edge
    if (high)  lastRiseTime = now;
    else       lastFallTime = now;
    firstEdge = false;
    return;
  }

  if (high) {
    // Rising edge → OFF time just ended
    uint32_t off_us = now - lastFallTime;
    lastRiseTime = now;

    // Check if we have a pending complete record (on_us from previous cycle)
    // We emit a record on each falling edge instead — see below.
    // Here we just update rise time; record emitted on next fall.
    (void)off_us;  // will be captured on next falling edge context — see redesign below

  } else {
    // Falling edge → ON time just ended; we now have both durations
    uint32_t on_us  = now - lastRiseTime;
    uint32_t off_us = lastRiseTime - lastFallTime;  // OFF time preceding this ON pulse
    lastFallTime = now;

    uint8_t next = (bufHead + 1) % BUF_SIZE;
    if (next == bufTail) {
      // Buffer full — set overflow flag, drop this sample
      overflow = true;
    } else {
      ringBuf[bufHead].on_us  = on_us;
      ringBuf[bufHead].off_us = off_us;
      bufHead = next;
    }
  }
}

// ---------------------------------------------------------------------------
// Globals
// ---------------------------------------------------------------------------
static File     logFile;
static uint32_t writeCount   = 0;
static uint32_t dropCount    = 0;
static uint32_t startMs      = 0;

// ---------------------------------------------------------------------------
// SD helpers
// ---------------------------------------------------------------------------
bool openLogFile() {
  // FIX: replaced SD.exists() + SD.remove() with blind SD.remove() to avoid
  // filesystem lock hang. SD.remove() is a safe no-op if file doesn't exist,
  // and avoids the internal SD.open() call that SD.exists() makes.
  Serial.println(F("openLogFile: removing any existing file..."));
  SD.remove("te_log.csv");
  delay(50);   // let FAT finish the remove before next FS op

  Serial.println(F("openLogFile: opening file..."));
  logFile = SD.open("te_log.csv", FILE_WRITE);
  if (!logFile) {
    Serial.println(F("ERROR: Cannot open te_log.csv"));
    Serial.println(F("  - Check SD card is FAT32"));
    Serial.println(F("  - Check CS pin wiring (pin 10)"));
    Serial.println(F("  - Try power-cycling the SD module"));
    return false;
  }
  Serial.println(F("openLogFile: success"));
  return true;
}

void writeHeader() {
  logFile.println(F("timestamp_ms,on_us,off_us"));
  logFile.flush();
}

// Write one CSV row. ts_ms is millis() offset from startMs.
void writeRow(uint32_t ts_ms, uint32_t on_us, uint32_t off_us) {
  // Avoid String class — use print chaining to keep SRAM low
  logFile.print(ts_ms);
  logFile.print(',');
  logFile.print(on_us);
  logFile.print(',');
  logFile.println(off_us);
  writeCount++;

  if (writeCount % FLUSH_EVERY == 0) {
    logFile.flush();
  }
}

// ---------------------------------------------------------------------------
// Serial dump command — send 'd' over Serial to dump CSV to serial port
// Logging is paused during dump.
// ---------------------------------------------------------------------------
void serialDump() {
  detachInterrupt(digitalPinToInterrupt(TE_PIN));
  logFile.flush();
  logFile.close();

  Serial.println(F("--- BEGIN CSV DUMP ---"));
  File f = SD.open("te_log.csv", FILE_READ);
  if (!f) {
    Serial.println(F("ERROR: Cannot open file for dump"));
  } else {
    while (f.available()) {
      // Stream 32 bytes at a time
      char chunk[32];
      int n = f.read(chunk, sizeof(chunk));
      if (n > 0) Serial.write(chunk, n);
    }
    f.close();
  }
  Serial.println(F("--- END CSV DUMP ---"));

  // Reopen for continued logging
  if (!openLogFile()) {
    Serial.println(F("FATAL: Could not reopen log after dump. Halting."));
    while (1);
  }
  attachInterrupt(digitalPinToInterrupt(TE_PIN), teISR, CHANGE);
}

// ---------------------------------------------------------------------------
// setup
// ---------------------------------------------------------------------------
void setup() {
  Serial.begin(BAUD_RATE);  // FIX: now uses BAUD_RATE macro (was hardcoded 9600)
  while (!Serial);

  Serial.println(F("TE Signal Logger — starting up"));

  Serial.print(F("Initializing SD card... "));
  if (!SD.begin(SD_CS_PIN)) {
    Serial.println(F("FAILED. Check wiring and card. Halting."));
    while (1);
  }
  Serial.println(F("OK"));

  // FIX: added delay(100) after SD.remove("test.tmp") so the FAT directory
  // entry is fully committed before openLogFile() makes the next FS call.
  {
    File t = SD.open("test.tmp", FILE_WRITE);
    if (!t) {
      Serial.println(F("Write test FAILED — check card/wiring. Halting."));
      while (1);
    }
    t.close();
    SD.remove("test.tmp");
    delay(100);   // let FAT finish the remove before openLogFile()
    Serial.println(F("Write test OK"));
  }

  if (!openLogFile()) {
    while (1);
  }
  Serial.println(F("Log file opened: te_log.csv"));
  writeHeader();
  Serial.println(F("Header written."));
  Serial.println(F("Send 'd' over Serial to dump CSV. Logging starts in 2s..."));

  delay(2000);   // Allow SD init to settle before ISR fires

  startMs = millis();
  attachInterrupt(digitalPinToInterrupt(TE_PIN), teISR, CHANGE);
  Serial.println(F("Logging started."));
}

// ---------------------------------------------------------------------------
// loop
// ---------------------------------------------------------------------------
void loop() {
  // --- Handle serial commands ---
  if (Serial.available()) {
    char c = Serial.read();
    if (c == 'd' || c == 'D') {
      serialDump();
    }
  }

  // --- Drain ring buffer to SD ---
  while (!bufEmpty()) {
    // Atomically read tail record
    noInterrupts();
    uint8_t tail    = bufTail;
    uint32_t on_us  = ringBuf[tail].on_us;
    uint32_t off_us = ringBuf[tail].off_us;
    bufTail = (tail + 1) % BUF_SIZE;
    interrupts();

    uint32_t ts_ms = millis() - startMs;
    writeRow(ts_ms, on_us, off_us);
  }

  // --- Handle overflow: write sentinel row, report on serial ---
  if (overflow) {
    noInterrupts();
    overflow = false;
    interrupts();

    dropCount++;
    uint32_t ts_ms = millis() - startMs;
    writeRow(SENTINEL_TS + ts_ms, SENTINEL_ON, SENTINEL_OFF);
    // on_us=0, off_us=0 is the sentinel signature.

    Serial.print(F("WARNING: Buffer overflow #"));
    Serial.println(dropCount);
  }

  // --- Periodic heartbeat to Serial (every ~5 seconds) ---
  static uint32_t lastHeartbeat = 0;
  uint32_t now = millis();
  if (now - lastHeartbeat >= 5000UL) {
    lastHeartbeat = now;
    uint32_t elapsed = (now - startMs) / 1000UL;
    Serial.print(F("Uptime: "));
    Serial.print(elapsed);
    Serial.print(F("s | Rows: "));
    Serial.print(writeCount);
    Serial.print(F(" | Drops: "));
    Serial.println(dropCount);
  }
}