"""Measure how good the system is, by comparing it with what a HUMAN saw.

Step 1 - run the system on a test clip and save its log:
    python run_camera.py --video clips/morning1.mp4 --camera CAM01 --log-csv results/morning1.csv

Step 2 - watch the same clip yourself and fill a ground-truth file (one row per minute):
    minute,true_vehicles_crossed,true_status,true_jam
    0,14,GREEN,0
    1,17,YELLOW,0
    2,9,RED,1
  * true_vehicles_crossed = vehicles you counted crossing the count line in that minute
  * true_status           = what YOU think the road was (GREEN/YELLOW/RED)
  * true_jam              = 1 if an officer was really needed in that minute
  (A template is in docs/templates/ground_truth_template.csv)

Step 3 - compare:
    python tools/evaluate.py --log results/morning1.csv --truth clips/morning1_truth.csv \
        --clip morning1 --time-of-day morning --weather clear

Every run adds one row to results/results_table.csv - that is your results table.
"""
import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
STATUSES = ["GREEN", "YELLOW", "RED"]


def episodes(flags):
    """Turn [0,1,1,0,1] into [(1,2),(4,4)] - start and end minute of each jam."""
    out, start = [], None
    for i, f in enumerate(flags):
        if f and start is None:
            start = i
        if not f and start is not None:
            out.append((start, i - 1))
            start = None
    if start is not None:
        out.append((start, len(flags) - 1))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True, help="CSV from run_camera.py --log-csv")
    ap.add_argument("--truth", required=True, help="your ground-truth CSV (per minute)")
    ap.add_argument("--clip", default="clip")
    ap.add_argument("--time-of-day", default="day", help="morning / noon / evening / night")
    ap.add_argument("--weather", default="clear", help="clear / rain / fog")
    ap.add_argument("--out", default=str(ROOT / "results" / "results_table.csv"))
    args = ap.parse_args()

    log = pd.read_csv(args.log)
    truth = pd.read_csv(args.truth)
    log["minute"] = (log["video_time_s"] // 60).astype(int)
    minutes = sorted(set(truth["minute"]) & set(log["minute"]))
    if not minutes:
        sys.exit("No overlapping minutes between the log and the ground truth.")
    truth = truth.set_index("minute").loc[minutes]

    # ---- 1) Counting accuracy -------------------------------------------
    # total_counted is cumulative -> vehicles in a minute = last value - previous minute's last value
    last = log.groupby("minute")["total_counted"].max().reindex(range(max(minutes) + 1)).ffill().fillna(0)
    per_min = last.diff().fillna(last.iloc[0])
    sys_counts = per_min.loc[minutes].values
    true_counts = truth["true_vehicles_crossed"].values
    total_true, total_sys = true_counts.sum(), sys_counts.sum()
    count_accuracy = 100 * (1 - abs(total_sys - total_true) / total_true) if total_true else float("nan")
    count_mae = float(abs(sys_counts - true_counts).mean())

    # ---- 2) Status accuracy ---------------------------------------------
    sys_status = log.groupby("minute")["status"].agg(lambda s: Counter(s).most_common(1)[0][0]).loc[minutes]
    status_acc = 100 * float((sys_status.values == truth["true_status"].values).mean())
    confusion = pd.crosstab(truth["true_status"], sys_status.values, rownames=["true"], colnames=["system"])

    # ---- 3) Alerts: false alarms, missed jams, delay ---------------------
    alerts = log[log["event"].fillna("").str.contains("ALERT")]["video_time_s"].tolist()
    jam_flags = truth["true_jam"].reindex(range(max(minutes) + 1)).fillna(0).astype(int).tolist()
    jams = episodes(jam_flags)
    false_alarms = 0
    for a in alerts:
        m = int(a // 60)
        # allow 1 minute tolerance at the edges of a jam
        if not any(s - 1 <= m <= e + 1 for s, e in jams):
            false_alarms += 1
    delays, missed = [], 0
    for s, e in jams:
        hits = [a for a in alerts if s * 60 <= a <= (e + 2) * 60]
        if hits:
            delays.append(hits[0] - s * 60)
        else:
            missed += 1
    far = 100 * false_alarms / len(alerts) if alerts else 0.0

    fps = float(log["processing_fps"].mean())
    row = {
        "clip": args.clip, "time_of_day": args.time_of_day, "weather": args.weather,
        "minutes": len(minutes), "true_vehicles": int(total_true), "system_vehicles": int(total_sys),
        "count_accuracy_pct": round(count_accuracy, 1), "count_mae_per_min": round(count_mae, 2),
        "status_accuracy_pct": round(status_acc, 1),
        "alerts": len(alerts), "false_alarms": false_alarms, "false_alarm_rate_pct": round(far, 1),
        "true_jams": len(jams), "missed_jams": missed,
        "avg_alert_delay_s": round(sum(delays) / len(delays), 1) if delays else "",
        "avg_processing_fps": round(fps, 1),
    }

    out = Path(args.out)
    out.parent.mkdir(exist_ok=True)
    new_file = not out.exists()
    with open(out, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new_file:
            w.writeheader()
        w.writerow(row)

    print("\nResults for", args.clip)
    for k, v in row.items():
        print(f"  {k:24} {v}")
    print("\nStatus confusion matrix (rows = truth, columns = system):")
    print(confusion.reindex(index=STATUSES, columns=STATUSES, fill_value=0))
    print(f"\nRow added to {out}")


if __name__ == "__main__":
    main()
