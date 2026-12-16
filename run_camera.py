"""Run the AI traffic monitor on ONE camera (video file, webcam or IP camera).

Examples:
    python run_camera.py --video samples/traffic.mp4 --camera CAM01 --show
    python run_camera.py --video 0 --camera CAM02                 (webcam)
    python run_camera.py --video rtsp://user:pass@192.168.1.20/stream --camera CAM03
    python run_camera.py --video test.mp4 --camera CAM01 --log-csv results/test1.csv

What happens to every frame:
    1. check light/weather  -> enhance if night or fog
    2. YOLO detects + tracks vehicles -> count + speed
       2b. every vehicle: crash, near miss, weaving, wrong way, speeding,
           harsh braking -> incident to the police RIGHT AWAY
    3. occupancy + speed -> GREEN / YELLOW / RED
    4. if not green -> guess the cause
    5. look for emergency vehicles -> priority green
    6. alert timer -> Telegram message (blurred snapshot) if the jam lasts
    7. every few seconds -> send the NUMBERS to the dashboard
The video itself is never saved.
"""
import argparse
import csv
import os
import sys
import time

import cv2

from traffic import conditions, privacy
from traffic.alerts import AlertTimer, TelegramNotifier, build_message
from traffic.behavior import BehaviorMonitor, vehicle_list
from traffic.causes import detect_cause
from traffic.config import camera_info, load_config
from traffic.congestion import GREEN, CongestionMonitor
from traffic.detector import VehicleDetector
from traffic.emergency import EmergencyDetector
from traffic.incidents import IncidentNotifier
from traffic.live_stream import LiveStream
from traffic.overlay import draw_overlay
from traffic.recording import Recorder
from traffic.reporter import Reporter
from traffic.storage import purge_old_snapshots
from traffic.traffic_light import TrafficLightController


def scale_coordinates(cfg, s):
    """The site's pixel coordinates were measured on the full-size video.
    When we shrink the frames by `s`, shrink the coordinates the same way."""
    def pts(points):
        return [[round(x * s), round(y * s)] for x, y in points] if points else points
    cfg["congestion"]["road_polygon"] = pts(cfg["congestion"]["road_polygon"])
    cfg["congestion"]["count_line"] = pts(cfg["congestion"].get("count_line"))
    cfg["calibration"]["image_points"] = pts(cfg["calibration"].get("image_points"))
    # one pixel now covers more road
    cfg["calibration"]["meters_per_pixel"] = cfg["calibration"].get("meters_per_pixel", 0.05) / s


def open_source(source):
    """Open a video file, webcam number, or stream URL."""
    return cv2.VideoCapture(int(source) if source.isdigit() else source)


