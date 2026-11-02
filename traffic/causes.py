"""Guess the most likely CAUSE of a jam so the officer knows what to bring.

We check the possible causes from most serious to least serious and
return the first one whose evidence is strong enough:

  1. POSSIBLE ACCIDENT  - two stopped vehicles touching each other, especially
                          after a sudden stop, or people standing near them.
  2. BROKEN TRAFFIC LIGHT - a queue is waiting but NO car has crossed the stop
                          line for 2 whole light cycles (the light never turns green).
  3. STOPPED VEHICLE    - one vehicle has not moved for a long time while other
                          cars are still driving around it (breakdown, illegal parking).
  4. HEAVY VOLUME       - none of the above: there are simply too many cars.

These are simple, explainable rules (not a black box). The confidence
numbers are rough estimates; the testing plan measures how often each
rule is right.
"""


def iou(a, b):
    """Intersection-over-Union: how much two boxes overlap (0 = not at all, 1 = same box)."""
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _near(box, other, margin=0.3):
    """Is `other` close to `box`? We grow `box` by 30% and check for overlap."""
    w, h = box[2] - box[0], box[3] - box[1]
    grown = (box[0] - w * margin, box[1] - h * margin, box[2] + w * margin, box[3] + h * margin)
    return iou(grown, other) > 0


def detect_cause(vehicles, persons, now, last_crossing, flow_per_min, running_for, cfg):
    """
    vehicles      : list of TrackState (from detector) currently on the road
    persons       : list of person boxes
    now           : current time (s)
    last_crossing : time the last vehicle crossed the count line (or None)
    flow_per_min  : vehicles crossing per minute
    running_for   : how long this camera has been watching (s)
    Returns a dict: {"code", "label", "confidence", "evidence"}
    """
    stop_s = cfg["stopped_seconds"]
    stopped = [v for v in vehicles if v.stopped_since is not None]
    moving = [v for v in vehicles if v.speed_kmh is not None
              and v.speed_kmh > cfg["stopped_speed_kmh"] * 4]

    # ---- 1. Possible accident ------------------------------------------
    # A SUDDEN STOP is required. In a normal jam, queued cars also "touch" in the
    # picture (perspective makes their boxes overlap) and people may walk between
    # them - in our real jam test clip that alone wrongly looked like a crash.
    for i, a in enumerate(stopped):
        for b in stopped[i + 1:]:
            if iou(a.bbox, b.bbox) < cfg["accident_overlap_iou"]:
                continue
            if max(a.speed_drop_before_stop(), b.speed_drop_before_stop()) < cfg["sudden_stop_drop_kmh"]:
                continue
            score = 0.65
            evidence = [f"vehicles #{a.track_id} and #{b.track_id} stopped suddenly and are touching"]
            if any(_near(a.bbox, p) or _near(b.bbox, p) for p in persons):
                score += 0.15
                evidence.append("people on the road next to them")
            if moving:
                score += 0.1
                evidence.append("other traffic still moving")
            return {"code": "accident", "label": "Possible accident",
                    "confidence": min(score, 0.95), "evidence": ", ".join(evidence)}

    # ---- 2. Broken / stuck traffic light --------------------------------
    no_flow_window = cfg["signal_cycle_seconds"] * cfg["no_flow_cycles"]
    queue_waiting = len(stopped) >= 3
    no_flow = (last_crossing is None and running_for >= no_flow_window) or \
              (last_crossing is not None and now - last_crossing >= no_flow_window)
    if queue_waiting and no_flow:
        waited = now - last_crossing if last_crossing is not None else running_for
        return {"code": "signal", "label": "Traffic light may be broken/stuck",
                "confidence": 0.7,
                "evidence": f"{len(stopped)} vehicles waiting, nobody crossed for {waited:.0f} s"}

    # ---- 3. Stopped / broken-down vehicle -------------------------------
    long_stopped = [v for v in stopped if v.stopped_for(now) >= stop_s]
    if long_stopped and (moving or flow_per_min > 0):
        v = max(long_stopped, key=lambda x: x.stopped_for(now))
        return {"code": "stopped_vehicle", "label": "Stopped / broken-down vehicle",
                "confidence": 0.75 if moving else 0.6,
                "evidence": f"{v.cls_name} #{v.track_id} not moving for {v.stopped_for(now):.0f} s "
                            f"while traffic passes"}

    # ---- 4. Heavy volume -------------------------------------------------
    if flow_per_min >= cfg["heavy_flow_per_min"]:
        return {"code": "volume", "label": "Heavy traffic volume", "confidence": 0.8,
                "evidence": f"{flow_per_min:.0f} vehicles/min passing"}
    return {"code": "volume", "label": "Heavy traffic volume", "confidence": 0.5,
            "evidence": "no stopped vehicle or signal problem found"}
