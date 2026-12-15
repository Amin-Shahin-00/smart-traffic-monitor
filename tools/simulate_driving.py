"""A SIMULATED camera with scripted dangerous driving - to demo the per-vehicle rules.

    python tools/simulate_driving.py --camera CAM03 --stream-port 8083
    python tools/simulate_driving.py --camera CAM03 --stream-port 8083 --telegram   # also send to Telegram
    python tools/simulate_driving.py --check        # run one full script fast, print what was found
    python tools/simulate_driving.py --export clips/cam03_traj.json   # car paths for tools/render_cam03.py

Real test videos rarely contain a crash or a drunk driver, so this tool drives
scripted cars on a 2-lane one-way road. If clips/cam03_render.mp4 + cam03_boxes.json
exist (a realistic 3D street rendered by tools/render_cam03.py from the SAME script),
the live view shows that video; otherwise it draws a simple bird's-eye view. Normal
traffic uses the right lane. This script repeats every 150 s in the fast lane:

    0:10  a car drives 105 km/h in a 60 km/h zone               -> SPEEDING (police alert)
    0:30  a car weaves left-right across its lane               -> WEAVING (police alert)
    0:55  a car brakes hard, the one behind nearly hits it      -> HARSH BRAKING + NEAR MISS
    1:20  the same, but the driver behind reacts too late       -> NEAR MISS + CRASH
    2:00  a car drives the wrong way                            -> WRONG WAY

Only the YOLO + tracking step is replaced by the script. The fake positions go
through the SAME code as real video: speed measurement, traffic/behavior.py,
the alert messages and pictures, and the dashboard. Everything is marked
SIMULATED. Never use simulated data as research results.
"""
import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic.alerts import TelegramNotifier                          # noqa: E402
from traffic.behavior import VEHICLE_SIZE, BehaviorMonitor, vehicle_list  # noqa: E402
from traffic.config import camera_info, load_config                  # noqa: E402
from traffic.congestion import GREEN, CongestionMonitor               # noqa: E402
from traffic.detector import TrackState, update_motion                # noqa: E402
from traffic.incidents import IncidentNotifier                        # noqa: E402
from traffic.live_stream import LiveStream                            # noqa: E402
from traffic.overlay import draw_overlay, label                       # noqa: E402
from traffic.reporter import Reporter                                 # noqa: E402

DT = 0.08                     # 12.5 updates per second, like the real camera program
CYCLE = 150                   # the script repeats every 150 s
ROAD_LEN = 130.0              # meters of road in view
W, H = 1280, 300              # picture size (pixels)
SCALE = W / ROAD_LEN          # pixels per meter
ROAD_TOP = 140                # pixel row of the road's left edge
FAST_LANE, SLOW_LANE = 1.75, 5.25   # lane centres, meters across the road
SCENES = [(10, "speeding"), (30, "weaving"), (55, "near_miss"), (80, "crash"), (120, "wrong_way")]
CLIPS = Path(__file__).resolve().parent.parent / "clips"
RENDER_VIDEO, RENDER_BOXES = CLIPS / "cam03_render.mp4", CLIPS / "cam03_boxes.json"
PALETTE = {"white": (235, 235, 235), "silver": (175, 175, 175), "black": (40, 40, 40), "red": (45, 45, 190),
           "blue": (170, 85, 35), "taxi": (40, 200, 235), "green": (60, 130, 50)}


def kmh(v):
    return v / 3.6


class SimCar:
    def __init__(self, tid, cls, x, y, v, color, role, **extra):
        self.tid, self.cls, self.x, self.y, self.v = tid, cls, x, y, v
        self.length, self.width = VEHICLE_SIZE[cls]
        self.color, self.color_name, self.role = PALETTE[color], color, role
        self.desired = abs(v)
        self.track = None
        self.brake_start = self.slow_since = self.crash_time = None
        self.__dict__.update(extra)

    def bbox(self):
        """Box in the bird's-eye picture (the road runs left -> right)."""
        return ((self.y - self.length / 2) * SCALE, ROAD_TOP + (self.x - self.width / 2) * SCALE,
                (self.y + self.length / 2) * SCALE, ROAD_TOP + (self.x + self.width / 2) * SCALE)


