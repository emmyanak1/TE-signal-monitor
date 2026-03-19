# plot_eye_diagram.py

Generates an eye diagram figure from PWM signal timing data captured as a CSV.

---

## Usage

```bash
python3 plot_eye_diagram.py signal.csv
python3 plot_eye_diagram.py signal.csv --output eye_diagram.png
python3 plot_eye_diagram.py signal.csv --title "Board A — Pre-update"
python3 plot_eye_diagram.py signal.csv --title "Board A — Pre-update" --output eye_before.png
```

| Argument | Required | Description |
|---|---|---|
| `input_file` | Yes | Path to input CSV file |
| `--output` | No | Path to save the figure (e.g. `eye_diagram.png`). If omitted, displays interactively. |
| `--title` | No | Override the figure title. Default: `"TE Signal over X hours"` |

Figures are saved at 150 dpi with `bbox_inches='tight'`.

---

## Input Format

CSV file with three columns:

| Column | Type | Description |
|---|---|---|
| `timestamp_ms` | integer | Timestamp in milliseconds |
| `on_us` | integer | Signal ON duration in microseconds |
| `off_us` | integer | Signal OFF duration in microseconds |

Each row represents one PWM pulse cycle.

**Example (`signal.csv`):**
```
timestamp_ms,on_us,off_us
33,612,16004
50,612,16004
66,608,16004
83,612,16004
```

---

## Dependencies

```bash
pip install pandas matplotlib
```

---

## Output — Pulse Eye Diagram (Zoomed to Blanking Pulse)

All pulses are overlaid with their rising edges aligned at t = 0. The x-axis is zoomed to `[-50 µs, ref_on + 50 µs]` so only the blanking pulse region is visible. Jitter appears as horizontal spread at the falling edge.

### Pulse rendering

- **Dark blue solid line** — reference pulse (first row), always drawn
- **Light blue dotted lines** — subsequent pulses, selectively plotted (see below)
- **Wrapped stub** — for pulses whose period deviation places the previous frame's rising edge within the ±50 µs pre-pad window, a stub waveform is drawn showing the tail of the prior frame, plus a horizontal dotted line at 5V connecting the stub tops across the pre-pad window

### Selective plotting

To keep the plot readable on large datasets, subsequent pulses are filtered before plotting:

| Condition | Behaviour |
|---|---|
| `fall_dev == 0` | Skipped entirely — reference-level pulses are not plotted |
| `fall_dev` count < 10 (outlier) | All matching rows plotted |
| `fall_dev` count ≥ 10 (common) | Up to 100 evenly spaced rows plotted |
| `rise_dev` count < 10 (outlier) | All matching rows plotted (ensures stubs align with the Frame Time Diff arrow) |

### Annotations

| Annotation | Color | Position | What it shows |
|---|---|---|---|
| Max Blanking Period Diff | Red | Near falling edge | Horizontal spread of falling edge positions across all pulses (µs) |
| Max Frame Time Diff | Orange | Near t = 0 | Spread of period deviations — how much earlier/later the next rising edge arrives (µs); drawn with endcap ticks |
| Frame Rate | Gray box | Center of plot (~300 µs) | Min / Mean / Max frame rate in Hz across all rows |

---

## How jitter is calculated

```
ref_on     = on_us of the first row
ref_period = on_us + off_us of the first row

fall_deviations[i] = on_us[i] - ref_on          # falling edge offset per pulse
rise_deviations[i] = period[i] - ref_period      # period deviation per pulse

blanking_range_us  = max(fall_positions) - min(fall_positions)
frame_range_us     = max(rise_deviations) - min(rise_deviations)
```

`fall_positions` accounts for the previous frame's period drift:
```
fall_positions[0] = on_us[0]
fall_positions[i] = rise_deviations[i-1] + on_us[i]   for i > 0
```

---

## Debug Output

Printed to stdout before the plot renders:

```
=== Eye Diagram Debug ===
Reference pulse: on_us=612, period=16616

--- Unique on_us values and counts ---
  on_us=608:    1 row  ← would produce fall_dev=-4
    timestamp_ms=66, on_us=608, off_us=16004
  on_us=612:    3 rows ← reference (fall_dev=0)

--- Unique period values and counts ---
  period=16612:    1 row  ← would produce rise_dev=-4
    timestamp_ms=66, on_us=608, off_us=16004
  period=16616:    3 rows ← reference (rise_dev=0)

--- Per-row deviations (first 20 rows shown) ---
Row  0: on_us=612, period=16616, fall_dev=   0 µs, rise_dev=   0 µs
...

--- Summary ---
fall_deviations unique values: {-4: 1, 0: 3}
rise_deviations unique values: {-4: 1, 0: 3}
Max Blanking Period Diff: min=-4 µs, max=0 µs, range=4 µs
Max Frame Time Diff:      min=-4 µs, max=0 µs, range=4 µs
Frame Rate: min=60.22 Hz, mean=60.23 Hz, max=60.23 Hz
```

- Unique value counts for `on_us` and `period` are printed first so outliers are immediately visible
- Individual rows are printed under each unique value only when that value appears **fewer than 10 times**
- Per-row deviation detail is capped at the first 20 rows to avoid flooding the terminal on large datasets
