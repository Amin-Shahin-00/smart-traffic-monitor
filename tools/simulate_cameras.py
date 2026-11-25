"""Simulate all cameras so you can demo the dashboard without real videos.

    python tools/simulate_cameras.py --history-days 14     # fill 2 weeks of past data (for stats + prediction)
    python tools/simulate_cameras.py --live                # live fake data; one road gets an "incident"
    python tools/simulate_cameras.py --live --telegram     # also send the alerts to Telegram

IMPORTANT for the competition: simulated data is ONLY for demonstrating the
software. Your results section must use REAL measurements from real videos.
"""
import argparse
import math
import random
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic import storage                                          # noqa: E402
from traffic.alerts import AlertTimer, TelegramNotifier, build_message  # noqa: E402
from traffic.config import load_config                               # noqa: E402
from traffic.congestion import CongestionMonitor, GREEN               # noqa: E402
from traffic.predictor import synthetic_readings                     # noqa: E402
from traffic.reporter import Reporter                                # noqa: E402


def fake_snapshot(camera, status):
    """A placeholder image (a real camera would send a blurred photo)."""
    img = np.full((360, 640, 3), 60, np.uint8)
    cv2.rectangle(img, (0, 250), (640, 360), (90, 90, 90), -1)
    for i in range(8):   # little "cars" in a queue
        x = 30 + i * 75
        cv2.rectangle(img, (x, 270), (x + 60, 310), (40, 40, 200) if i % 2 else (200, 120, 40), -1)
    cv2.putText(img, f"SIMULATED - {camera['name']}", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    cv2.putText(img, f"status {status}  {datetime.now():%H:%M:%S}", (20, 90),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 2)
    return cv2.imencode(".jpg", img)[1].tobytes()


def base_occupancy(hour):
    """Typical occupancy for the time of day (two rush hours)."""
    return 12 + 55 * math.exp(-((hour - 8) ** 2) / 1.2) + 50 * math.exp(-((hour - 15.5) ** 2) / 2.5)


def live(cfg, use_telegram, skip=()):
    reporter = Reporter(cfg, "direct")
    telegram = TelegramNotifier(cfg["telegram"]) if use_telegram else None
    # Short timers so you can see an alert during a demo
    cfg["alerts"].update(red_minutes=20 / 60, yellow_rising_minutes=40 / 60, cooldown_minutes=2,
                         resolved_after_seconds=15)
    # Cameras fed by a real video (run_camera.py) are skipped so they aren't overwritten
    cams = [c for c in cfg["cameras"] if c["id"] not in skip]
    monitors = {c["id"]: CongestionMonitor(cfg["congestion"]) for c in cams}
    timers = {c["id"]: AlertTimer(cfg["alerts"]) for c in cams}
    occ = {c["id"]: base_occupancy(datetime.now().hour) for c in cams}
    incident_cam = cams[1]["id"]
    ambulance_cam = cams[min(3, len(cams) - 1)]["id"]     # works with fewer cameras too (--skip)
    start = time.time()
    print(f"Live simulation running. Incident on {incident_cam} from 20 s to 110 s. Ctrl+C to stop.")
    try:
        while True:
            t = time.time() - start
            for cam in cams:
                cid = cam["id"]
                target = base_occupancy(datetime.now().hour + datetime.now().minute / 60)
                incident = cid == incident_cam and 20 <= t <= 110
                if incident:
                    target = 80          # road blocked
                # move slowly toward the target, with noise
                occ[cid] += 0.25 * (target - occ[cid]) + random.gauss(0, 3)
                occ[cid] = max(0, min(100, occ[cid]))
                speed = max(1, 60 - 0.7 * occ[cid] + random.gauss(0, 3))
                n = int(occ[cid] / 3)
                status, values = monitors[cid].update(t, occ[cid], speed, n)
                cause = None
                if status != GREEN:
                    cause = ({"label": "Stopped / broken-down vehicle", "confidence": 0.75,
                              "evidence": "car #12 not moving for 85 s while traffic passes"}
                             if incident else
                             {"label": "Heavy traffic volume", "confidence": 0.8, "evidence": ""})
                timer = timers[cid]
                for ev in timer.update(t, status, values["rising"]):
                    text = build_message(ev, cam, values, cause if ev["type"] != "RESOLVED" else None)
                    jpg = None if ev["type"] == "RESOLVED" else fake_snapshot(cam, status)
                    sent = telegram.send(text, jpg, cam["lat"], cam["lon"]) if telegram else False
                    print(f"[{cid}] {ev['type']} - {status}")
                    reporter.send("alert", {"camera_id": cid, "type": ev["type"], "ts": time.time(),
                                            "status": ev["status"], "duration_s": ev["duration_s"],
                                            "cause": cause["label"] if cause else None,
                                            "cause_confidence": cause["confidence"] if cause else None,
                                            "message": text, "sent_ok": sent}, snapshot_jpg=jpg)
                problem = timer.problem.since
                reporter.send("reading", {
                    "camera_id": cid, "ts": time.time(), "status": status, "vehicles": n,
                    "avg_speed": values["avg_speed"], "occupancy": values["occupancy"],
                    "flow_per_min": n * 1.2, "condition": "day",
                    "problem_since": start + problem if problem is not None else None,
                    "cause": cause["label"] if cause else None,
                    "emergency": cid == ambulance_cam and 60 <= t <= 75,   # a short ambulance event
                    "light_mode": "EMERGENCY" if (cid == ambulance_cam and 60 <= t <= 75) else "ADAPTIVE"})
            time.sleep(2)
    except KeyboardInterrupt:
        print("stopped")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--history-days", type=int, default=0, help="generate this many days of past data")
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--telegram", action="store_true")
    ap.add_argument("--skip", default="", help="camera ids fed by real video, e.g. CAM01,CAM02")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    cfg = load_config()

    if args.history_days:
        rows = synthetic_readings([c["id"] for c in cfg["cameras"]], days=args.history_days)
        storage.save_readings_bulk(cfg["database"], rows)
        print(f"Added {len(rows)} simulated readings ({args.history_days} days) to {cfg['database']}")
    if args.live:
        live(cfg, args.telegram, skip=[s.strip() for s in args.skip.split(",") if s.strip()])
    if not args.history_days and not args.live:
        ap.print_help()


if __name__ == "__main__":
    main()
