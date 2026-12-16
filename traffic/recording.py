"""Record a camera's REAL analysis once, replay it later without running YOLO.

    python run_camera.py --video clips/x.webm --camera CAM04 --site sites/x.yaml --record recordings/CAM04
    python tools/replay_camera.py --dir recordings/CAM04 --stream-port 8084

Why: this laptop can run only two YOLO cameras live. A recording holds exactly what
the real pipeline produced (the blurred, annotated video plus every reading, alert and
incident, each stamped with its video time), so the replayed camera shows real AI
results while using almost no processor. The Recorder has the same send() as Reporter.
"""
import json
from pathlib import Path

import cv2


class Recorder:
    def __init__(self, out_dir, camera_id):
        self.dir = Path(out_dir)
        (self.dir / "snapshots").mkdir(parents=True, exist_ok=True)
        self.camera_id = camera_id
        self.start_wall = 0.0    # set by run_camera.py; its timestamps are start_wall + video time
        self.t = 0.0             # current video time, set by run_camera.py every processed frame
        self.snaps = 0
        self.frames = 0
        self.fps = None
        self.writer = None
        self.events = open(self.dir / "events.jsonl", "w", encoding="utf-8")

    def send(self, kind, payload, snapshot_jpg=None):
        p = dict(payload)
        p["ts"] = round(self.t, 3)                       # replay adds its own clock
        if p.get("problem_since") is not None:
            p["problem_since"] = round(p["problem_since"] - self.start_wall, 3)
        p.pop("stream_url", None)                        # replay serves its own stream
        snap = None
        if snapshot_jpg is not None:
            self.snaps += 1
            snap = f"{self.snaps:04d}.jpg"
            (self.dir / "snapshots" / snap).write_bytes(snapshot_jpg)
        self.events.write(json.dumps({"kind": kind, "payload": p, "snapshot": snap}, default=float) + "\n")
        return True

    def frame(self, img, fps):
        """One annotated, already blurred frame of the live view."""
        if self.writer is None:
            h, w = img.shape[:2]
            self.fps = fps
            self.writer = cv2.VideoWriter(str(self.dir / "video.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        self.writer.write(img)
        self.frames += 1

    def close(self):
        self.events.close()
        if self.writer is not None:
            self.writer.release()
        (self.dir / "meta.json").write_text(json.dumps(
            {"camera_id": self.camera_id, "fps": self.fps, "frames": self.frames,
             "seconds": round(self.frames / self.fps, 1) if self.fps else 0}), encoding="utf-8")


def load(rec_dir):
    """-> (meta dict, list of events sorted by video time)."""
    rec_dir = Path(rec_dir)
    meta = json.loads((rec_dir / "meta.json").read_text(encoding="utf-8"))
    with open(rec_dir / "events.jsonl", encoding="utf-8") as f:
        events = [json.loads(line) for line in f if line.strip()]
    events.sort(key=lambda e: e["payload"]["ts"])
    return meta, events


def restamp(payload, clock_start, stream_url=None):
    """A recorded payload with real-clock times for this replay round."""
    p = dict(payload)
    p["ts"] = clock_start + p["ts"]
    if p.get("problem_since") is not None:
        p["problem_since"] = clock_start + p["problem_since"]
    if stream_url and "status" in p and "type" not in p and "kind" not in p:   # readings only
        p["stream_url"] = stream_url
    return p
