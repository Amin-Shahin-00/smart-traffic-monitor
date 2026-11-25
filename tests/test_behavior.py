"""Tests for the per-vehicle rules (crash, near miss, weaving, wrong way, speeding,
harsh braking).  Run:  python -m pytest -q

Fake cars drive along a road (positions in meters, with a little measurement
noise) and go through the SAME speed code as real video (detector.update_motion).
Each dangerous situation must be found, and each normal one must NOT be.
"""
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic import storage                                              # noqa: E402
from traffic.behavior import (BehaviorMonitor, count_swings, direction_text,  # noqa: E402
                              time_to_collision, vehicle_color)
from traffic.config import load_config                                   # noqa: E402
from traffic.detector import TrackState, update_motion                   # noqa: E402
from traffic.incidents import build_incident_message                     # noqa: E402

CFG = load_config()
DT = 0.08          # 12.5 analysed frames per second, like the real camera program
PX = 10            # pixels per meter for the fake detection boxes


def kmh(v):
    return v / 3.6


def box(x, y):
    """A car seen from above: 1.8 m wide (x), 4.5 m long (y)."""
    return (x * PX - 9, y * PX - 22.5, x * PX + 9, y * PX + 22.5)


def run(paths, seconds, extra_cfg=None, persons=()):
    """paths: {track_id: f(t) -> (x, y) meters, or None while not visible}. Returns (events, monitor)."""
    mon = BehaviorMonitor({**CFG["behavior"], **(extra_cfg or {})}, stopped_kmh=3)
    tracks, events = {}, []
    rng = np.random.default_rng(0)
    for i in range(int(seconds / DT)):
        t = i * DT
        visible = []
        for tid, f in paths.items():
            pos = f(t)
            if pos is None:
                continue
            x, y = pos[0] + rng.normal(0, 0.05), pos[1] + rng.normal(0, 0.05)
            tr = tracks.setdefault(tid, TrackState(tid, "car", box(x, y), first_seen=t, last_seen=t))
            tr.bbox, tr.last_seen = box(x, y), t
            update_motion(tr, t, x, y)
            visible.append(tr)
        events += mon.update(visible, list(persons), t)
    return events, mon


def kinds(events):
    return [e["kind"] for e in events]


def drive(v0, accel, seconds=20, y0=0.0, x=1.75):
    """Positions of a car with acceleration accel(t, v) in m/s² (negative = braking)."""
    ys, v, y = [], v0, y0
    for i in range(int(seconds / DT) + 2):
        ys.append(y)
        v = max(0.0, v + accel(i * DT, v) * DT)
        y += v * DT
    return lambda t: (x, ys[min(int(round(t / DT)), len(ys) - 1)])


def steady(speed_kmh, x=1.75, y0=0.0):
    return lambda t: (x, y0 + kmh(speed_kmh) * t)


# ---------------- pure helpers ----------------
def test_ttc_rear_end():
    # 20 m apart, closing at 10 m/s, cars 4.5 m long -> (20 - 4.5) / 10 = 1.55 s
    assert abs(time_to_collision((0, 0), (0, 15), (0, 20), (0, 5), 4.5, 1.8) - 1.55) < 0.01


def test_ttc_none_for_next_lane_and_moving_apart():
    assert time_to_collision((0, 0), (0, 25), (3.5, 10), (0, 15), 4.5, 1.8) is None   # overtaking in next lane
    assert time_to_collision((0, 0), (0, 10), (0, 20), (0, 15), 4.5, 1.8) is None     # leader is faster


def test_count_swings():
    t = np.arange(0, 8, DT)
    rng = np.random.default_rng(1)
    jitter = rng.normal(0, 0.1, len(t))
    assert count_swings(5.25 + jitter, 0.8)[0] == 0                                     # straight
    lane_change = 5.25 - 3.5 / (1 + np.exp(-(t - 4) / 0.4)) + jitter
    assert count_swings(lane_change, 0.8)[0] == 1
    overtake = 1.75 + 3.5 * ((t > 2.5) & (t < 5.5)) + jitter
    assert count_swings(overtake, 0.8)[0] == 2
    weave = 5.25 + 0.9 * np.sin(2 * np.pi * t / 3) + jitter
    assert count_swings(weave, 0.8)[0] >= 3


