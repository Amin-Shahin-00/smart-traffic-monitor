"""Make an example video: the smart traffic light gives more green to the busier direction.

    python tools/make_traffic_light_video.py
    -> results/traffic_light_demo.mp4  (about 45 s, plays in PowerPoint, phones, browsers)

What you see:
  LEFT  = a normal FIXED timer (40 s green for each direction, like most lights today)
  RIGHT = our SMART light (green time shared by how many cars are waiting)
Both sides get EXACTLY the same cars at the same moments (same random seed),
so any difference is only because of the light.

Story (10 simulated minutes, shown 10x faster):
  minutes 0-5:  North-South is much busier -> the smart light gives N-S the long green
  minutes 5-10: East-West becomes busier   -> the smart light switches the long green to E-W

Honesty rule: we run 20 different random "days" and show the one closest to the
average result (not the best one). The end card shows the 20-run average.
(With only 3 minutes per half the smart light did NOT win: it needs about one
90-second cycle of counting cars before it adapts.)
"""
import statistics
import subprocess
import sys
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic.config import PROJECT_ROOT, load_config   # noqa: E402
from traffic.simulation import run_simulation          # noqa: E402

W, H, FPS = 1280, 720, 30
FRAMES_PER_SECOND_SIM = 3            # 3 video frames per simulated second -> 10x speed
SWITCH_MIN = 5
SCENARIO = {
    "minutes": 2 * SWITCH_MIN,
    "saturation_flow": 0.8,
    "arrivals": [
        (0, {"NS": 0.36, "EW": 0.08}),            # ~1300 cars/h vs ~290 cars/h
        (SWITCH_MIN, {"NS": 0.08, "EW": 0.36}),   # the busy direction switches
    ],
}
RUNS = 20
# Colors (OpenCV uses Blue, Green, Red)
GRASS, ROAD, LINE, TEXT, MUTED = (60, 95, 60), (70, 70, 70), (230, 230, 230), (255, 255, 255), (200, 200, 200)
LIGHT_ON = {"red": (40, 40, 230), "yellow": (0, 200, 255), "green": (60, 200, 60)}
CAR_NS, CAR_EW = (200, 140, 50), (60, 120, 230)          # blue-ish N-S cars, orange E-W cars
FONT = cv2.FONT_HERSHEY_SIMPLEX

# Panel geometry (each panel is 640 px wide)
CX, CY, HALF = 380, 390, 45          # intersection centre and half road width
STOP_N, STOP_W = CY - HALF - 8, CX - HALF - 8
CAR_LONG, CAR_SHORT, GAP = 22, 14, 27


def text(img, s, x, y, size=0.6, color=TEXT, bold=1, center=False):
    if center:
        (tw, _), _ = cv2.getTextSize(s, FONT, size, bold)
        x = int(x - tw / 2)
    cv2.putText(img, s, (int(x), int(y)), FONT, size, (0, 0, 0), bold + 3, cv2.LINE_AA)
    cv2.putText(img, s, (int(x), int(y)), FONT, size, color, bold, cv2.LINE_AA)


def draw_light(img, x, y, state, label):
    cv2.rectangle(img, (x, y), (x + 26, y + 70), (25, 25, 25), -1)
    for i, name in enumerate(("red", "yellow", "green")):
        on = state == name
        cv2.circle(img, (x + 13, y + 12 + i * 23), 9, LIGHT_ON[name] if on else (55, 55, 55), -1)
    text(img, label, x - 4, y - 6, 0.45)


def draw_road(panel):
    panel[:] = GRASS
    cv2.rectangle(panel, (CX - HALF, 95), (CX + HALF, H), ROAD, -1)        # north-south road
    cv2.rectangle(panel, (0, CY - HALF), (640, CY + HALF), ROAD, -1)       # east-west road
    for y in range(100, H, 30):                                            # centre dashes
        if not CY - HALF < y < CY + HALF:
            cv2.line(panel, (CX, y), (CX, y + 14), LINE, 2)
    for x in range(0, 640, 30):
        if not CX - HALF < x < CX + HALF:
            cv2.line(panel, (x, CY), (x + 14, CY), LINE, 2)
    cv2.line(panel, (CX - HALF, STOP_N + 6), (CX, STOP_N + 6), LINE, 3)    # stop lines
    cv2.line(panel, (STOP_W + 6, CY), (STOP_W + 6, CY + HALF), LINE, 3)


