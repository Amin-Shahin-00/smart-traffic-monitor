"""Dangerous driving + crash risk - checked for EVERY vehicle, on every frame.

The congestion part of the system looks at the road as a whole and waits minutes
before it alerts. This part watches each tracked vehicle on its own and raises an
INCIDENT straight away when something looks dangerous:

  CRASH          two vehicles stop suddenly, touch, and stay stopped       -> police NOW
  WRONG WAY      driving against the traffic on a one-way road             -> police NOW
  WEAVING        the car swings left-right-left across its lane            -> police: the driver
                 may be drunk or falling asleep, or the car has a problem
  NEAR MISS      two vehicles come within 1.5 s of hitting each other
  SPEEDING       clearly faster than the speed limit for more than a moment
  HARSH BRAKING  slowing down faster than ~4.5 m/s^2 (an emergency stop)

How can we PREDICT crashes?
  "Time to collision" (TTC) = how many seconds until two vehicles touch if nobody
  changes speed or direction. Traffic-safety research treats TTC below 1.5 s as a
  serious conflict (a "near miss"). Near misses happen far more often than crashes,
  and at the same dangerous places. So:
    * live: the near miss is marked on the video the moment it happens, and a crash
      that follows it is confirmed with a higher confidence;
    * over days and weeks: roads with many near misses are where crashes WILL happen,
      before anybody gets hurt (see the "Road safety" table on /stats).

All positions are in METERS on the road (from the speed calibration), so the same
rules work near and far from the camera. Every number is in config.yaml -> behavior,
and every rule is a simple test you can explain (no black box).

Only vehicles we can MEASURE well are judged (lesson from our real foggy test clip,
where every false alarm came from a bad measurement, not from bad driving):
  * not too far away   - near the horizon one pixel is half a meter, so a few pixels
                         of box jitter look like a car jumping sideways or braking
  * not cut off        - a box touching the picture border hides where the car really is
  * no recent "jump"   - when the tracker swaps two IDs, the path jumps impossibly
"""
import math

import cv2
import numpy as np

from .causes import _near, iou

SEVERITY = {"low": 0, "medium": 1, "high": 2}

# kind -> (short text drawn on the video, name for people)
KINDS = {
    "crash": ("CRASH?", "Possible crash"),
    "wrong_way": ("WRONG WAY", "Wrong-way driver"),
    "weaving": ("WEAVING", "Weaving / swerving"),
    "near_miss": ("NEAR MISS", "Near miss (collision risk)"),
    "speeding": ("SPEEDING", "Speeding"),
    "harsh_brake": ("HARD BRAKE", "Harsh braking"),
}

# Typical size (length, width) in meters. Used to know when two vehicles would touch.
VEHICLE_SIZE = {"car": (4.5, 1.8), "motorcycle": (2.2, 0.8), "bus": (12.0, 2.5), "truck": (9.0, 2.5)}

# How long a warning stays drawn on the live video after it was last true (seconds)
FLAG_HOLD = {"crash": 30, "wrong_way": 4, "weaving": 10, "near_miss": 4, "speeding": 3, "harsh_brake": 3}

# Used when a value is missing from config.yaml (older config files keep working)
DEFAULTS = {
    "enabled": True,
    "speed_limit_kmh": 60, "speeding_tolerance_kmh": 10, "speeding_seconds": 1.5,
    "dangerous_speed_over_kmh": 30,
    "harsh_brake_mps2": 4.5, "harsh_brake_min_speed_kmh": 25, "max_real_decel_mps2": 10,
    "weave_window_seconds": 8, "weave_min_swings": 3, "weave_min_swing_m": 0.8, "weave_max_swing_m": 4.5,
    "weave_min_speed_kmh": 20, "max_meters_per_pixel": 0.15,
    "ttc_seconds": 1.5, "ttc_alert_seconds": 0.75, "min_closing_kmh": 15, "near_miss_frames": 3,
    "crash_overlap_iou": 0.05, "crash_drop_kmh": 30, "crash_drop_window_s": 2.0, "crash_confirm_seconds": 5,
    "wrong_way_direction": None, "wrong_way_seconds": 2,
    "direction_names": {},
    "telegram_min_severity": "medium", "max_telegram_per_minute": 4,
}