def test_vehicle_color_and_direction():
    img = np.zeros((100, 300, 3), np.uint8)
    img[:, :100] = (30, 30, 200)       # red (OpenCV is B,G,R)
    img[:, 100:200] = (240, 240, 240)  # white
    img[:, 200:] = (25, 25, 25)        # black
    assert vehicle_color(img, (0, 0, 100, 100)) == "red"
    assert vehicle_color(img, (100, 0, 200, 100)) == "white"
    assert vehicle_color(img, (200, 0, 300, 100)) == "black"
    assert direction_text((0, 10)) == "toward the camera"
    assert direction_text((0, -10), {"-y": "northbound"}) == "northbound"


# ---------------- speeding ----------------
def test_speeding_levels():
    ev, _ = run({1: steady(100)}, 5)
    assert kinds(ev) == ["speeding"] and ev[0]["severity"] == "medium"      # +40 km/h -> police
    ev, _ = run({1: steady(75)}, 5)
    assert kinds(ev) == ["speeding"] and ev[0]["severity"] == "low"         # +15 -> dashboard only
    ev, _ = run({1: steady(65)}, 5)
    assert ev == []                                                          # within the tolerance


# ---------------- weaving ----------------
def test_weaving_car_is_flagged():
    ev, mon = run({1: lambda t: (5.25 + 0.9 * math.sin(2 * math.pi * t / 3), kmh(55) * t)}, 9)
    assert "weaving" in kinds(ev)
    assert ev[kinds(ev).index("weaving")]["severity"] == "medium"


def test_lane_change_and_overtake_are_not_weaving():
    lane_change = lambda t: (5.25 - 3.5 / (1 + math.exp(-(t - 4) / 0.4)), kmh(55) * t)   # noqa: E731
    overtake = lambda t: (1.75 + 3.5 * (2.5 < t < 5.5), kmh(55) * t)                      # noqa: E731
    for path in (lane_change, overtake):
        ev, _ = run({1: path}, 9)
        assert "weaving" not in kinds(ev)


# ---------------- harsh braking ----------------
def test_harsh_braking():
    hard = drive(kmh(60), lambda t, v: -7.0 if t > 2 else 0)
    gentle = drive(kmh(60), lambda t, v: -2.0 if t > 2 else 0)
    assert "harsh_brake" in kinds(run({1: hard}, 6)[0])
    assert "harsh_brake" not in kinds(run({1: gentle}, 10)[0])


# ---------------- near miss + crash ----------------
def _two_cars(lead_brake_at, lead_decel, lead_min_v, follow_brake_at, follow_decel, gap, v0, seconds=16):
    """Leader and follower in one lane. If they touch, both stop there (a crash)."""
    a = {"y": gap, "v": kmh(v0)}
    b = {"y": 0.0, "v": kmh(v0)}
    ya, yb, crashed = [], [], False
    for i in range(int(seconds / DT) + 2):
        t = i * DT
        ya.append(a["y"])
        yb.append(b["y"])
        if crashed:
            continue
        if t >= lead_brake_at and a["v"] > lead_min_v:
            a["v"] = max(lead_min_v, a["v"] - lead_decel * DT)
        if t >= follow_brake_at and b["v"] > min(a["v"], b["v"]):
            b["v"] = max(a["v"], b["v"] - follow_decel * DT)
        a["y"] += a["v"] * DT
        b["y"] += b["v"] * DT
        if a["y"] - b["y"] <= 4.5 - 0.8:        # bumpers overlap 0.8 m -> crash, both stop
            crashed = True
            b["y"] = a["y"] - 3.7
            a["v"] = b["v"] = 0.0
    get = lambda ys: (lambda t: (1.75, ys[min(int(round(t / DT)), len(ys) - 1)]))   # noqa: E731
    return {1: get(ya), 2: get(yb)}, seconds


def test_near_miss_without_crash():
    paths, secs = _two_cars(2.0, 7.0, kmh(15), 2.9, 8.0, gap=15, v0=55)
    ev, _ = run(paths, secs)
    assert "near_miss" in kinds(ev)
    assert "crash" not in kinds(ev)
    nm = ev[kinds(ev).index("near_miss")]
    assert nm["ttc_s"] < 1.5 and sorted(nm["track_ids"]) == [1, 2]


