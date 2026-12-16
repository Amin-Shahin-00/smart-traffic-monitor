"""Play back a recorded camera (run_camera.py --record) as if it were live.

    python tools/replay_camera.py --dir recordings/CAM04 --stream-port 8084

Everything shown comes from the REAL pipeline (YOLO, tracking, congestion rules,
incident rules), computed earlier on the same video. The replay sends those
results to the dashboard at the moment they happened in the video, with the
current clock, and serves the annotated video as the officer's live view.
It loops forever and uses almost no processor, so the demo laptop can show
more real-video cameras than it could analyse live.
"""
import argparse
import sys
import time
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic.config import load_config                 # noqa: E402
from traffic.live_stream import LiveStream             # noqa: E402
from traffic.recording import load, restamp            # noqa: E402
from traffic.reporter import Reporter                  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True, help="a folder made by run_camera.py --record")
    ap.add_argument("--stream-port", type=int, default=None)
    ap.add_argument("--stream-host", default="127.0.0.1")
    ap.add_argument("--mode", choices=["direct", "server"], default="direct")
    ap.add_argument("--label", default=None, help='e.g. "Real footage: Cuttack, India" - drawn on the live view')
    args = ap.parse_args()

    rec = Path(args.dir)
    meta, events = load(rec)
    if not events or not meta.get("fps"):
        sys.exit(f"{rec} has no recording - run run_camera.py --record first")
    reporter = Reporter(load_config(), mode=args.mode)
    stream, stream_url = None, None
    if args.stream_port:
        stream = LiveStream(args.stream_port, args.stream_host).start()
        stream_url = f"http://127.0.0.1:{args.stream_port}/stream.mjpg"
    fps = meta["fps"]
    print(f"Replaying {meta['camera_id']}: {meta['seconds']} s, {len(events)} recorded messages. Ctrl+C to stop.")

    def dispatch(e, start):
        jpg = (rec / "snapshots" / e["snapshot"]).read_bytes() if e.get("snapshot") else None
        reporter.send(e["kind"], restamp(e["payload"], start, stream_url), snapshot_jpg=jpg)

    try:
        while True:                                       # one round = the whole recording
            cap = cv2.VideoCapture(str(rec / "video.mp4"))
            start, i, k = time.time(), 0, 0
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                t = i / fps
                i += 1
                wait = start + t - time.time()
                if wait > 0:
                    time.sleep(wait)
                while k < len(events) and events[k]["payload"]["ts"] <= t:
                    dispatch(events[k], start)
                    k += 1
                if stream is not None and stream.viewers > 0:
                    if args.label:   # say where the footage really comes from
                        h = frame.shape[0]
                        cv2.rectangle(frame, (0, h - 30), (12 + 9 * len(args.label), h), (0, 0, 0), -1)
                        cv2.putText(frame, args.label, (8, h - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                                    (255, 255, 255), 1, cv2.LINE_AA)
                    stream.update(frame)
            for e in events[k:]:                          # anything stamped after the last frame
                dispatch(e, start)
            cap.release()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