DEFAULT_DIRECTIONS = {"+y": "toward the camera", "-y": "away from the camera",
                      "+x": "crossing left to right", "-x": "crossing right to left"}


# ====================================================================== small helpers
def velocity(track, window_s=1.0):
    """(vx, vy) in m/s from the last `window_s` seconds of the vehicle's path, or None."""
    h = track.history
    if len(h) < 2:
        return None
    t1, x1, y1 = h[-1]
    old = next(p for p in h if t1 - p[0] <= window_s)   # oldest point inside the window
    dt = t1 - old[0]
    if dt < 0.3:
        return None
    vx, vy = (x1 - old[1]) / dt, (y1 - old[2]) / dt
    if math.hypot(vx, vy) * 3.6 > 150:      # glitch: ID swap or outside the calibrated area
        return None
    return vx, vy


def direction_text(vel, names=None):
    """'toward the camera', 'away from the camera', ... (names can be set per camera,
    e.g. "+y": "southbound to Sports City", so officers know where the car is going)."""
    if vel is None or math.hypot(*vel) < 1.0:
        return None
    names = {**DEFAULT_DIRECTIONS, **(names or {})}
    vx, vy = vel
    if abs(vy) >= abs(vx):
        return names["+y" if vy > 0 else "-y"]
    return names["+x" if vx > 0 else "-x"]


_HUE_BINS = [0, 8, 20, 34, 85, 130, 160, 180]          # OpenCV hue goes 0..179
_HUE_NAMES = ["red", "orange", "yellow", "green", "blue", "purple", "red"]