def main():
    ap = argparse.ArgumentParser(description="AI traffic monitor - one camera")
    ap.add_argument("--video", required=True, help="video file, webcam number, or rtsp:// url")
    ap.add_argument("--camera", default="CAM01", help="camera id from config.yaml")
    ap.add_argument("--config", default=None)
    ap.add_argument("--site", default=None,
                    help="per-camera settings file, e.g. sites/poland_morning.yaml")
    ap.add_argument("--preview-dir", default=None,
                    help="save a blurred, annotated frame every 10 s here (for checking + slides)")
    ap.add_argument("--show", action="store_true", help="show a live window (press q to quit)")
    ap.add_argument("--log-csv", default=None, help="write one row per second for testing")
    ap.add_argument("--mode", choices=["direct", "server"], default="direct",
                    help="direct = write to local DB, server = send to dashboard URL")
    ap.add_argument("--fast-alerts", action="store_true",
                    help="demo: alert after 20 s instead of minutes")
    ap.add_argument("--stream-port", type=int, default=None,
                    help="serve a blurred live view for officers on this port (e.g. 8081)")
    ap.add_argument("--stream-host", default="127.0.0.1",
                    help="127.0.0.1 = this computer only; 0.0.0.0 = reachable by the server (edge device)")
    ap.add_argument("--stream-url", default=None,
                    help="address the DASHBOARD SERVER uses to reach the stream "
                         "(default http://127.0.0.1:<port>/stream.mjpg)")
    ap.add_argument("--loop", action="store_true", help="demo: replay the video file forever")
    ap.add_argument("--realtime", action="store_true",
                    help="demo: play a video file at normal speed, like a live camera")
    ap.add_argument("--record", default=None, metavar="DIR",
                    help="analyse a video file once and save the results for tools/replay_camera.py "
                         "(nothing is sent to the dashboard or Telegram)")
    args = ap.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")   # emoji-safe printing on Windows

    cfg = load_config(args.config, args.site)
    if args.fast_alerts:
        cfg["alerts"].update(red_minutes=20 / 60, yellow_rising_minutes=30 / 60, cooldown_minutes=1)
    cam = camera_info(cfg, args.camera)
    det_cfg, priv = cfg["detection"], cfg["privacy"]

    cap = open_source(args.video)
    is_file = os.path.isfile(args.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    if not cap.isOpened():
        sys.exit(f"Could not open video source: {args.video}")

    # Big videos (e.g. 4K) are shrunk before processing: YOLO works at 640 px anyway, and
    # decoding + blurring 4K frames is very slow on small computers.
    width = cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0
    scale = min(1.0, det_cfg.get("max_input_width", 1280) / width) if width else 1.0
    if scale < 1.0:
        scale_coordinates(cfg, scale)
        print(f"Video is {int(width)} px wide -> processing at {int(width * scale)} px")

    print(f"Loading YOLO model {det_cfg['model']} ...")
    detector = VehicleDetector(cfg)
    congestion = CongestionMonitor(cfg["congestion"])
    timer = AlertTimer(cfg["alerts"])
    telegram = TelegramNotifier(cfg["telegram"])
    emergency = EmergencyDetector(cfg["emergency"]) if cfg["emergency"]["enabled"] else None
    light = TrafficLightController(cfg["traffic_light"], cfg["emergency"]["priority_hold_seconds"])
    reporter = Reporter(cfg, mode=args.mode)
    recorder = None
    if args.record:
        if not is_file:
            sys.exit("--record needs a video file")
        args.loop = args.realtime = False
        recorder = reporter = Recorder(args.record, cam["id"])
        telegram.send = lambda *a, **k: False      # a recording never messages the police

    # Live view for officers (only works while somebody is watching - see traffic/live_stream.py)
    stream, stream_url = None, None
    if args.stream_port:
        stream = LiveStream(args.stream_port, args.stream_host).start()
        stream_url = args.stream_url or f"http://127.0.0.1:{args.stream_port}/stream.mjpg"
    dashboard_url = cfg["server"].get("public_url") or cfg["server"]["url"]
    live_url = f"{dashboard_url}/officer?camera={cam['id']}"

    # Per-vehicle checks: crash, near miss, weaving, wrong way, speeding, harsh braking
    beh_cfg = cfg.get("behavior", {})
    behavior = BehaviorMonitor(beh_cfg, cfg["causes"]["stopped_speed_kmh"]) \
        if beh_cfg.get("enabled", True) else None
    incident_notifier = IncidentNotifier(cfg, cam, reporter, telegram, live_url=live_url)

    log_file, log = None, None
    if args.log_csv:
        os.makedirs(os.path.dirname(args.log_csv) or ".", exist_ok=True)
        log_file = open(args.log_csv, "w", newline="", encoding="utf-8")
        log = csv.writer(log_file)
        log.writerow(["video_time_s", "vehicles_on_road", "total_counted", "car", "bus",
                      "motorcycle", "truck", "avg_speed_kmh", "occupancy_pct", "status", "rising",
                      "cause", "condition", "processing_fps", "light_mode", "event"])

    frame_idx, last_report, last_log, last_purge = 0, -1e9, -1, 0.0
    start_wall = time.time()
    if recorder:
        recorder.start_wall = start_wall
    failures, last_emergency_alert = 0, -1e9
    cause, status = None, GREEN
    values = {"occupancy": 0.0, "avg_speed": None, "n_vehicles": 0, "rising": False}
    proc_times, pending_events, last_preview, seen_arrivals = [], [], -1, 0
    print(f"Watching {cam['name']} ({cam['id']}). Press Ctrl+C to stop.")

    try:
        while True:
            ok, frame = cap.read()
            # Video files use video time (so tests are repeatable); live cameras use the clock
            t = frame_idx / fps if is_file else time.time() - start_wall
            if not ok:
                if is_file and args.loop:          # demo: start the video again
                    cap.release()
                    cap = open_source(args.video)
                    continue
                if is_file:
                    break                          # end of the video
                # ---- FAILURE PLAN: live camera stopped sending frames ----
                failures += 1
                print(f"[camera] no frame ({failures}) - traffic light falls back to "
                      f"{light.mode(t)} timing; reconnecting...")
                reporter.send("reading", {"camera_id": cam["id"], "ts": time.time(),
                                          "status": "OFFLINE", "light_mode": light.mode(t)})
                time.sleep(2)
                cap.release()
                cap = open_source(args.video)
                continue
            failures = 0
            frame_idx += 1
            if scale < 1.0:
                frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            if args.realtime and is_file:
                # Never play FASTER than a real camera. (If the computer is too slow - e.g. a 4K
                # video - we don't skip frames; the video simply plays a little slower.)
                ahead = t - (time.time() - start_wall)
                if ahead > 0:
                    time.sleep(ahead)
            if frame_idx % det_cfg["process_every_n_frames"]:
                continue

            tick = time.perf_counter()
            if recorder:
                recorder.t = t
            # 1) night / fog handling
            frame = conditions.ensure_color(frame)
            cond = conditions.assess(frame, cfg["conditions"])
            work = conditions.enhance(frame, cond) if cfg["conditions"]["enhance"] else frame
            conf = det_cfg["bad_condition_confidence"] if cond["bad"] else det_cfg["confidence"]

            # 2) detect, track, count, speed
            result = detector.process(work, t, conf)

            # 2b) every vehicle: dangerous driving + crash risk -> incident RIGHT AWAY (no timer)
            incidents = behavior.update(result["vehicles"], result["persons"], t) if behavior else []
            for inc in incidents:
                incident_notifier.handle(inc, frame, result)

            # 3) congestion status
            occ = congestion.measure_occupancy(frame, [v.bbox for v in result["vehicles"]])
            status, values = congestion.update(t, occ, result["avg_speed"], result["n_vehicles"])

            # 4) cause (only needed when there is a problem)
            cause = None
            if status != GREEN:
                cause = detect_cause(result["vehicles"], result["persons"], t,
                                     result["last_crossing"], result["flow_per_min"],
                                     t - detector.started_at, cfg["causes"])

            # 5) local traffic light: demand = vehicles waiting (stopped) on this approach
            waiting = sum(1 for v in result["vehicles"] if v.stopped_since is not None)
            arrived = detector.new_vehicles - seen_arrivals     # new vehicles since last frame
            seen_arrivals = detector.new_vehicles
            light.report(cam["direction"], max(waiting, result["n_vehicles"] // 2), t, new_arrivals=arrived)
            # Use the ORIGINAL frame: the night/fog enhancement changes colors and
            # could make ordinary red cars look like flashing lights.
            emergencies = emergency.update(frame, result["vehicles"], t) if emergency else []
            if emergencies:
                light.emergency(cam["direction"], t)
                if t - last_emergency_alert > cfg["emergency"]["priority_hold_seconds"]:
                    last_emergency_alert = t
                    msg = (f"🚑 EMERGENCY VEHICLE at {cam['name']} ({cam['id']})\n"
                           f"Detected by {emergencies[0]['method']} "
                           f"({emergencies[0]['confidence']:.0%}). Priority green given to "
                           f"{cam['direction']}. Please clear the route ahead.")
                    telegram.send(msg, lat=cam["lat"], lon=cam["lon"])
            mode, _ = light.plan(t)

            # 6) smart alert timer
            events = timer.update(t, status, values["rising"])
            for ev in events:
                safe = privacy.anonymize(frame, result["vehicle_boxes"], result["persons"],
                                         priv["blur_faces"], priv["blur_plates"])
                safe = privacy.limit_resolution(safe, priv.get("snapshot_max_width", 640))
                jpg = cv2.imencode(".jpg", safe, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
                text = build_message(ev, cam, values, cause if ev["type"] != "RESOLVED" else None,
                                     live_url=live_url)
                sent = telegram.send(text, None if ev["type"] == "RESOLVED" else jpg,
                                     cam["lat"], cam["lon"])
                reporter.send("alert", {
                    "camera_id": cam["id"], "type": ev["type"], "ts": time.time(),
                    "status": ev["status"], "duration_s": ev["duration_s"],
                    "cause": cause["label"] if cause else None,
                    "cause_confidence": cause["confidence"] if cause else None,
                    "message": text, "sent_ok": sent},
                    snapshot_jpg=None if ev["type"] == "RESOLVED" else jpg)

            proc_times.append(time.perf_counter() - tick)
            proc_times = proc_times[-30:]
            proc_fps = len(proc_times) / sum(proc_times)

            # 7) send numbers to the dashboard every few seconds
            if t - last_report >= cfg["server"]["report_every_seconds"]:
                last_report = t
                problem = timer.problem.since
                # Test videos: start_wall + t = when this moment "happened" (repeatable tests).
                # Live cameras and --realtime demos: use the real clock, so the dashboard
                # never thinks the camera is offline.
                now = time.time() if (args.realtime or not is_file) else start_wall + t
                speeds = [v.speed_kmh for v in result["vehicles"] if v.speed_kmh is not None]
                reporter.send("reading", {
                    "camera_id": cam["id"], "ts": now,
                    "status": status, "vehicles": values["n_vehicles"],
                    "avg_speed": values["avg_speed"], "occupancy": values["occupancy"],
                    "flow_per_min": result["flow_per_min"], "condition": cond["label"],
                    "problem_since": now - (t - problem) if problem is not None else None,
                    "cause": cause["label"] if cause else None,
                    "emergency": bool(emergencies), "light_mode": mode,
                    "stream_url": stream_url,
                    "tracked": vehicle_list(result["vehicles"], frame, behavior, t),
                    "max_speed": max(speeds, default=None),
                    "speed_limit": behavior.cfg["speed_limit_kmh"] if behavior else None})

            # one CSV row per second of video (for the testing plan).
            # Events are collected until the next row so none are lost.
            pending_events += [e["type"] for e in events] + (["EMERGENCY"] if emergencies else [])
            pending_events += [i["kind"].upper() for i in incidents]
            if log and int(t) != last_log:
                last_log = int(t)
                c = result["counts"]
                log.writerow([int(t), values["n_vehicles"], result["total_count"], c.get("car", 0),
                              c.get("bus", 0), c.get("motorcycle", 0), c.get("truck", 0),
                              "" if values["avg_speed"] is None else round(values["avg_speed"], 1),
                              round(values["occupancy"], 1), status, int(values["rising"]),
                              cause["code"] if cause else "", cond["label"], round(proc_fps, 1),
                              mode, "|".join(dict.fromkeys(pending_events))])   # unique, in order
                pending_events = []

            if time.time() - last_purge > 600:     # privacy clean-up every 10 minutes
                last_purge = time.time()
                purge_old_snapshots(cfg["snapshot_dir"], priv["snapshot_retention_hours"])

            want_preview = args.preview_dir and int(t) // 10 != last_preview
            want_stream = stream is not None and stream.viewers > 0   # an officer is watching
            if args.show or want_preview or want_stream or recorder:
                # Always blur BEFORE showing or saving anything
                view = privacy.anonymize(frame, result["vehicle_boxes"], result["persons"],
                                         priv["blur_faces"], priv["blur_plates"])
                view = draw_overlay(view, result, status, values, cause, cfg, mode, emergencies, behavior, t)
                if want_preview:
                    last_preview = int(t) // 10
                    os.makedirs(args.preview_dir, exist_ok=True)
                    # 1280 px: big enough for slides, small enough that plates stay unreadable
                    cv2.imwrite(os.path.join(args.preview_dir, f"{cam['id']}_{int(t):04d}s.jpg"),
                                privacy.limit_resolution(view, 1280))
                if want_stream:
                    stream.update(privacy.limit_resolution(view, priv.get("live_max_width", 960)))
                if recorder:
                    recorder.frame(privacy.limit_resolution(view, priv.get("live_max_width", 960)),
                                   fps / det_cfg["process_every_n_frames"])
                if args.show:
                    cv2.imshow("Smart Traffic Monitor", view)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        if log and pending_events:   # events from the very last second
            log.writerow([int(t)] + [""] * 14 + ["|".join(dict.fromkeys(pending_events))])
        if log_file:
            log_file.close()
        if recorder:
            recorder.close()
            print(f"  recording saved: {args.record} ({recorder.frames} frames)")
        cv2.destroyAllWindows()

    print("\nSummary")
    print(f"  vehicles counted: {detector.counts}  (total {sum(detector.counts.values())})")
    print(f"  final status: {status}")
    if args.log_csv:
        print(f"  per-second log: {args.log_csv}")


if __name__ == "__main__":
    main()
