"""Automatic tests for the decision logic.  Run:  python -m pytest -q

These don't need YOLO or a video - they check that every rule
behaves exactly as described in the paper.
"""
import sys
from collections import deque
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic.alerts import AlertTimer, build_message                 # noqa: E402
from traffic.causes import detect_cause                              # noqa: E402
from traffic.conditions import assess, enhance                       # noqa: E402
from traffic.config import load_config                               # noqa: E402
from traffic.congestion import GREEN, RED, YELLOW, classify_status, occupancy_percent, make_road_mask  # noqa: E402
from traffic.detector import TrackState                              # noqa: E402
from traffic.emergency import count_toggles                          # noqa: E402
from traffic.predictor import JamPredictor, hourly_table, synthetic_readings  # noqa: E402
from traffic.privacy import anonymize                                # noqa: E402
from traffic.routing import segment_coords, suggest_route            # noqa: E402
from traffic.simulation import run_simulation                        # noqa: E402
from traffic.speed import SpeedEstimator                             # noqa: E402
from traffic.traffic_light import ADAPTIVE, EMERGENCY, FIXED, TrafficLightController, split_green  # noqa: E402

CFG = load_config()


# ---------------- congestion ----------------
def test_status_by_occupancy():
    c = CFG["congestion"]
    assert classify_status(10, 50, 5, c) == GREEN
    assert classify_status(45, 50, 5, c) == YELLOW
    assert classify_status(75, 50, 5, c) == RED


def test_status_by_speed():
    c = CFG["congestion"]
    assert classify_status(20, 5, 6, c) == RED       # few cars but nobody moves
    assert classify_status(20, 18, 6, c) == YELLOW


def test_one_slow_car_on_empty_road_is_green():
    assert classify_status(3, 2, 1, CFG["congestion"]) == GREEN


def test_occupancy_percent():
    mask = make_road_mask((100, 100, 3), [[0, 0], [100, 0], [100, 100], [0, 100]])
    # a box covering the whole image -> only the lower 60% counts
    assert abs(occupancy_percent([(0, 0, 100, 100)], mask) - 60) < 2
    assert occupancy_percent([], mask) == 0


# ---------------- speed ----------------
def test_speed_from_history():
    # 10 m in 1 s = 36 km/h
    hist = [(0.0, 0.0, 0.0), (0.5, 0.0, 5.0), (1.0, 0.0, 10.0)]
    assert abs(SpeedEstimator.speed_from_history(hist) - 36) < 0.1


def test_homography_maps_corners():
    est = SpeedEstimator(CFG["calibration"])
    x, y = est.to_meters(*CFG["calibration"]["image_points"][2])
    assert abs(x - 10.5) < 0.01 and abs(y - 30) < 0.01


# ---------------- alert timer ----------------
def _alerts_cfg(**kw):
    a = dict(CFG["alerts"])
    a.update(kw)
    return a


def test_alert_only_after_red_minutes():
    timer = AlertTimer(_alerts_cfg(red_minutes=3))
    events = []
    for t in range(0, 179, 5):
        events += timer.update(t, RED)
    assert events == []                              # 2:59 of red -> nothing yet
    events = timer.update(181, RED)
    assert events and events[0]["type"] == "ALERT"


def test_short_green_does_not_reset_timer():
    timer = AlertTimer(_alerts_cfg(red_minutes=3, grace_seconds=30))
    for t in range(0, 100, 5):
        timer.update(t, RED)
    timer.update(105, GREEN)                         # 10 s green blip
    events = []
    for t in range(110, 200, 5):
        events += timer.update(t, RED)
    assert any(e["type"] == "ALERT" for e in events)


def test_resolved_message_with_duration():
    timer = AlertTimer(_alerts_cfg(red_minutes=1, resolved_after_seconds=60))
    for t in range(0, 125, 5):
        timer.update(t, RED)
    events = []
    for t in range(125, 300, 5):
        events += timer.update(t, GREEN)
    resolved = [e for e in events if e["type"] == "RESOLVED"]
    assert resolved and 110 <= resolved[0]["duration_s"] <= 130


