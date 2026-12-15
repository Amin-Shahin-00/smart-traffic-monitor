"""Vehicle detection, tracking, counting and speed estimation.

How it works, step by step, for every video frame:
  1. YOLO finds every car / bus / motorcycle / truck / person and draws a box.
  2. The tracker (ByteTrack, built into Ultralytics) gives each vehicle an ID
     number that stays the same from frame to frame -> we can follow it.
  3. For each vehicle we remember where it was (in meters) over time
     -> that gives its speed.
  4. When a vehicle crosses the virtual "count line" we count it once.
"""
import sys
from collections import deque
from dataclasses import dataclass, field

from .speed import SpeedEstimator


@dataclass
class TrackState:
    """Everything we remember about one tracked vehicle."""
    track_id: int
    cls_name: str
    bbox: tuple                     # (x1, y1, x2, y2) in pixels
    first_seen: float
    last_seen: float
    # ~12 s of path at 12 fps: long enough to see a car weaving left-right (traffic/behavior.py)
    history: deque = field(default_factory=lambda: deque(maxlen=150))        # (t, x_m, y_m)
    speed_history: deque = field(default_factory=lambda: deque(maxlen=150))  # (t, km/h)
    pixel_trail: deque = field(default_factory=lambda: deque(maxlen=150))    # (x, y) foot point in pixels
    pre_stop_speeds: list = field(default_factory=list)  # speeds in the 5 s before it last stopped
    speed_kmh: float = None         # smoothed current speed
    stopped_since: float = None     # when it stopped moving (None = moving)
    line_side: int = 0              # which side of the count line it is on
    counted: bool = False
    # How much we can trust the measurements right now (used by traffic/behavior.py):
    m_per_px: float = None          # meters per pixel where the vehicle is (far away = coarse)
    at_edge: bool = False           # box touches the picture border = vehicle partly out of view
    glitch_at: float = None         # last time its position/speed jumped impossibly (ID swap, occlusion)

    def stopped_for(self, now):
        return 0.0 if self.stopped_since is None else now - self.stopped_since

    def speed_drop_before_stop(self, window_s=3.0):
        """Biggest speed in the few seconds before stopping minus current speed.
        A big drop in a short time looks like a crash (sudden stop).

        The speeds from just before the stop are kept separately (pre_stop_speeds):
        the normal speed history slowly fills up with 0 km/h while the vehicle stands
        still, and the "sudden stop" would be forgotten after a few seconds."""
        if self.stopped_since is None:
            return 0.0
        source = self.pre_stop_speeds or self.speed_history
        start = self.stopped_since - window_s
        before = [s for t, s in source if start <= t <= self.stopped_since]
        return max(before, default=0.0) - (self.speed_kmh or 0.0)


def update_motion(track, t, mx, my, max_speed=150, stopped_kmh=3.0):
    """Add the vehicle's newest road position (meters) and update its speed and
    "stopped" state. Used by the real detector AND the driving simulator, so both
    measure speed in exactly the same way."""
    if track.history:
        t0, x0, y0 = track.history[-1]
        if t > t0 and ((mx - x0) ** 2 + (my - y0) ** 2) ** 0.5 / (t - t0) * 3.6 > max_speed:
            track.glitch_at = t        # the box jumped: tracker swapped IDs or the car was half hidden
    track.history.append((t, mx, my))
    raw = SpeedEstimator.speed_from_history(list(track.history))
    if raw is not None and raw > max_speed:
        # Impossible speed = a glitch: the vehicle is outside the calibrated area
        # (far away, near the horizon) or the tracker swapped two IDs. Ignore it.
        raw = None
        track.glitch_at = t
    if raw is None:
        return
    # Exponential smoothing: 50% new value, 50% old value -> steadier numbers
    new = raw if track.speed_kmh is None else 0.5 * raw + 0.5 * track.speed_kmh
    if track.speed_history:
        tp, sp = track.speed_history[-1]
        if t > tp and abs(new - sp) / 3.6 / (t - tp) > 20:
            track.glitch_at = t        # speed changed faster than 2 g: a measurement jump
    track.speed_kmh = new
    track.speed_history.append((t, track.speed_kmh))
    if track.speed_kmh < stopped_kmh:
        if track.stopped_since is None:
            track.stopped_since = t
            track.pre_stop_speeds = [p for p in track.speed_history if p[0] >= t - 5.0]
    else:
        track.stopped_since = None