def vehicle_color(frame, bbox):
    """Rough body color of a vehicle ("white", "red", ...) so officers can spot it.
    Looks at the middle of the box (the windows and the road around it are left out)."""
    x1, y1, x2, y2 = (int(v) for v in bbox)
    w, h = x2 - x1, y2 - y1
    crop = frame[max(0, y1 + h // 4):max(0, y2 - h // 4), max(0, x1 + w // 5):max(0, x2 - w // 5)]
    if crop.size == 0:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(int)
    hue, sat, val = hsv[:, 0], hsv[:, 1], hsv[:, 2]
    colorful = (sat > 90) & (val > 60)
    if colorful.mean() > 0.35:
        counts = np.histogram(hue[colorful], bins=_HUE_BINS)[0]
        votes = {}
        for name, n in zip(_HUE_NAMES, counts):
            votes[name] = votes.get(name, 0) + n
        return max(votes, key=votes.get)
    v = float(np.median(val))
    return "white" if v > 175 else "silver" if v > 115 else "grey" if v > 70 else "black"


def count_swings(values, min_swing):
    """How many times a sideways position swings across by at least `min_swing` meters.

        0 = straight   1 = one lane change   2 = overtake (out and back)   3+ = weaving

    Small wobbles (the detection box jitters by ~0.3 m) are ignored: a swing only
    counts once the car has moved back at least `min_swing` from its furthest point.
    Returns (number of swings, biggest swing in meters).
    """
    v = np.asarray(values, dtype=float)
    if len(v) < 3:
        return 0, 0.0
    k = min(5, len(v))
    v = np.convolve(v, np.ones(k) / k, mode="valid")      # smooth the jitter a little
    swings, biggest, direction = 0, 0.0, 0
    lo = hi = pivot = ext = v[0]
    lo_i = hi_i = 0
    for i, x in enumerate(v[1:], 1):
        if direction == 0:                                 # first swing: which way does it go?
            if x < lo:
                lo, lo_i = x, i
            if x > hi:
                hi, hi_i = x, i
            if hi - lo >= min_swing:
                direction = 1 if hi_i > lo_i else -1
                pivot, ext = (lo, hi) if direction == 1 else (hi, lo)
                swings = 1
        elif direction == 1:                               # moving one way ...
            if x > ext:
                ext = x
            elif ext - x >= min_swing:                     # ... and clearly back again
                biggest = max(biggest, ext - pivot)
                direction, pivot, ext = -1, ext, x
                swings += 1
        else:
            if x < ext:
                ext = x
            elif x - ext >= min_swing:
                biggest = max(biggest, pivot - ext)
                direction, pivot, ext = 1, ext, x
                swings += 1
    if swings:
        biggest = max(biggest, abs(ext - pivot))           # the swing still in progress
    return swings, float(biggest)


def time_to_collision(pa, va, pb, vb, length, width):
    """Seconds until vehicles a and b touch if both keep their speed and direction.

    pa, pb : positions (m)     va, vb : velocities (m/s)
    length : distance between the two measuring points when they touch front-to-back
    width  : the same, side-by-side
    Returns None if they never touch on their current paths (or already touch).

    We look along the direction of the faster vehicle and stretch the picture so the
    "touching zone" (length x width) becomes a circle of radius 1. Then it is school
    maths: when does a point moving in a straight line enter a circle?
    """
    fast = va if math.hypot(*va) >= math.hypot(*vb) else vb
    speed = math.hypot(*fast)
    if speed < 0.5:
        return None
    ux, uy = fast[0] / speed, fast[1] / speed             # along the road
    nx, ny = -uy, ux                                       # across the road
    rx, ry = pb[0] - pa[0], pb[1] - pa[1]
    wx, wy = vb[0] - va[0], vb[1] - va[1]
    p = ((rx * ux + ry * uy) / length, (rx * nx + ry * ny) / width)
    w = ((wx * ux + wy * uy) / length, (wx * nx + wy * ny) / width)
    a = w[0] ** 2 + w[1] ** 2
    b = 2 * (p[0] * w[0] + p[1] * w[1])
    c = p[0] ** 2 + p[1] ** 2 - 1
    if c <= 0 or a < 1e-9 or b >= 0:      # already touching, not moving, or moving apart
        return None
    disc = b * b - 4 * a * c
    if disc < 0:                          # they will pass each other without touching
        return None
    return (-b - math.sqrt(disc)) / (2 * a)


def vehicle_list(vehicles, frame, monitor, t, limit=40):
    """Every vehicle on the road right now, for the officer's "Vehicles right now" table.
    Words and numbers only (type, color, speed, warnings) - no pictures. Fastest first."""
    out = []
    for v in vehicles:
        flags = monitor.active_flags(v.track_id, t) if monitor else []
        out.append({"id": v.track_id, "type": v.cls_name,
                    "color": vehicle_color(frame, v.bbox) if frame is not None else None,
                    "speed": None if v.speed_kmh is None else round(v.speed_kmh, 1),
                    "stopped": v.stopped_since is not None,
                    "flags": [{"kind": k, "severity": s} for k, s in flags]})
    out.sort(key=lambda r: -(r["speed"] or 0))
    return out[:limit]


def _unit(vec):
    n = math.hypot(*vec)
    return (vec[0] / n, vec[1] / n) if n else None


def _pair(a, b):
    return (min(a.track_id, b.track_id), max(a.track_id, b.track_id))


# ====================================================================== the monitor
class BehaviorMonitor:
    """Feed it the tracked vehicles of every frame; it returns new incidents.

    Each incident is reported ONCE per vehicle (or pair of vehicles), so the police
    are not spammed while a car stays on screen. It is reported again only if it
    becomes more serious (e.g. a low near miss later turns out to be a crash).
    """

    def __init__(self, cfg=None, stopped_kmh=3.0):
        self.cfg = {**DEFAULTS, **(cfg or {})}
        self.stopped_kmh = stopped_kmh
        d = self.cfg.get("wrong_way_direction")
        self.legal_dir = _unit(d) if d else None
        self.reported = {}         # (kind, track ids) -> severity already reported
        self.flags = {}            # track_id -> {kind: (shown until, severity)}
        self.links = {}            # (id_a, id_b) -> (kind, shown until): line drawn between them
        self.conflicts = {}        # (id_a, id_b) -> near miss going on right now
        self.last_conflict = {}    # (id_a, id_b) -> (time it ended, smallest TTC): for the crash rule
        self.wrong_since = {}      # track_id -> since when it drives the wrong way
        self.next_weave_check = {}
        self.seen = {}             # track_id -> last time seen

    # ------------------------------------------------------------------ public
    def update(self, vehicles, persons, t):
        """vehicles: TrackState list (on the road, this frame). Returns a list of incidents:
        {"kind", "severity", "label", "tracks", "track_ids", "speed_kmh", "confidence", "details"}"""
        events = []
        for v in vehicles:
            self.seen[v.track_id] = t
            if v.speed_kmh is None or t - v.first_seen < 1.0:
                continue                      # brand-new track: not enough history yet
            for check in (self._speeding, self._harsh_brake, self._weaving, self._wrong_way):
                ev = check(v, t)
                if ev:
                    events.append(ev)
        events += self._near_misses(vehicles, t)
        events += self._crashes(vehicles, persons, t)
        self._forget(t)
        return events

    def active_flags(self, track_id, t):
        """Warnings to draw on this vehicle right now: [(kind, severity)], most serious first."""
        flags = [(k, sev) for k, (until, sev) in self.flags.get(track_id, {}).items() if until >= t]
        return sorted(flags, key=lambda f: -SEVERITY[f[1]])

    def active_links(self, t):
        """Pairs of vehicles to connect with a line on the video: [(id_a, id_b, kind)]."""
        return [(a, b, kind) for (a, b), (kind, until) in self.links.items() if until >= t]

    # ------------------------------------------------------------------ helpers
    def measurable(self, v, t, clean_for=2.0):
        """Can we trust this vehicle's position and speed right now? (see the top of this file)
        clean_for: no position/speed jump during the last this-many seconds."""
        if v.at_edge:
            return False
        if v.m_per_px is not None and v.m_per_px > self.cfg["max_meters_per_pixel"]:
            return False
        return v.glitch_at is None or t - v.glitch_at > clean_for

    def _flag(self, track_id, kind, severity, t):
        self.flags.setdefault(track_id, {})[kind] = (t + FLAG_HOLD[kind], severity)

    def _emit(self, kind, severity, tracks, t, **info):
        ids = tuple(sorted(tr.track_id for tr in tracks))
        if self.reported.get((kind, ids), -1) >= SEVERITY[severity]:
            return None                       # already reported (at this level or higher)
        self.reported[(kind, ids)] = SEVERITY[severity]
        return {"kind": kind, "severity": severity, "label": KINDS[kind][1], "t": t,
                "tracks": list(tracks), "track_ids": list(ids), **info}

    def _forget(self, t):
        """Drop everything about vehicles that left the picture more than 10 s ago."""
        gone = {tid for tid, last in self.seen.items() if t - last > 10}
        if not gone:
            return
        for tid in gone:
            for d in (self.seen, self.flags, self.wrong_since, self.next_weave_check):
                d.pop(tid, None)
        self.reported = {k: v for k, v in self.reported.items() if not gone & set(k[1])}
        for d in (self.links, self.last_conflict, self.conflicts):
            for key in [k for k in d if gone & set(k)]:
                del d[key]

    # ------------------------------------------------------------------ one vehicle
    def _speeding(self, v, t):
        c = self.cfg
        limit = c["speed_limit_kmh"]
        if not self.measurable(v, t, c["speeding_seconds"] + 1.0):
            return None
        recent = [(ts, s) for ts, s in v.speed_history if t - ts <= c["speeding_seconds"]]
        # Must be too fast for the WHOLE time window: one glitchy measurement is not enough
        if not limit or not recent or t - recent[0][0] < 0.8 * c["speeding_seconds"]:
            return None
        if min(s for _, s in recent) <= limit + c["speeding_tolerance_kmh"]:
            return None
        over = v.speed_kmh - limit
        sev = "medium" if over >= c["dangerous_speed_over_kmh"] else "low"
        self._flag(v.track_id, "speeding", sev, t)
        return self._emit("speeding", sev, [v], t, speed_kmh=v.speed_kmh, confidence=0.8,
                          details=f"{v.speed_kmh:.0f} km/h in a {limit:.0f} km/h zone (+{over:.0f} km/h)")

    def _harsh_brake(self, v, t):
        c = self.cfg
        if not self.measurable(v, t, 2.5):
            return None
        then = [(ts, s) for ts, s in v.speed_history if 0.9 <= t - ts <= 1.6]
        now = [(ts, s) for ts, s in v.speed_history if t - ts <= 0.3]
        if len(then) < 2 or not now:
            return None
        # Medians, so one glitchy speed value can't fake a hard stop
        t0, v0 = float(np.median([p[0] for p in then])), float(np.median([p[1] for p in then]))
        t1, v1 = float(np.median([p[0] for p in now])), float(np.median([p[1] for p in now]))
        if v0 < c["harsh_brake_min_speed_kmh"] or t1 - t0 < 0.5:
            return None
        decel = (v0 - v1) / 3.6 / (t1 - t0)
        # Tyres can't stop a car faster than ~1 g (10 m/s²): more than that is a measurement error
        if not c["harsh_brake_mps2"] <= decel <= c["max_real_decel_mps2"]:
            return None
        self._flag(v.track_id, "harsh_brake", "low", t)
        return self._emit("harsh_brake", "low", [v], t, speed_kmh=v0, confidence=0.7,
                          details=f"slowed from {v0:.0f} to {v1:.0f} km/h in {t1 - t0:.1f} s "
                                  f"({decel:.1f} m/s²)")

    def _weaving(self, v, t):
        c = self.cfg
        if t < self.next_weave_check.get(v.track_id, 0):
            return None
        self.next_weave_check[v.track_id] = t + 0.5          # twice a second is enough
        if not self.measurable(v, t, c["weave_window_seconds"]):
            return None
        pts = [p for p in v.history if t - p[0] <= c["weave_window_seconds"]]
        if len(pts) < 10 or pts[-1][0] - pts[0][0] < 3.0:
            return None
        span = pts[-1][0] - pts[0][0]
        dx, dy = pts[-1][1] - pts[0][1], pts[-1][2] - pts[0][2]
        avg_kmh = math.hypot(dx, dy) / span * 3.6
        if avg_kmh < c["weave_min_speed_kmh"]:
            return None
        # Sideways = ACROSS the road. The calibration's y axis runs along the road and x
        # across it, so for normal traffic sideways = x (cross traffic at a junction: y).
        # We don't fit a line to the path: that would turn one lane change into a fake zig-zag.
        side = [p[1] for p in pts] if abs(dy) >= abs(dx) else [p[2] for p in pts]
        swings, biggest = count_swings(side, c["weave_min_swing_m"])
        # A swing much wider than a lane is a turn at a junction or a tracking error, not weaving
        if swings < c["weave_min_swings"] or biggest > c["weave_max_swing_m"]:
            return None
        self._flag(v.track_id, "weaving", "medium", t)
        return self._emit("weaving", "medium", [v], t, speed_kmh=avg_kmh,
                          confidence=min(0.5 + 0.1 * swings, 0.9),
                          details=f"swung left-right {swings} times in {span:.0f} s (up to {biggest:.1f} m "
                                  f"sideways) at about {avg_kmh:.0f} km/h - drunk or sleepy driver, "
                                  f"or a problem with the car?")

    def _wrong_way(self, v, t):
        if self.legal_dir is None or not self.measurable(v, t, 2.0):
            return None
        vel = velocity(v)
        tid = v.track_id
        speed = math.hypot(*vel) if vel else 0.0
        against = speed * 3.6 >= 10 and (vel[0] * self.legal_dir[0] + vel[1] * self.legal_dir[1]) / speed < -0.7
        if not against:
            self.wrong_since.pop(tid, None)
            return None
        since = self.wrong_since.setdefault(tid, t)
        if t - since < self.cfg["wrong_way_seconds"]:
            return None
        self._flag(tid, "wrong_way", "high", t)
        return self._emit("wrong_way", "high", [v], t, speed_kmh=v.speed_kmh, confidence=0.85,
                          details=f"driving against the traffic for {t - since:.0f} s at {speed * 3.6:.0f} km/h")

    # ------------------------------------------------------------------ two vehicles
    def _near_misses(self, vehicles, t):
        c = self.cfg
        moving = []
        for v in vehicles:
            if t - v.first_seen < 1.0 or not v.history or not self.measurable(v, t, 1.5):
                continue
            vel = velocity(v, 0.6)        # short window: reacts quickly when a car brakes
            if vel is not None:
                moving.append((v, (v.history[-1][1], v.history[-1][2]), vel))

        in_conflict = set()
        min_closing = c["min_closing_kmh"] / 3.6
        for i, (a, pa, va) in enumerate(moving):
            for b, pb, vb in moving[i + 1:]:
                closing = math.hypot(vb[0] - va[0], vb[1] - va[1])
                # A queue creeping forward is not a near miss: they must approach FAST
                if closing < min_closing or math.dist(pa, pb) > 40:
                    continue
                la, wa = VEHICLE_SIZE.get(a.cls_name, (4.5, 1.8))
                lb, wb = VEHICLE_SIZE.get(b.cls_name, (4.5, 1.8))
                ttc = time_to_collision(pa, va, pb, vb, (la + lb) / 2, (wa + wb) / 2)
                if ttc is None or ttc > c["ttc_seconds"]:
                    continue
                key = _pair(a, b)
                in_conflict.add(key)
                k = self.conflicts.setdefault(key, {"frames": 0, "min_ttc": ttc, "closing": 0.0,
                                                    "tracks": (a, b)})
                k["frames"] += 1
                k["min_ttc"] = min(k["min_ttc"], ttc)
                k["closing"] = max(k["closing"], closing * 3.6)
                if k["frames"] >= c["near_miss_frames"]:        # seen on several frames = real
                    sev = "medium" if k["min_ttc"] <= c["ttc_alert_seconds"] else "low"
                    for tr in (a, b):
                        self._flag(tr.track_id, "near_miss", sev, t)
                    self.links[key] = ("near_miss", t + FLAG_HOLD["near_miss"])

        # A near miss is reported when it is OVER, with the closest moment (smallest TTC)
        events = []
        for key in [k for k in self.conflicts if k not in in_conflict]:
            k = self.conflicts.pop(key)
            if k["frames"] < c["near_miss_frames"]:
                continue
            self.last_conflict[key] = (t, k["min_ttc"])
            a, b = k["tracks"]
            sev = "medium" if k["min_ttc"] <= c["ttc_alert_seconds"] else "low"
            ev = self._emit("near_miss", sev, [a, b], t, ttc_s=k["min_ttc"],
                            speed_kmh=max(a.speed_kmh or 0, b.speed_kmh or 0),
                            confidence=0.8 if sev == "medium" else 0.7,
                            details=f"#{a.track_id} and #{b.track_id} were {k['min_ttc']:.1f} s from "
                                    f"colliding (approaching each other at {k['closing']:.0f} km/h)")
            if ev:
                events.append(ev)
        return events

    def _crashes(self, vehicles, persons, t):
        c = self.cfg
        events = []
        # (a crash itself makes the speed "jump", so only distance and cut-off boxes are checked here)
        stopped = [v for v in vehicles if v.stopped_since is not None and not v.at_edge
                   and (v.m_per_px is None or v.m_per_px <= self.cfg["max_meters_per_pixel"])]
        for i, a in enumerate(stopped):
            for b in stopped[i + 1:]:
                if iou(a.bbox, b.bbox) < c["crash_overlap_iou"]:
                    continue                                         # not touching
                drop = max(a.speed_drop_before_stop(c["crash_drop_window_s"]),
                           b.speed_drop_before_stop(c["crash_drop_window_s"]))
                if drop < c["crash_drop_kmh"]:
                    continue        # stopped gently: a normal queue (cars "touch" in the picture)
                stopped_for = min(a.stopped_for(t), b.stopped_for(t))
                if stopped_for < c["crash_confirm_seconds"]:
                    continue        # crashed cars don't drive on - wait a few seconds to be sure
                key = _pair(a, b)
                for tr in (a, b):
                    self._flag(tr.track_id, "crash", "high", t)
                self.links[key] = ("crash", t + FLAG_HOLD["crash"])
                score = 0.6
                evidence = [f"#{a.track_id} and #{b.track_id} stopped suddenly (speed fell {drop:.0f} km/h) "
                            f"and have been touching for {stopped_for:.0f} s"]
                prior = self.last_conflict.get(key)
                if prior and prior[0] >= max(a.stopped_since, b.stopped_since) - 5:
                    score += 0.25
                    evidence.append(f"a near miss ({prior[1]:.1f} s to collision) was seen just before")
                if any(_near(a.bbox, p) or _near(b.bbox, p) for p in persons):
                    score += 0.1
                    evidence.append("people on the road next to them")
                ev = self._emit("crash", "high", [a, b], t, speed_kmh=drop, confidence=min(score, 0.95),
                                details=", ".join(evidence))
                if ev:
                    events.append(ev)
        return events