class World:
    """Moves the cars. Normal traffic keeps a safe distance; the scripted cars don't."""

    def __init__(self, seed=None, first_id=1):
        self.rng = random.Random(seed)
        self.noise = np.random.default_rng(seed)
        self.first_id = first_id     # each script cycle gets new track ids; car.tid - first_id is the same every cycle
        self.cars, self.next_id, self.passed = [], first_id, 0
        self.fired, self.next_gap = set(), 30.0

    def add(self, cls, x, y, v, color, role="traffic", **extra):
        car = SimCar(self.next_id, cls, x, y, v, color, role, **extra)
        self.next_id += 1
        self.cars.append(car)
        return car

    # ---------------------------------------------------------------- the script
    def run_script(self, t):
        cycle, tc = divmod(t, CYCLE)
        for start, name in SCENES:
            if tc >= start and (int(cycle), name) not in self.fired:
                self.fired.add((int(cycle), name))
                getattr(self, "scene_" + name)(t)

    def scene_speeding(self, t):
        self.add("car", FAST_LANE, -5, kmh(105), "red", "steady")

    def scene_weaving(self, t):
        self.add("car", FAST_LANE, -5, kmh(55), "white", "weaver", t0=t)

    def scene_near_miss(self, t):
        lead = self.add("car", FAST_LANE, -5, kmh(55), "taxi", "lead", brake_at_y=45, decel=7.0, min_v=kmh(15))
        self.add("car", FAST_LANE, -20, kmh(55), "blue", "follower", leader=lead, reaction=0.9, decel=8.0)

    def scene_crash(self, t):
        lead = self.add("car", FAST_LANE, -5, kmh(50), "silver", "lead", brake_at_y=55, decel=8.0, min_v=0.0)
        self.add("car", FAST_LANE, -21, kmh(50), "black", "follower", leader=lead, reaction=1.5, decel=4.0)

    def scene_wrong_way(self, t):
        self.add("car", FAST_LANE, ROAD_LEN + 5, -kmh(50), "green", "steady")

    # ---------------------------------------------------------------- normal traffic
    def spawn_traffic(self):
        lane = [c for c in self.cars if c.role == "traffic"]
        last = min(lane, key=lambda c: c.y, default=None)
        if last is None or last.y > self.next_gap:
            cls = self.rng.choices(["car", "truck", "bus"], [85, 10, 5])[0]
            v = kmh(self.rng.uniform(45, 57))
            self.add(cls, SLOW_LANE, -6, v if last is None else min(v, last.v + kmh(4)),
                     self.rng.choice(["white", "silver", "black", "taxi", "blue", "red", "white"]))
            self.next_gap = self.rng.uniform(22, 45)

    def _follow(self, car):
        ahead = [c for c in self.cars if c.role == "traffic" and c.y > car.y]
        target = car.desired
        if ahead:
            leader = min(ahead, key=lambda c: c.y)
            gap = leader.y - car.y - (leader.length + car.length) / 2
            safe = 5 + 1.5 * car.v
            if gap < safe:
                target = min(target, leader.v * max(0.0, gap / safe))
        # gentle: at most 2.5 m/s² braking, 1 m/s² speeding up (a normal, careful driver)
        car.v = max(target, car.v - 2.5 * DT) if car.v > target else min(target, car.v + 1.0 * DT)

    # ---------------------------------------------------------------- one time step
    def step(self, t):
        self.run_script(t)
        self.spawn_traffic()
        for car in self.cars:
            if car.crash_time is not None:
                continue                                     # crashed: stays where it is
            if car.role == "traffic":
                self._follow(car)
            elif car.role == "weaver":
                car.x = FAST_LANE + 0.9 * math.sin(2 * math.pi * (t - car.t0) / 3.0)
            elif car.role == "lead":
                if car.brake_start is None and car.y >= car.brake_at_y:
                    car.brake_start = t
                if car.brake_start is not None and car.slow_since is None:
                    car.v = max(car.min_v, car.v - car.decel * DT)
                    if car.v <= car.min_v:
                        car.slow_since = t
                elif car.slow_since is not None and car.min_v > 0 and t - car.slow_since > 2.0:
                    car.v = min(car.desired, car.v + 1.5 * DT)  # drives on after the scare
            elif car.role == "follower":
                lead = car.leader
                if lead.brake_start is not None and t >= lead.brake_start + car.reaction:
                    car.v = max(lead.v, car.v - car.decel * DT) if car.v > lead.v else \
                        min(lead.v, car.v + 1.5 * DT)
            car.y += car.v * DT

        # rear-end crash: the follower reached the leader
        for car in self.cars:
            if car.role == "follower" and car.crash_time is None:
                lead = car.leader
                touch = (lead.length + car.length) / 2
                if lead.y - car.y <= touch - 0.8:
                    car.y = lead.y - touch + 0.8             # bumpers pushed 0.8 m into each other
                    car.v = lead.v = 0.0
                    car.crash_time = lead.crash_time = t

        # cars that left the road, and crashed cars after the tow truck came (25 s)
        keep = []
        for car in self.cars:
            gone = car.y > ROAD_LEN + 8 or (car.v < 0 and car.y < -8)
            towed = car.crash_time is not None and t - car.crash_time > 25
            if gone and car.v > 0:
                self.passed += 1
            if not (gone or towed):
                keep.append(car)
        self.cars = keep

    def visible_tracks(self, t, boxes=None):
        """What the camera 'sees': the same TrackState objects YOLO + the tracker would make.
        boxes = {local id: box} from the 3D render (None = bird's-eye drawing)."""
        out = []
        for car in self.cars:
            box = car.bbox() if boxes is None else boxes.get(str(car.tid - self.first_id))
            if box is None or (boxes is None and not -3 <= car.y <= ROAD_LEN + 3):
                car.track = None
                continue
            if car.track is None:
                car.track = TrackState(car.tid, car.cls, box, first_seen=t, last_seen=t)
            tr = car.track
            tr.bbox, tr.last_seen = box, t
            tr.pixel_trail.append(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))
            # a little measurement noise, like a real detection box
            nx, ny = self.noise.normal(0, 0.05, 2)
            update_motion(tr, t, car.x + nx, car.y + ny)
            out.append(tr)
        return out