def _side_of_line(point, line):
    """+1 if the point is on one side of the line, -1 on the other, 0 on it."""
    (x1, y1), (x2, y2) = line
    cross = (x2 - x1) * (point[1] - y1) - (y2 - y1) * (point[0] - x1)
    return (cross > 0) - (cross < 0)


def _point_in_polygon(point, polygon):
    """Ray-casting test: is the point inside the road polygon?"""
    x, y = point
    inside = False
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < x_cross:
                inside = not inside
    return inside


def _lapjv_scipy(cost, extend_cost=True, cost_limit=float("inf"), return_cost=True):
    """Same answer format as lap.lapjv, using SciPy: pairs costing more than cost_limit stay unmatched."""
    import numpy as np
    from scipy.optimize import linear_sum_assignment
    cost = np.asarray(cost, dtype=float)
    x, y = np.full(cost.shape[0], -1, int), np.full(cost.shape[1], -1, int)
    total = 0.0
    if cost.size:
        for r, c in zip(*linear_sum_assignment(cost)):
            if cost[r, c] <= cost_limit:
                x[r], y[c] = c, r
                total += cost[r, c]
    return total, x, y


def _work_around_blocked_dlls():
    """Windows Smart App Control can block unsigned DLLs inside 'lap' (YOLO's tracker) and
    'torchvision' (only its NMS is used). Give YOLO small stand-ins that do the same job."""
    import types
    try:
        import lap  # noqa: F401
    except ImportError:
        sys.modules["lap"] = types.SimpleNamespace(__version__="scipy-fallback", lapjv=_lapjv_scipy)
    try:
        import torchvision  # noqa: F401
    except Exception:          # a blocked DLL shows up as ImportError or RuntimeError here
        for name in [m for m in sys.modules if m == "torchvision" or m.startswith("torchvision.")]:
            del sys.modules[name]
        from ultralytics.utils.nms import TorchNMS     # Ultralytics' own NMS, same result as torchvision's
        stub = types.ModuleType("torchvision")
        stub.ops = types.SimpleNamespace(nms=TorchNMS.nms)
        sys.modules["torchvision"] = stub