def draw_panel(panel, title, color, f, movers, t_sim):
    draw_road(panel)
    q = f["queues"]
    # Waiting cars, queued back from the stop lines
    lane_ns, lane_ew = CX - HALF // 2, CY + HALF // 2
    for i in range(min(q["NS"], 8)):
        y = STOP_N - i * GAP
        cv2.rectangle(panel, (lane_ns - CAR_SHORT // 2, y - CAR_LONG), (lane_ns + CAR_SHORT // 2, y), CAR_NS, -1)
    for i in range(min(q["EW"], 11)):
        x = STOP_W - i * GAP
        cv2.rectangle(panel, (x - CAR_LONG, lane_ew - CAR_SHORT // 2), (x, lane_ew + CAR_SHORT // 2), CAR_EW, -1)
    if q["NS"] > 8:
        text(panel, f"+{q['NS'] - 8} more", lane_ns - 70, 118, 0.5, (180, 220, 255))
    if q["EW"] > 11:
        text(panel, f"+{q['EW'] - 11} more", 6, lane_ew + 40, 0.5, (180, 220, 255))
    # Cars driving through the intersection
    for m in movers:
        age = t_sim - m["start"]
        if age < 0:
            continue
        dist = age * 110
        if m["dir"] == "NS":
            y = STOP_N + dist
            if y < H:
                cv2.rectangle(panel, (lane_ns - 7, int(y) - CAR_LONG), (lane_ns + 7, int(y)), CAR_NS, -1)
        else:
            x = STOP_W + dist
            if x < 640:
                cv2.rectangle(panel, (int(x) - CAR_LONG, lane_ew - 7), (int(x), lane_ew + 7), CAR_EW, -1)
    # Traffic lights
    draw_light(panel, CX - HALF - 40, STOP_N - 80, f["lights"]["NS"], "N-S")
    draw_light(panel, CX - HALF - 80, CY + HALF + 12, f["lights"]["EW"], "E-W")
    # Queue counters
    text(panel, f"{q['NS']} waiting", CX + HALF + 10, STOP_N - 10, 0.6, (180, 220, 255), 2)
    text(panel, f"{q['EW']} waiting", 10, CY - HALF - 12, 0.6, (180, 220, 255), 2)
    # Header
    cv2.rectangle(panel, (0, 0), (640, 92), (30, 30, 30), -1)
    cv2.rectangle(panel, (0, 0), (640, 6), color, -1)
    text(panel, title, 320, 36, 0.85, color, 2, center=True)
    g = f["greens"]
    if g:
        text(panel, f"Green time per cycle:  N-S {g.get('NS', 0):.0f} s   |   E-W {g.get('EW', 0):.0f} s",
             320, 64, 0.55, MUTED, 1, center=True)
    text(panel, f"Average wait so far: {f['avg_delay']:.0f} s per car", 320, 86, 0.55, TEXT, 1, center=True)
    # Green-split bar (how the cycle is shared)
    if g:
        total = max(g.get("NS", 0) + g.get("EW", 0), 1)
        split = int(560 * g.get("NS", 0) / total)
        cv2.rectangle(panel, (40, H - 92), (40 + split, H - 80), CAR_NS, -1)
        cv2.rectangle(panel, (40 + split, H - 92), (600, H - 80), CAR_EW, -1)
        text(panel, "N-S share", 40, H - 98, 0.45, MUTED)
        text(panel, "E-W share", 525, H - 98, 0.45, MUTED)


def movers_from(frames):
    """Every car that left the queue in the simulation drives through the intersection."""
    movers = []
    for f in frames:
        for d, n in f["departed"].items():
            for k in range(n):
                movers.append({"dir": d, "start": f["t"] + k / n})
    return movers


def card(lines, sub=None):
    img = np.full((H, W, 3), (30, 30, 30), np.uint8)
    y = H // 2 - 40 * len(lines) // 2
    for i, (s, size, color) in enumerate(lines):
        text(img, s, W // 2, y + i * 60, size, color, 2, center=True)
    if sub:
        text(img, sub, W // 2, H - 60, 0.6, MUTED, 1, center=True)
    return img


def main():
    tl = load_config()["traffic_light"]
    # 20 random "days" -> average result, and the most TYPICAL day to show in the video
    gains = []
    for seed in range(RUNS):
        f = run_simulation(tl, adaptive=False, scenario=SCENARIO, seed=seed)["avg_delay_s"]
        s = run_simulation(tl, adaptive=True, scenario=SCENARIO, seed=seed)["avg_delay_s"]
        gains.append((seed, f, s, (f - s) / f))
    mean_gain = statistics.mean(g[3] for g in gains)
    wins = sum(1 for g in gains if g[2] < g[1])
    seed = min(gains, key=lambda g: abs(g[3] - mean_gain))[0]
    print(f"{RUNS} runs: smart light {100 * mean_gain:.0f}% less waiting on average, "
          f"better in {wins}/{RUNS}; showing seed {seed}")

    fixed = run_simulation(tl, adaptive=False, scenario=SCENARIO, seed=seed, record=True)
    smart = run_simulation(tl, adaptive=True, scenario=SCENARIO, seed=seed, record=True)
    ff, sf = fixed["frames"], smart["frames"]
    fm, sm = movers_from(ff), movers_from(sf)

    out = PROJECT_ROOT / "results" / "traffic_light_demo.mp4"
    out.parent.mkdir(exist_ok=True)
    ffmpeg = subprocess.Popen(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo",
         "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart", str(out)],
        stdin=subprocess.PIPE)

    def write(img, seconds=None):
        for _ in range(int((seconds or 1 / FPS) * FPS)):
            ffmpeg.stdin.write(img.tobytes())

    write(card([("Smart traffic light", 1.3, TEXT),
                ("The busier direction gets the longer green", 0.9, (120, 220, 120))],
               "Left: fixed timer (today).  Right: our smart light.  Same cars arrive on both sides."), 4)

    left, right = np.zeros((H, 640, 3), np.uint8), np.zeros((H, 640, 3), np.uint8)
    for i in range(len(ff)):
        for k in range(FRAMES_PER_SECOND_SIM):
            t_sim = ff[i]["t"] + k / FRAMES_PER_SECOND_SIM
            draw_panel(left, "FIXED TIMER (today)", (150, 150, 150), ff[i],
                       [m for m in fm if 0 <= t_sim - m["start"] < 6], t_sim)
            draw_panel(right, "SMART LIGHT (our system)", (90, 220, 90), sf[i],
                       [m for m in sm if 0 <= t_sim - m["start"] < 6], t_sim)
            frame = np.hstack([left, right])
            cv2.line(frame, (640, 0), (640, H), (20, 20, 20), 4)
            minute = ff[i]["t"] / 60
            busy = "NORTH-SOUTH is busier" if minute < SWITCH_MIN else "EAST-WEST is busier"
            r = ff[i]["rates"]
            cv2.rectangle(frame, (0, H - 46), (W, H), (20, 20, 20), -1)
            text(frame, f"Time {int(minute):d}:{int(ff[i]['t'] % 60):02d}  -  {busy}  "
                        f"(N-S {r['NS'] * 3600:.0f} cars/h, E-W {r['EW'] * 3600:.0f} cars/h)   [10x speed]",
                 W // 2, H - 16, 0.6, (255, 230, 150), 1, center=True)
            write(frame)

    f_avg, s_avg = fixed["avg_delay_s"], smart["avg_delay_s"]
    write(card([("Result for these 10 minutes", 1.0, TEXT),
                (f"Fixed timer: average wait {f_avg:.0f} s per car, longest queue "
                 f"{max(fixed['max_queue'].values())} cars", 0.75, (200, 200, 200)),
                (f"Smart light: average wait {s_avg:.0f} s per car, longest queue "
                 f"{max(smart['max_queue'].values())} cars", 0.75, (120, 220, 120)),
                (f"{100 * (f_avg - s_avg) / f_avg:.0f}% less waiting", 1.2, (120, 220, 120)),
                (f"Over {RUNS} random days: {100 * mean_gain:.0f}% less on average, "
                 f"smart light better in {wins} of {RUNS}", 0.65, MUTED)],
               "Simulation. With balanced traffic there is no gain (see docs/02_impact_estimate.md)."), 7)

    ffmpeg.stdin.close()
    ffmpeg.wait()
    print(f"Fixed: {f_avg:.1f} s average wait | Smart: {s_avg:.1f} s")
    print(f"Video saved: {out}")


if __name__ == "__main__":
    main()