def render(world):
    """Bird's-eye picture of the road."""
    img = np.full((H, W, 3), (60, 105, 55), np.uint8)                 # grass
    bottom = int(ROAD_TOP + 7 * SCALE)
    cv2.rectangle(img, (0, ROAD_TOP), (W, bottom), (85, 85, 85), -1)
    cv2.line(img, (0, ROAD_TOP), (W, ROAD_TOP), (230, 230, 230), 2)
    cv2.line(img, (0, bottom), (W, bottom), (230, 230, 230), 2)
    mid = int(ROAD_TOP + 3.5 * SCALE)
    for m in range(0, int(ROAD_LEN), 12):                              # dashed lane line
        cv2.line(img, (int(m * SCALE), mid), (int((m + 3) * SCALE), mid), (230, 230, 230), 2)
    for car in world.cars:
        x1, y1, x2, y2 = (int(v) for v in car.bbox())
        cv2.rectangle(img, (x1, y1), (x2, y2), car.color, -1)
        front = x2 - int(0.3 * (x2 - x1)) if car.v >= 0 else x1 + int(0.15 * (x2 - x1))
        cv2.rectangle(img, (front, y1 + 2), (front + int(0.15 * (x2 - x1)), y2 - 2), (50, 40, 30), -1)
    label(img, "SIMULATED CAMERA - bird's-eye view of a one-way road  ->", (10, H - 14), (255, 255, 255), 0.5)
    return img