def test_yellow_rising_alert_but_not_stable_yellow():
    stable = AlertTimer(_alerts_cfg(yellow_rising_minutes=2))
    rising = AlertTimer(_alerts_cfg(yellow_rising_minutes=2))
    ev_s, ev_r = [], []
    for t in range(0, 200, 5):
        ev_s += stable.update(t, YELLOW, rising=False)
        ev_r += rising.update(t, YELLOW, rising=True)
    assert ev_s == [] and ev_r[0]["type"] == "ALERT"


def test_message_contains_location_and_cause():
    cam = {"id": "CAM01", "name": "University St", "lat": 32.0, "lon": 35.8}
    msg = build_message({"type": "ALERT", "status": RED, "duration_s": 200, "reason": "x"}, cam,
                        {"n_vehicles": 20, "avg_speed": 5, "occupancy": 70},
                        {"label": "Possible accident", "confidence": 0.8, "evidence": "e"})
    assert "University St" in msg and "Possible accident" in msg and "maps.google.com" in msg


# ---------------- causes ----------------
def _track(tid, bbox, speed, stopped_since=None, history=()):
    tr = TrackState(tid, "car", bbox, first_seen=0, last_seen=100)
    tr.speed_kmh, tr.stopped_since = speed, stopped_since
    tr.speed_history = deque(history)
    return tr


def test_cause_accident():
    a = _track(1, (100, 100, 200, 160), 0, stopped_since=50, history=[(48, 45), (49, 30), (50, 1)])
    b = _track(2, (180, 110, 280, 170), 0, stopped_since=50)
    c = detect_cause([a, b], [], 100, 99, 5, 300, CFG["causes"])
    assert c["code"] == "accident"


def test_normal_jam_is_not_an_accident():
    # queued cars overlap in the picture and a person is nearby, but nobody stopped suddenly
    a = _track(1, (100, 100, 200, 160), 0, stopped_since=50, history=[(48, 5), (49, 3), (50, 1)])
    b = _track(2, (180, 110, 280, 170), 0, stopped_since=50, history=[(48, 4), (49, 2), (50, 1)])
    c = detect_cause([a, b], [(150, 60, 190, 160)], 100, 99, 5, 300, CFG["causes"])
    assert c["code"] != "accident"


def test_cause_stopped_vehicle():
    stuck = _track(1, (100, 100, 200, 160), 0, stopped_since=0)
    moving = _track(2, (400, 100, 500, 160), 40)
    c = detect_cause([stuck, moving], [], 100, 99, 10, 300, CFG["causes"])
    assert c["code"] == "stopped_vehicle"


def test_cause_broken_signal():
    queue = [_track(i, (i * 120, 100, i * 120 + 100, 160), 0, stopped_since=0) for i in range(4)]
    c = detect_cause(queue, [], 400, last_crossing=100, flow_per_min=0, running_for=400, cfg=CFG["causes"])
    assert c["code"] == "signal"


def test_cause_heavy_volume():
    cars = [_track(i, (i * 120, 100, i * 120 + 100, 160), 15) for i in range(6)]
    c = detect_cause(cars, [], 100, 99, 30, 300, CFG["causes"])
    assert c["code"] == "volume"


# ---------------- traffic light ----------------
def test_busier_direction_gets_more_green():
    g = split_green({"NS": 30, "EW": 10}, 90, 15, 70, 5)
    assert g["NS"] > g["EW"] >= 15
    assert g["NS"] + g["EW"] <= 80 + 1e-6


def test_fallback_to_fixed_when_camera_data_stops():
    ctrl = TrafficLightController(CFG["traffic_light"])
    ctrl.report("NS", 10, 0)
    ctrl.report("EW", 3, 0)
    assert ctrl.mode(5) == ADAPTIVE
    assert ctrl.mode(60) == FIXED                     # no data for 60 s
    assert ctrl.plan(60)[1] == CFG["traffic_light"]["fixed_green_seconds"]