class VehicleDetector:
    def __init__(self, cfg):
        _work_around_blocked_dlls()
        from ultralytics import YOLO  # imported here so the other modules work without it

        det = cfg["detection"]
        self.model = YOLO(det["model"])        # downloads yolov8n.pt the first time
        self.image_size = det["image_size"]
        self.vehicle_classes = {int(k): v for k, v in det["vehicle_classes"].items()}
        self.person_class = det["person_class"]
        self.speed = SpeedEstimator(cfg["calibration"])
        self.max_speed = cfg["calibration"].get("max_speed_kmh", 150)
        self.road_polygon = cfg["congestion"]["road_polygon"]
        self.count_line = cfg["congestion"].get("count_line")
        self.stopped_kmh = cfg["causes"]["stopped_speed_kmh"]

        self.tracks = {}                       # track_id -> TrackState
        self.counts = {name: 0 for name in self.vehicle_classes.values()}
        self.crossing_times = deque(maxlen=2000)  # time of each line crossing
        self.new_vehicles = 0                     # vehicles that entered the view (ever)
        self.started_at = None

    # ------------------------------------------------------------------
    def process(self, frame, t, confidence):
        """Analyze one frame taken at time `t` (seconds). Returns a result dict."""
        if self.started_at is None:
            self.started_at = t
        h, w = frame.shape[:2]
        self.frame_size = (w, h)
        if self.count_line is None:  # default: horizontal line at 75% of the height
            self.count_line = [[0, int(h * 0.75)], [w, int(h * 0.75)]]

        classes = list(self.vehicle_classes) + [self.person_class]
        # persist=True keeps the same IDs between calls (that's the tracking part)
        result = self.model.track(frame, persist=True, conf=confidence, imgsz=self.image_size,
                                  classes=classes, tracker="bytetrack.yaml", verbose=False)[0]

        persons = []
        seen_ids = set()
        boxes = result.boxes
        if boxes is not None and len(boxes):
            xyxy = boxes.xyxy.cpu().numpy()
            cls = boxes.cls.cpu().numpy().astype(int)
            ids = boxes.id.cpu().numpy().astype(int) if boxes.id is not None else [None] * len(cls)
            for box, c, tid in zip(xyxy, cls, ids):
                box = tuple(float(v) for v in box)
                if c == self.person_class:
                    persons.append(box)
                elif tid is not None and c in self.vehicle_classes:
                    self._update_track(int(tid), self.vehicle_classes[c], box, t)
                    seen_ids.add(int(tid))

        # Forget vehicles that disappeared more than 2 seconds ago
        for tid in [k for k, v in self.tracks.items() if t - v.last_seen > 2.0]:
            del self.tracks[tid]

        return self._summary(t, persons, seen_ids)

    # ------------------------------------------------------------------
    def _update_track(self, tid, cls_name, box, t):
        x1, y1, x2, y2 = box
        # Bottom-centre of the box = where the tyres touch the road.
        # (The road calibration is on the ground, so this point is the accurate one.)
        foot = ((x1 + x2) / 2, y2)

        track = self.tracks.get(tid)
        if track is None:
            self.new_vehicles += 1     # a vehicle ARRIVED in view (used by the smart traffic light)
            track = TrackState(tid, cls_name, box, first_seen=t, last_seen=t,
                               line_side=_side_of_line(foot, self.count_line))
            self.tracks[tid] = track
        track.bbox, track.last_seen = box, t
        track.pixel_trail.append(foot)

        mx, my = self.speed.to_meters(*foot)
        # How coarse is the measurement here? Far from the camera one pixel can be half a meter.
        ax, ay = self.speed.to_meters(foot[0] + 1, foot[1])
        bx, by = self.speed.to_meters(foot[0], foot[1] + 1)
        track.m_per_px = max(((ax - mx) ** 2 + (ay - my) ** 2) ** 0.5, ((bx - mx) ** 2 + (by - my) ** 2) ** 0.5)
        w, h = self.frame_size
        track.at_edge = x1 <= 2 or y1 <= 2 or x2 >= w - 2 or y2 >= h - 2
        update_motion(track, t, mx, my, self.max_speed, self.stopped_kmh)

        # Line crossing: the side changed since last frame -> count it (only once)
        side = _side_of_line(foot, self.count_line)
        if side != 0 and track.line_side != 0 and side != track.line_side and not track.counted:
            track.counted = True
            self.counts[cls_name] = self.counts.get(cls_name, 0) + 1
            self.crossing_times.append(t)
        if side != 0:
            track.line_side = side

    # ------------------------------------------------------------------
    def flow_per_minute(self, t, window_s=60.0):
        """How many vehicles crossed the count line in the last minute."""
        recent = sum(1 for ct in self.crossing_times if t - ct <= window_s)
        elapsed = min(window_s, max(t - (self.started_at or t), 1.0))
        return recent * 60.0 / elapsed

    def _summary(self, t, persons, seen_ids):
        on_road = [tr for tid, tr in self.tracks.items()
                   if tid in seen_ids and _point_in_polygon(
                       ((tr.bbox[0] + tr.bbox[2]) / 2, tr.bbox[3]), self.road_polygon)]
        speeds = [tr.speed_kmh for tr in on_road if tr.speed_kmh is not None]
        return {
            "t": t,
            "vehicles": on_road,                      # list of TrackState currently on the road
            "vehicle_boxes": [tr.bbox for tr in self.tracks.values() if tr.track_id in seen_ids],
            "persons": persons,
            "n_vehicles": len(on_road),
            "avg_speed": sum(speeds) / len(speeds) if speeds else None,
            "counts": dict(self.counts),              # total crossed, per class
            "total_count": sum(self.counts.values()),
            "flow_per_min": self.flow_per_minute(t),
            "last_crossing": self.crossing_times[-1] if self.crossing_times else None,
        }