class RenderedVideo:
    """The 3D street video from tools/render_cam03.py: frame k shows the script at k * DT,
    and boxes(k) are the cars' outlines in that frame (projected from the 3D scene)."""

    def __init__(self):
        meta = json.loads(RENDER_BOXES.read_text(encoding="utf-8"))
        self.width, self.height, self.road, self.frames = meta["width"], meta["height"], meta["road"], meta["frames"]
        self.cap, self.img = None, None

    def frame(self, k):
        """Called once per step, in order (k = 0 starts the video again)."""
        if k == 0 or self.cap is None:
            if self.cap is not None:
                self.cap.release()
            self.cap = cv2.VideoCapture(str(RENDER_VIDEO))
        ok, img = self.cap.read()
        if ok:
            self.img = img
        return self.img.copy()             # last frame again if the video is a little short

    def boxes(self, k):
        return self.frames[min(k, len(self.frames) - 1)]


def export_trajectories(path):
    """One script cycle, every step: [local id, type, color, x, y, speed m/s, crashed] per car."""
    world = World(seed=1)
    frames = []
    for k in range(int(round(CYCLE / DT))):
        world.step(k * DT)
        frames.append([[c.tid - world.first_id, c.cls, c.color_name, round(c.x, 3), round(c.y, 3),
                        round(c.v, 3), c.crash_time is not None] for c in world.cars])
    Path(path).write_text(json.dumps({"dt": DT, "road_length": ROAD_LEN, "lane_width": 3.5,
                                      "vehicle_size": VEHICLE_SIZE, "frames": frames}), encoding="utf-8")
    print(f"wrote {len(frames)} steps to {path}")


def sim_config(camera_id, video=None):
    cfg = load_config()
    if video:
        road, width = video.road, video.width
    else:
        road, width = [[0, ROAD_TOP], [W, ROAD_TOP], [W, int(ROAD_TOP + 7 * SCALE)], [0, int(ROAD_TOP + 7 * SCALE)]], W
    cfg["congestion"].update(road_polygon=road, count_line=None)
    cfg["behavior"].update(wrong_way_direction=[0, 1],
                           direction_names={"+y": "eastbound (with the traffic)",
                                            "-y": "westbound (AGAINST the traffic)"})
    # The pictures are drawings/renders - there are no real faces or plates to blur or shrink away
    cfg["privacy"].update(blur_faces=False, blur_plates=False, snapshot_max_width=width)
    return cfg, camera_info(cfg, camera_id)


