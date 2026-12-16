"""Record -> replay keeps every message and moves its times onto the replay clock."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic.recording import Recorder, load, restamp   # noqa: E402


def test_record_then_replay_times(tmp_path):
    rec = Recorder(tmp_path, "CAM04")
    rec.start_wall = 1000.0
    rec.t = 2.5
    rec.frame(np.zeros((60, 80, 3), np.uint8), 6.25)
    rec.send("reading", {"camera_id": "CAM04", "ts": 1002.5, "status": "RED",
                         "problem_since": 1001.0, "stream_url": "http://old"})
    rec.t = 3.0
    rec.send("incident", {"camera_id": "CAM04", "ts": 99999.0, "kind": "crash"}, snapshot_jpg=b"jpg")
    rec.close()

    meta, events = load(tmp_path)
    assert meta == {"camera_id": "CAM04", "fps": 6.25, "frames": 1, "seconds": 0.2}
    reading, incident = events
    assert reading["payload"]["ts"] == 2.5 and reading["payload"]["problem_since"] == 1.0
    assert "stream_url" not in reading["payload"]
    assert incident["payload"]["ts"] == 3.0                   # wall time replaced by video time
    assert (tmp_path / "snapshots" / incident["snapshot"]).read_bytes() == b"jpg"

    r = restamp(reading["payload"], 5000.0, "http://new")
    assert (r["ts"], r["problem_since"], r["stream_url"]) == (5002.5, 5001.0, "http://new")
    assert "stream_url" not in restamp(incident["payload"], 5000.0, "http://new")   # incidents untouched
