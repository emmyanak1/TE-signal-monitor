#!/usr/bin/env python3
"""
Eye diagram generator for PWM signal timing data.

Usage:
    python plot_eye_diagram.py signal.csv
    python plot_eye_diagram.py signal.csv --output eye_diagram.png
"""

import argparse
from collections import Counter
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.lines as mlines

PRE_PAD  = 50  # µs of flat-low before the rising edge
POST_PAD = 50  # µs of flat-low after the falling edge of the reference pulse


def build_pulse(on_us):
    """Return (x, y) for a single square-wave pulse aligned at t=0."""
    x = [-PRE_PAD, 0, 0, on_us, on_us, on_us + POST_PAD]
    y = [0,        0, 5, 5,     0,     0               ]
    return x, y


def main():
    parser = argparse.ArgumentParser(
        description="Generate a PWM eye diagram from CSV data."
    )
    parser.add_argument("input_file", help="Path to input CSV file")
    parser.add_argument(
        "--output", default=None,
        help="Path to save output image (e.g. eye_diagram.png)",
    )
    parser.add_argument(
        "--title", default=None,
        help="Override the figure title (default: 'TE Signal over X hours')",
    )
    args = parser.parse_args()

    df = pd.read_csv(args.input_file)
    n_rows = len(df)

    # ── Reference values (first row) ────────────────────────────────────────
    ref_on     = int(df["on_us"].iloc[0])
    ref_period = int(df["on_us"].iloc[0] + df["off_us"].iloc[0])

    # ── Deviations ───────────────────────────────────────────────────────────
    period_us       = df["on_us"] + df["off_us"]
    fall_deviations = (df["on_us"] - ref_on).tolist()
    rise_deviations = (period_us - ref_period).tolist()

    # Falling edge absolute positions accounting for cumulative period drift.
    # For each pulse i, the rising edge arrives at sum of previous period deviations;
    # the falling edge lands at that offset + on_us[i].
    # Row 0 has no prior period drift, so fall_position[0] = on_us[0] = ref_on.
    fall_positions = []
    cumulative_rise_dev = 0
    for i in range(n_rows):
        if i > 0:
            cumulative_rise_dev = rise_deviations[i - 1]
        fall_positions.append(cumulative_rise_dev + int(df["on_us"].iloc[i]))

    x_fall_min = min(fall_positions)
    x_fall_max = max(fall_positions)
    blanking_range_us = x_fall_max - x_fall_min

    frame_x_left  = min(rise_deviations)
    frame_x_right = max(rise_deviations)
    frame_range_us = frame_x_right - frame_x_left

    # ── Frame rate stats ─────────────────────────────────────────────────────
    freq_hz   = 1.0 / (period_us * 1e-6)
    freq_min  = round(freq_hz.min(),  2)
    freq_mean = round(freq_hz.mean(), 2)
    freq_max  = round(freq_hz.max(),  2)

    # ── Duration ─────────────────────────────────────────────────────────────
    duration_hours = round(
        (df["timestamp_ms"].max() - df["timestamp_ms"].min()) / 3_600_000, 2
    )

    # ── Debug output ─────────────────────────────────────────────────────────
    print("=== Eye Diagram Debug ===")
    print(f"Reference pulse: on_us={ref_on}, period={ref_period}")

    print("\n--- Unique on_us values and counts ---")
    on_counts = df["on_us"].value_counts().sort_index()
    for val, cnt in on_counts.items():
        dev   = int(val) - ref_on
        tag   = " ← reference (fall_dev=0)" if dev == 0 else f" ← would produce fall_dev={dev:+d}"
        label = "rows" if cnt != 1 else "row "
        print(f"  on_us={int(val)}: {cnt:4d} {label}{tag}")
        if cnt < 10:
            for _, r in df[df["on_us"] == val].iterrows():
                print(f"    timestamp_ms={int(r['timestamp_ms'])}, on_us={int(r['on_us'])}, off_us={int(r['off_us'])}")

    print("\n--- Unique period values and counts ---")
    period_counts = period_us.value_counts().sort_index()
    for val, cnt in period_counts.items():
        dev   = int(val) - ref_period
        tag   = " ← reference (rise_dev=0)" if dev == 0 else f" ← would produce rise_dev={dev:+d}"
        label = "rows" if cnt != 1 else "row "
        print(f"  period={int(val)}: {cnt:4d} {label}{tag}")
        if cnt < 10:
            for _, r in df[period_us == val].iterrows():
                print(f"    timestamp_ms={int(r['timestamp_ms'])}, on_us={int(r['on_us'])}, off_us={int(r['off_us'])}")

    print(f"\n--- Per-row deviations (first 20 rows shown) ---")
    limit = min(20, n_rows)
    for i in range(limit):
        row = df.iloc[i]
        p   = int(row["on_us"] + row["off_us"])
        fd  = fall_deviations[i]
        rd  = rise_deviations[i]
        print(f"Row {i:2d}: on_us={int(row['on_us'])}, period={p}, "
              f"fall_dev={fd:4d} µs, rise_dev={rd:4d} µs")
    if n_rows > 20:
        print(f"... (showing first 20 of {n_rows} rows)")

    fall_counts = dict(sorted(Counter(fall_deviations).items()))
    rise_counts = dict(sorted(Counter(rise_deviations).items()))

    print("\n--- Summary ---")
    print(f"fall_deviations unique values: {fall_counts}")
    print(f"rise_deviations unique values: {rise_counts}")
    print(f"Max Blanking Period Diff: "
          f"min={x_fall_min - ref_on} µs, max={x_fall_max - ref_on} µs, "
          f"range={blanking_range_us} µs")
    print(f"Max Frame Time Diff:      "
          f"min={frame_x_left} µs, max={frame_x_right} µs, "
          f"range={frame_range_us} µs")
    print(f"Frame Rate: min={freq_min} Hz, mean={freq_mean} Hz, max={freq_max} Hz")
    print()

    # ── Figure ───────────────────────────────────────────────────────────────
    fig, ax_a = plt.subplots(1, 1, figsize=(14, 5))
    fig.suptitle(
        args.title if args.title else f"TE Signal over {duration_hours} hours",
        fontsize=13, fontweight="bold",
    )

    # ═══════════════════════════════════════════════════════════════════════
    # PLOT A — Zoomed Pulse Eye Diagram
    # ═══════════════════════════════════════════════════════════════════════

    # Determine which subsequent rows to plot:
    #   - fall_dev == 0: skip entirely
    #   - fall_dev count < OUTLIER_THRESHOLD: plot all (true outliers)
    #   - everything else: plot up to MAX_SAMPLE evenly spaced rows
    OUTLIER_THRESHOLD = 10
    MAX_SAMPLE        = 100

    fall_dev_series = df["on_us"] - ref_on
    fall_dev_counts = Counter(fall_dev_series.tolist())
    rise_dev_series = period_us - ref_period
    rise_dev_counts = Counter(rise_dev_series.tolist())

    plot_indices = set()
    for dev_val, cnt in fall_dev_counts.items():
        if dev_val == 0:
            continue
        matching = list(df.index[fall_dev_series == dev_val])
        if cnt < OUTLIER_THRESHOLD:
            plot_indices.update(matching)
        else:
            step = max(1, cnt // MAX_SAMPLE)
            plot_indices.update(matching[::step])

    # Also include rise-deviation outliers so stubs align with the frame-time arrow
    for dev_val, cnt in rise_dev_counts.items():
        if dev_val == 0 or cnt >= OUTLIER_THRESHOLD:
            continue
        matching = list(df.index[rise_dev_series == dev_val])
        plot_indices.update(matching)

    # Subsequent pulses first so the reference renders on top
    for i, row in df.iloc[1:].iterrows():
        if i not in plot_indices:
            continue
        x, y = build_pulse(row["on_us"])
        ax_a.plot(x, y, color="#6aafd2", linestyle=":", linewidth=1.0,
                  alpha=0.5, zorder=2)

        # Wrapped rising edge stub from previous frame
        rise_offset = (df["on_us"].iloc[i] + df["off_us"].iloc[i]) - ref_period
        if -PRE_PAD <= rise_offset <= PRE_PAD and rise_offset != 0:
            if rise_offset < 0:
                # Previous frame's rising edge arrived early
                t_stub = [rise_offset, rise_offset, 0]
                v_stub = [0,           5,           5]
            else:
                # Previous frame's rising edge arrived late
                t_stub = [0, rise_offset, rise_offset]
                v_stub = [5, 5,           0           ]
            ax_a.plot(t_stub, v_stub, color="#6aafd2", linestyle=":",
                      linewidth=1.0, alpha=0.5, zorder=2)
            # Horizontal high-rail connecting the stub tops across the pre-pad window
            ax_a.plot([-PRE_PAD, 0], [5, 5], color="#6aafd2", linestyle=":",
                      linewidth=1.0, alpha=0.5, zorder=2)

    # Reference pulse last, on top
    ref_x, ref_y = build_pulse(ref_on)
    ax_a.plot(ref_x, ref_y, color="#003f7f", linestyle="-", linewidth=1.5,
              alpha=1.0, zorder=3)

    # Axes
    ax_a.set_title(f"TE Pulses Over {duration_hours} Hours (Zoomed to Blanking Pulse)", fontsize=11)
    ax_a.set_xlabel("Time (µs)", fontsize=10)
    ax_a.set_ylabel("Voltage", fontsize=10)
    ax_a.set_yticks([0, 5])
    ax_a.set_yticklabels(["0", "5V"])
    ax_a.set_xlim(-PRE_PAD, ref_on + POST_PAD)
    ax_a.set_ylim(-0.5, 6.5)
    ax_a.grid(axis="x", linestyle="--", alpha=0.25)

    # ── Annotation 1: Max Blanking Period Diff (red, falling edge) ──────────
    y_blanking = 5.2
    if x_fall_min != x_fall_max:
        ax_a.annotate(
            "",
            xy=(x_fall_max, y_blanking),
            xytext=(x_fall_min, y_blanking),
            arrowprops=dict(arrowstyle="<->", color="red", lw=1.5),
        )
    else:
        ax_a.plot(x_fall_min, y_blanking, marker="|",
                  color="red", markersize=8, markeredgewidth=1.5)

    ax_a.text(
        (x_fall_min + x_fall_max) / 2, y_blanking + 0.15,
        f"Max Blanking Period Diff = {blanking_range_us} µs",
        ha="center", va="bottom", fontsize=9, color="red",
        bbox=dict(boxstyle="round,pad=0.2", facecolor="white",
                  edgecolor="red", alpha=0.9),
    )

    # ── Annotation 2: Max Frame Time Diff (orange, near rising edge at t=0) ─
    y_frame = 5.2
    if frame_x_left != frame_x_right:
        ax_a.annotate(
            "",
            xy=(frame_x_right, y_frame),
            xytext=(frame_x_left, y_frame),
            arrowprops=dict(arrowstyle="<->", color="orange", lw=2.0),
        )
        for x_tick in [frame_x_left, frame_x_right]:
            ax_a.plot([x_tick, x_tick], [y_frame - 0.15, y_frame + 0.15],
                      color="orange", lw=2.0)
    else:
        ax_a.plot(frame_x_left, y_frame, marker="|",
                  color="orange", markersize=8, markeredgewidth=1.5)

    ax_a.text(
        (frame_x_left + frame_x_right) / 2, y_frame + 0.15,
        f"Max Frame Time Diff = {frame_range_us} µs",
        ha="center", va="bottom", fontsize=9, color="orange",
        bbox=dict(boxstyle="round,pad=0.2", facecolor="white",
                  edgecolor="orange", alpha=0.9),
    )

    # ── Annotation 3: Frame Rate (multi-line, lower-left) ───────────────────
    frame_rate_text = (
        "Frame Rate:\n"
        f"  Min:  {freq_min:.2f} Hz\n"
        f"  Mean: {freq_mean:.2f} Hz\n"
        f"  Max:  {freq_max:.2f} Hz"
    )
    ax_a.text(
        300, 2.5,
        frame_rate_text,
        ha="center", va="bottom", fontsize=9, color="#333333",
        fontfamily="monospace",
        bbox=dict(boxstyle="round,pad=0.4", facecolor="white",
                  edgecolor="lightgray", alpha=0.9),
    )

    # ── Legend ───────────────────────────────────────────────────────────────
    legend_ref = mlines.Line2D([], [], color="#003f7f", linestyle="-",
                               linewidth=1.5, label="Reference pulse")
    legend_sub = mlines.Line2D([], [], color="#6aafd2", linestyle=":",
                               linewidth=1.0, label="Subsequent pulses")
    ax_a.legend(handles=[legend_ref, legend_sub], fontsize=8, loc="upper right")

    # ── Output ───────────────────────────────────────────────────────────────
    plt.tight_layout()

    if args.output:
        fig.savefig(args.output, dpi=150, bbox_inches="tight")
        print(f"Saved to {args.output}")
    else:
        plt.show()


if __name__ == "__main__":
    main()