def main():
    ap = argparse.ArgumentParser(description="Simulated camera with scripted dangerous driving")
    ap.add_argument("--camera", default="CAM03")
    ap.add_argument("--stream-port", type=int, default=None, help="officer live view port, e.g. 8083")
    ap.add_argument("--telegram", action="store_true", help="also send the police alerts to Telegram")
    ap.add_argument("--check", action="store_true",
                    help="run one full script as fast as possible (no dashboard), print the incidents")
    ap.add_argument("--export", metavar="JSON", help="write one script cycle of car paths (for render_cam03.py)")
    ap.add_argument("--flat", action="store_true", help="bird's-eye drawing even if the 3D video exists")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if args.export:
        export_trajectories(args.export)
        return

    video = RenderedVideo() if not args.flat and RENDER_VIDEO.exists() and RENDER_BOXES.exists() else None
    cfg, cam = sim_config(args.camera, video)
    world = World(seed=1)
    behavior = BehaviorMonitor(cfg["behavior"], cfg["causes"]["stopped_speed_kmh"])

    if args.check:
        found = []
        for step in range(int(CYCLE / DT)):
            t = step * DT
            world.step(t)
            for inc in behavior.update(world.visible_tracks(t), [], t):
                found.append(inc)
                print(f"  {t:6.1f} s  {inc['severity']:6}  {inc['kind']:11}  {inc['details']}")
        print(f"{len(found)} incidents in one {CYCLE} s script")
        return

    reporter = Reporter(cfg, "direct")
    telegram = TelegramNotifier(cfg["telegram"]) if args.telegram else None
    dashboard_url = cfg["server"].get("public_url") or cfg["server"]["url"]
    notifier = IncidentNotifier(cfg, cam, reporter, telegram, note="SIMULATED",
                                live_url=f"{dashboard_url}/officer?camera={cam['id']}")
    congestion = CongestionMonitor(cfg["congestion"])
    shape_only = np.empty((video.height, video.width, 3) if video else (H, W, 3), np.uint8)
    steps_per_cycle = int(round(CYCLE / DT))
    stream, stream_url = None, None
    if args.stream_port:
        stream = LiveStream(args.stream_port, "127.0.0.1").start()
        stream_url = f"http://127.0.0.1:{args.stream_port}/stream.mjpg"

    status, values = GREEN, {"occupancy": 0.0, "avg_speed": None, "n_vehicles": 0, "rising": False}
    last_report, last_cong, step = -1e9, -1e9, 0
    start = time.time()
    print(f"Simulated dangerous-driving camera running as {cam['name']} ({cam['id']}), "
          f"{'3D street video' if video else 'bird-eye drawing'}. "
          f"Scenes every {CYCLE} s: " + ", ".join(f"{s}s {n}" for s, n in SCENES) + ". Ctrl+C to stop.")
    try:
        while True:
            t = step * DT
            cycle, k = divmod(step, steps_per_cycle)
            step += 1
            if k == 0 and cycle:
                # replay the same script (so it matches the video) with new track ids
                world = World(seed=1, first_id=1 + cycle * 10000)
            ahead = start + t - time.time()
            if ahead > 0:
                time.sleep(ahead)
            world.step(k * DT)
            img = video.frame(k) if video else None      # read every step: the video plays in order
            vehicles = world.visible_tracks(t, video.boxes(k) if video else None)
            incidents = behavior.update(vehicles, [], t)
            report_due = t - last_report >= cfg["server"]["report_every_seconds"]
            watching = stream is not None and stream.viewers > 0
            frame = (img if video else render(world)) if (incidents or report_due or watching) else None
            result = {"vehicles": vehicles, "vehicle_boxes": [v.bbox for v in vehicles], "persons": [],
                      "total_count": world.passed, "n_vehicles": len(vehicles)}
            for inc in incidents:
                notifier.handle(inc, frame, result)

            if t - last_cong >= 0.5:
                last_cong = t
                speeds = [v.speed_kmh for v in vehicles if v.speed_kmh is not None]
                occ = congestion.measure_occupancy(shape_only, result["vehicle_boxes"])
                status, values = congestion.update(t, occ, sum(speeds) / len(speeds) if speeds else None,
                                                   len(vehicles))
            if report_due:
                last_report = t
                speeds = [v.speed_kmh for v in vehicles if v.speed_kmh is not None]
                reporter.send("reading", {
                    "camera_id": cam["id"], "ts": time.time(), "status": status,
                    "vehicles": values["n_vehicles"], "avg_speed": values["avg_speed"],
                    "occupancy": values["occupancy"], "flow_per_min": 0, "condition": "day",
                    "problem_since": None, "cause": None, "emergency": False, "light_mode": "ADAPTIVE",
                    "stream_url": stream_url, "tracked": vehicle_list(vehicles, frame, behavior, t),
                    "max_speed": max(speeds, default=None), "speed_limit": cfg["behavior"]["speed_limit_kmh"]})
            if watching:
                view = draw_overlay(frame.copy(), result, status, values, None, cfg, "-", [], behavior, t)
                stream.update(view)
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