def test_rear_end_crash_is_reported_with_the_near_miss_before_it():
    paths, secs = _two_cars(2.0, 8.0, 0.0, 3.5, 4.0, gap=16, v0=50)
    ev, mon = run(paths, secs)
    k = kinds(ev)
    assert "crash" in k and "near_miss" in k
    assert k.index("near_miss") < k.index("crash")           # predicted before it happened
    crash = ev[k.index("crash")]
    assert crash["severity"] == "high" and crash["confidence"] >= 0.8
    assert ("crash", "high") in mon.active_flags(1, crash["t"])


def test_normal_queue_is_not_a_crash_or_near_miss():
    # Both stop gently (2 m/s²) and end up "touching" in the picture, like a real queue
    a = drive(kmh(30), lambda t, v: -2.0 if t > 1 else 0, y0=15)
    b = drive(kmh(30), lambda t, v: -2.0 if t > 2.33 else 0, y0=0)
    ev, _ = run({1: a, 2: b}, 16)
    assert not {"crash", "near_miss", "harsh_brake"} & set(kinds(ev))


def test_cars_in_next_lane_are_not_a_near_miss():
    ev, _ = run({1: steady(40, x=1.75, y0=20), 2: steady(90, x=5.25)}, 6)
    assert "near_miss" not in kinds(ev)


# ---------------- wrong way ----------------
def test_wrong_way_only_when_direction_is_set():
    wrong = lambda t: (5.25, 120 - kmh(50) * t)                    # noqa: E731
    ev, _ = run({1: wrong, 2: steady(50)}, 5, {"wrong_way_direction": [0, 1]})
    assert kinds(ev) == ["wrong_way"] and ev[0]["track_ids"] == [1] and ev[0]["severity"] == "high"
    ev, _ = run({1: wrong}, 5)                                    # two-way road: nothing
    assert ev == []


# ---------------- only judge what we can measure (lesson from the real foggy clip) ----------------
def test_far_away_or_cut_off_vehicle_is_not_judged():
    mon = BehaviorMonitor(CFG["behavior"])
    for setting in ({"m_per_px": 0.5}, {"at_edge": True}):
        tr = TrackState(1, "car", box(1.75, 0), first_seen=0, last_seen=0)
        for k, v in setting.items():
            setattr(tr, k, v)
        events = []
        for i in range(int(5 / DT)):
            t = i * DT
            tr.bbox = box(1.75, kmh(110) * t)
            update_motion(tr, t, 1.75, kmh(110) * t)
            events += mon.update([tr], [], t)
        assert events == [], setting


def test_tracker_id_jump_is_not_weaving():
    # The ID jumps to a car in another lane and back (what happened on the real clip)
    jumpy = lambda t: (1.75 + 8.0 * (2 < t < 3 or 4 < t < 5 or 6 < t < 7), kmh(50) * t)   # noqa: E731
    ev, _ = run({1: jumpy}, 9)
    assert "weaving" not in kinds(ev)


# ---------------- each incident only once ----------------
def test_incident_reported_once_per_vehicle():
    ev, _ = run({1: steady(100)}, 8)
    assert kinds(ev).count("speeding") == 1


# ---------------- message + storage ----------------
def test_incident_message():
    cam = {"id": "CAM01", "name": "University St", "lat": 32.0, "lon": 35.8}
    inc = {"kind": "weaving", "details": "swung left-right 4 times", "confidence": 0.8}
    msg = build_incident_message(inc, cam, ["white car #14, 72 km/h, toward the camera"])
    assert "University St" in msg and "white car #14" in msg and "4 times" in msg and "maps.google.com" in msg


def test_incident_and_vehicle_list_storage(tmp_path):
    db = str(tmp_path / "t.db")
    storage.save_incident(db, {"camera_id": "CAM01", "ts": 100.0, "kind": "near_miss", "severity": "low",
                               "details": "x", "sent_ok": False})
    assert storage.recent_incidents(db)[0]["kind"] == "near_miss"
    assert storage.recent_incidents(db, since_ts=200) == []
    storage.save_reading(db, {"camera_id": "CAM01", "ts": 1.0, "status": "GREEN", "max_speed": 88.0,
                              "tracked": [{"id": 3, "type": "car", "speed": 88.0, "flags": []}]})
    state = storage.latest_states(db)[0]
    assert state["max_speed"] == 88.0 and '"id": 3' in state["tracked_json"]