def test_split_uses_arrivals_not_just_queues():
    # Quiet road with a queue (it sat under a long red) vs busy road whose queue was just
    # served: the busy road must still get more green, because far more cars ARRIVE there.
    ctrl = TrafficLightController(CFG["traffic_light"])
    ctrl.report("NS", 2, 0, new_arrivals=30)    # busy, queue just cleared
    ctrl.report("EW", 8, 0, new_arrivals=6)     # quiet, small queue built up while red
    mode, greens = ctrl.plan(1)
    assert mode == ADAPTIVE and greens["NS"] > greens["EW"]


def test_emergency_priority():
    ctrl = TrafficLightController(CFG["traffic_light"], hold_seconds=30)
    ctrl.emergency("EW", 0)
    mode, greens = ctrl.plan(10)
    assert mode == EMERGENCY and greens["EW"] > 0 and greens["NS"] == 0


def test_simulation_adaptive_beats_fixed():
    tl = CFG["traffic_light"]
    f = run_simulation(tl, adaptive=False, priority=False, seed=1, emergency=(30, "EW"))
    a = run_simulation(tl, adaptive=True, priority=True, seed=1, emergency=(30, "EW"))
    assert a["avg_delay_s"] < f["avg_delay_s"]
    assert a["emergency_wait_s"] <= f["emergency_wait_s"]


# ---------------- emergency ----------------
def test_flash_toggles():
    assert count_toggles([0, 0.1, 0, 0.1, 0, 0.1]) == 5
    assert count_toggles([0.1] * 6) == 0


def test_tail_light_appearing_in_fog_is_not_flashing():
    # real scores from the foggy test clip that used to cause a false emergency alert
    ramp = [0.0, 0.0, 0.005, 0.02, 0.038, 0.038, 0.037, 0.036, 0.027, 0.031, 0.018, 0.019, 0.04]
    assert count_toggles(ramp) < 3


# ---------------- privacy + conditions ----------------
def test_anonymize_changes_plate_area_only():
    rng = np.random.default_rng(0)
    img = rng.integers(0, 255, (200, 300, 3), dtype=np.uint8)
    out = anonymize(img, [(50, 50, 150, 150)], [], blur_faces=False)
    assert not np.array_equal(out[120:150, 80:120], img[120:150, 80:120])   # plate zone blurred
    assert np.array_equal(out[0:40, 200:300], img[0:40, 200:300])           # rest untouched


def test_night_detection_and_enhance():
    dark = np.full((90, 160, 3), 20, np.uint8)
    dark[40:50, 70:90] = 60
    cond = assess(dark, CFG["conditions"])
    assert "night" in cond["label"]
    assert enhance(dark, cond).mean() > dark.mean()


# ---------------- routing + prediction ----------------
def test_route_avoids_red_road():
    statuses = {c["id"]: "GREEN" for c in CFG["cameras"]}
    normal = suggest_route(CFG["road_network"], statuses, "A", "C")
    assert normal["is_alternative"] is False
    statuses["CAM02"] = "RED"                       # block B-C
    jam = suggest_route(CFG["road_network"], statuses, "A", "C")
    assert jam["is_alternative"] and "RED" not in jam["suggested"]["statuses"]


def test_route_follows_street_shape_both_ways():
    net = {**CFG["road_network"], "shapes": {"A-B": {"km": 1.6, "points": [[1, 1], [2, 2]]}}}
    a, b = net["nodes"]["A"], net["nodes"]["B"]
    assert segment_coords(net, "A", "B") == [[a["lat"], a["lon"]], [1, 1], [2, 2], [b["lat"], b["lon"]]]
    assert segment_coords(net, "B", "A")[1:3] == [[2, 2], [1, 1]]          # driven the other way
    assert len(segment_coords(net, "B", "C")) == 2                           # no shape -> straight line
    r = suggest_route(net, {}, "A", "B")
    assert r["suggested"]["stops"] == [[a["lat"], a["lon"]], [b["lat"], b["lon"]]]


def test_predictor_learns_rush_hour():
    rows = synthetic_readings(["CAM01", "CAM02"], days=21, step_minutes=15)
    model = JamPredictor()
    scores = model.evaluate(hourly_table(rows), test_days=5)
    assert scores["accuracy"] > 0.7
