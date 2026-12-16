# Smart Traffic Monitor — AI traffic monitoring for officers and drivers

Cameras at traffic lights or along a street watch the road. An AI model counts the
vehicles and measures their speed, and each road gets a color:

| Color | Meaning | Default rule (change it in `config.yaml`) |
|---|---|---|
| 🟢 GREEN | free flow | road less than 30% covered |
| 🟡 YELLOW | traffic building | 30–60% covered, or average speed under 25 km/h |
| 🔴 RED | congested | more than 60% covered, or average speed under 10 km/h |

If a road **stays** red (or yellow and getting worse) for longer than a set time, a traffic
officer gets a **Telegram message** with the location, a blurred snapshot, the duration
and the **likely cause**: a stopped vehicle, a possible accident, a broken traffic light, or heavy volume.

---

## 1. How it works (the big picture)

```
 ┌─────────── EDGE DEVICE at the street (Raspberry Pi / Jetson) ─────────────┐
 │                                                                           │
 │  camera ─► night/fog check ─► YOLO detects ─► tracker follows ─► speed    │
 │                               vehicles        each vehicle       (km/h)   │
 │                                                    │                      │
 │                       occupancy + speed ─► GREEN / YELLOW / RED           │
 │                                                    │                      │
 │        cause detector ◄────────────────────────────┤                      │
 │        emergency detector ─► traffic light: priority green                │
 │        smart alert timer ─► Telegram (blurred snapshot) ─► 👮 officer      │
 │                                                    │                      │
 │        the video is NEVER saved — only numbers leave the device           │
 └────────────────────────────────────────────────────┼──────────────────────┘
                                                      ▼  (numbers only, every 5 s)
                       ┌──────────── SERVER (dashboard) ────────────┐
                       │  /officer  live map, problems, alerts       │
                       │  /public   road colors + alternative routes │
                       │  /stats    daily/weekly reports, peak times │
                       │  prediction model: tomorrow's jams          │
                       └─────────────────────────────────────────────┘
```

### Step by step, for every video frame

1. **Check the light and the weather** (`traffic/conditions.py`). Dark = night, low contrast = fog or rain.
   Bad frames are brightened (CLAHE + gamma) and YOLO is allowed to be a little less strict.
2. **Detect** (`traffic/detector.py`). YOLO draws a box around every car, bus, motorcycle and truck.
   *Then every vehicle is checked on its own for a crash, near miss, weaving, wrong way, speeding or harsh braking
   (`traffic/behavior.py`). Those alerts go out at once, with no timer (section 10).*
3. **Track.** ByteTrack gives each vehicle an ID number that stays the same in every frame,
   so we know that "car #14" now is the same car as "car #14" a second ago.
4. **Measure speed** (`traffic/speed.py`). We tell the program where 4 points on the road are in real
   meters. It can then convert any pixel to meters (a "homography"). Speed = meters moved ÷ seconds.
5. **Count.** A vehicle is counted once when it crosses a virtual line across the road.
6. **Classify the road** (`traffic/congestion.py`). Occupancy (% of road covered) + average speed →
   GREEN / YELLOW / RED. It is averaged over 20 s so the color doesn't flicker.
7. **Find the cause** (`traffic/causes.py`). These are simple rules you can explain:
   * two stopped vehicles touching after a sudden stop → *possible accident*
   * a queue, but nobody crossed the stop line for 2 light cycles → *traffic light broken/stuck*
   * one vehicle not moving for 60 s while others drive past → *stopped/broken-down vehicle*
   * otherwise → *heavy volume*
8. **Smart alert timer** (`traffic/alerts.py`). An alert is sent only if the problem **lasts**
   (3 minutes of RED by default). A short green moment doesn't reset the clock. Reminders come every
   10 minutes, and a "road clear ✅" message is sent when it's over.
   *Why wait?* At a traffic light, cars stop on every red phase, which is normal. The timer must be longer
   than about 2 light cycles, or the officer would get useless alerts.
9. **Emergency vehicles** (`traffic/emergency.py`). Flashing red/blue roof lights (the brightness jumps up
   and down several times in 2 s) → the traffic light gives green to that direction.
10. **Privacy** (`traffic/privacy.py`). Faces and license plates are blurred before any snapshot is made.
    Video is never stored. Snapshots are deleted after 24 h.
11. **Report** (`traffic/reporter.py`). Every 5 s the numbers go to the server. If the internet is down,
    they wait in a buffer and are sent later.

---

## 2. Folder map

```
smart-traffic-monitor/
├── config.yaml            ← ALL settings and thresholds (start here)
├── run_camera.py          ← run the AI on one camera / video
├── traffic/               ← the system's logic (one file per idea, see list above)
├── dashboard/             ← Flask web app: officer, public and statistics pages
├── tools/
│   ├── simulate_cameras.py       demo data for the dashboard (no video needed)
│   ├── simulate_driving.py       simulated camera with speeding, weaving, near miss, crash, wrong way
│   ├── simulate_intersection.py  fixed vs adaptive traffic light + failure + ambulance tests
│   ├── train_predictor.py        trains the "tomorrow's jams" model
│   ├── evaluate.py               compares the system with your hand-counted ground truth
│   ├── impact.py                 time / fuel / CO2 saved
│   ├── pick_points.py            click on a frame to get pixel coordinates for config.yaml
│   ├── telegram_check.py         sends one test alert to your phone
│   └── download_web_libs.py      saves map/chart libraries so the dashboard works offline
├── sites/                 ← per-camera settings (road area, count line, calibration)
├── clips/                 ← test videos (public clips + ATTRIBUTION.md; add your own here)
├── tests/                 ← 45 automatic tests of every rule (test_logic.py + test_behavior.py)
├── docs/                  ← testing plan, impact, cost, privacy & reliability, paper + slides outline
└── results/               ← simulation results, impact report, your results table
```

---

## 3. Setup (once)

You need Python 3.10 or newer.

```powershell
cd smart-traffic-monitor
python -m venv .venv
.venv\Scripts\activate            # on Linux / Raspberry Pi:  source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # then open .env and fill in the Telegram values (section 6)
python tools/download_web_libs.py # so the dashboard works without internet at the competition
python -m pytest -q               # should print: 45 passed
```

The first time you run the camera program, YOLO downloads `yolov8n.pt` (about 6 MB) automatically.

---

## 4. Demo in 3 commands (no camera needed)

```powershell
python tools/simulate_cameras.py --history-days 28   # 4 weeks of practice data (stats + prediction)
python tools/train_predictor.py                      # trains the jam-forecast model
python dashboard/app.py                              # start the website → http://127.0.0.1:5000
```

In a **second** terminal:

```powershell
python tools/simulate_cameras.py --live              # 6 fake cameras; one gets an "incident"
```

Open `http://127.0.0.1:5000/officer`. After about 20 s "University St - South" turns red. About 20 s later an alert
appears with its cause and snapshot, and after the incident clears you'll see "resolved". Then look at `/public`
(try the route from *University Gate* to *Sports City*: it avoids the red road) and `/stats`.

> ⚠️ Simulated data is only for demonstrating the software. Before collecting real data, delete
> `data/traffic.db` and `models/`, so your statistics and prediction use **only real measurements**.

---

## 5. Run on a real video or camera

1. Record a video of a road from a safe, high spot, such as a pedestrian bridge or a building window.
   Ask permission first, and see `docs/04_privacy_reliability.md`.
2. **Calibrate** (10 minutes, and it's what makes the speed numbers correct):
   ```powershell
   python tools/pick_points.py --video clips/my_road.mp4
   ```
   * Click the 4 corners of a rectangle on the road whose real size you know. Lane markings are great:
     in Jordan, lanes are usually about 3–3.65 m wide, and dashed lines have a fixed length you can measure
     with a tape or in Google Maps. Put the points in `calibration.image_points` and the real sizes in
     meters in `calibration.world_points`.
   * Click around the road surface → `congestion.road_polygon`.
   * Click 2 points across the road (e.g. the stop line) → `congestion.count_line`.
3. Run:
   ```powershell
   python run_camera.py --video clips/my_road.mp4 --camera CAM01 --show
   python run_camera.py --video clips/my_road.mp4 --camera CAM01 --log-csv results/my_road.csv
   python run_camera.py --video 0 --camera CAM01 --show                       # webcam
   python run_camera.py --video rtsp://user:pass@IP/stream --camera CAM01      # IP camera
   python run_camera.py --video clips/jam.mp4 --camera CAM01 --show --fast-alerts   # alert after 20 s (demo)
   ```
   `--show` opens a window (already blurred) with boxes, IDs, speeds and the status. Press `q` to quit.

   **Several cameras:** keep `config.yaml` for the shared settings, and put each camera's road area, count line
   and calibration in a small file in `sites/`, then add `--site sites/my_road.yaml`.
   `--preview-dir results/previews/my_road` saves a blurred, annotated picture every 10 s (great for slides).

   **Already tried on real video:** two public clips (a foggy junction and a real jam). See
   `results/pilot_results.md` for what worked, the 5 problems found and how they were fixed.
   ```powershell
   python run_camera.py --video clips/poland_morning.ogv --camera CAM01 --site sites/poland_morning.yaml --show
   python run_camera.py --video clips/nairobi_rush.webm --camera CAM02 --site sites/nairobi_rush.yaml --show --fast-alerts
   ```

**Raspberry Pi tip:** convert the model once for a big speed-up, then set `detection.model` to the folder it creates:
```bash
yolo export model=yolov8n.pt format=ncnn      # creates yolov8n_ncnn_model/
```

---

## 6. Telegram alerts (5 minutes)

1. In Telegram, open **@BotFather**, send `/newbot`, choose a name, and copy the **token**.
2. Send any message to your new bot. Then open
   `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and find `"chat":{"id": ...}`.
3. Put both in `.env`:
   ```
   TELEGRAM_BOT_TOKEN=123456:ABC...
   TELEGRAM_CHAT_ID=987654321
   ```
   For a group of officers, add the bot to the group and use the group's chat id (it starts with `-`).
4. Test it: `python tools/telegram_check.py`. Your phone should get a test alert with a picture and a map pin.

Without these values the alerts are printed in the terminal instead, so the demo still works.

---

## 7. All the extra features: where they are

| # | Feature | Where | How to try it |
|---|---|---|---|
| 5 | Officer dashboard | `dashboard/` | `/officer` |
| 6 | Adaptive traffic light | `traffic/traffic_light.py`, `traffic/simulation.py` | `python tools/simulate_intersection.py` |
| 7 | Emergency vehicles | `traffic/emergency.py` | flashing lights → priority; ambulance test in the simulation |
| 8 | Jam prediction | `traffic/predictor.py` | `python tools/train_predictor.py`, shown on `/officer` |
| 9 | Public page + routes | `traffic/routing.py`, `/public` | pick From/To |
| 10 | Statistics | `/stats` | daily/weekly buttons |
| 11 | Privacy | `traffic/privacy.py`, `config.yaml → privacy` | snapshots are blurred |
| 12 | Night / weather | `traffic/conditions.py` | condition is logged with every reading |
| 13 | Failure plan | `traffic_light.py` (FIXED fallback), `reporter.py` (buffer) | failure test in the simulation |
| 14 | Cost | `docs/03_cost_estimate.md` | |
| 15 | Testing | `docs/01_testing_plan.md`, `tools/evaluate.py` | |
| 16 | Impact | `docs/02_impact_estimate.md`, `tools/impact.py` | |
| 17 | Paper + slides | `docs/05_…`, `docs/06_…` | |
| 18 | Dangerous driving + crash risk + every car's speed | `traffic/behavior.py`, `traffic/incidents.py` | section 10, `python tools/simulate_driving.py --check` |

### Training an emergency-vehicle model (optional, more accurate)
The standard YOLO model doesn't know the word "ambulance". To teach it:
1. Collect photos of **Jordanian** ambulances and Civil Defense fire trucks (they look different from
   foreign ones). Public datasets also exist: search *"ambulance"* on Roboflow Universe.
2. Label them (Roboflow or CVAT) with the classes `ambulance` and `fire_truck`, and export in YOLO format.
3. Train: `yolo train model=yolov8n.pt data=emergency/data.yaml epochs=50 imgsz=640`
4. Set `emergency.custom_model: runs/detect/train/weights/best.pt` in `config.yaml`.

---

## 8. Honest limitations (say these yourself, judges respect it)

* Speed is accurate only within the calibrated road area. Errors of ±10–15% are normal for one camera.
* Plate blurring uses the "lower middle of the vehicle" rule, not a plate detector.
* Cause detection uses rules, so it can be wrong. The testing plan measures how often it's right.
* The traffic-light part is a **simulation**. A real system would only *suggest* timings to the city's
  certified signal controller, which keeps its own safety checks.
* The adaptive light helps a lot when traffic is uneven or changing (−10% to −54% waiting), gives nothing when traffic
  is balanced, and needs about one 90-second cycle to adapt (see `docs/02_impact_estimate.md`).

---

## 9. New: live camera view + traffic-light video

**Whole demo in one command** (dashboard + 2 real videos analysed live + 4 simulated cameras):
```powershell
python tools/demo.py
```

**All six cameras show real or 3D video.** CAM01-02 run YOLO live. CAM04-06 are three more real street videos
(Cuttack junction, North Beach roadworks, Adare roundabout; credits in `clips/ATTRIBUTION.md`) that were analysed
once by the same pipeline with `run_camera.py --record` and are replayed by `tools/replay_camera.py`, because this
laptop's CPU can't run five YOLO cameras at once. Make the recordings once (a few minutes each):
`powershell -ExecutionPolicy Bypass -File tools\record_cameras.ps1`. Their live view says where the footage is
really from. The two low, side-on cameras (North Beach, Adare) have the near-miss/crash rules switched off in
their `sites/*.yaml`: overlapping cars in a sideways view gave false near misses.

**Presenting to judges: guided demo tour.** `python tools/demo.py --tour` opens the dashboard with a 14-step tour
(or press **Demo tour** in the header). It walks through the overview, the map, real AI video, the live camera view,
alerts, the officers on duty and assigning the nearest one, dangerous driving, the forecast, the smart traffic light video, the drivers' fastest route, the reports and
the cost. Next/Back buttons, or Right/Left arrow keys and a presentation clicker; Esc ends it. `?tour=5` in the address
jumps to step 5. Start the demo about 3 minutes early: the two real-video cameras take a while to load.
* When a road turns **yellow or red**, or an alert arrives, press **📹 View camera** to watch that camera live. The button is
  in *Active problems*, *All cameras*, the map pins, the alert history and the pop-up notice. The live view is blurred
  (faces and plates), never recorded, and the camera only streams while the window is open.
* The **Telegram alert** contains a "📹 Live view" link that opens the same window.
  For phones, set `server.public_url` in `config.yaml` to this computer's Wi-Fi address.
* A real camera gets a live view with `--stream-port 8081` (on an edge device add `--stream-host 0.0.0.0` and
  `--stream-url http://<device-ip>:8081/stream.mjpg`). Put `STREAM_KEY=<secret>` in `.env` on both machines.

**Smart traffic light example video:**
```powershell
python tools/make_traffic_light_video.py      # -> results/traffic_light_demo.mp4 (71 s)
```
It shows the fixed timer and the smart light side by side on the same cars. The busier direction gets the longer green,
and the long green moves over when the other direction becomes busy.

---

## 10. New: dangerous driving, crash risk and every car's speed

The rest of the system looks at the **road** as a whole and waits minutes before alerting. This part watches
**every single vehicle** and tells the police **straight away** (`traffic/behavior.py`, settings in
`config.yaml → behavior`):

| What | How it is recognised (simple rules, all in meters on the road) | Who is told |
|---|---|---|
| 💥 **Possible crash** | two vehicles stop **suddenly** (speed fell 30+ km/h within 2 s), their boxes touch, and they stay stopped 5 s | Telegram, URGENT |
| ⛔ **Wrong-way driver** | moving against the legal direction for 2 s (one-way roads only: set `wrong_way_direction`) | Telegram, URGENT |
| 〰️ **Weaving** | the car swings left-right-left across its lane 3+ times within 8 s (a lane change is 1 swing, an overtake 2) → drunk/sleepy driver or a broken car | Telegram |
| ⚠️ **Near miss** | **time to collision** below 1.5 s: if nobody changed speed or direction, they would crash within 1.5 s | Telegram if below 0.75 s, else dashboard |
| 🏎 **Speeding** | faster than limit + 10 km/h for 1.5 s | Telegram if 30+ km/h over, else dashboard |
| 🛑 **Harsh braking** | slowing down faster than 4.5 m/s² | dashboard |

**How does it "predict" crashes?** Near misses happen much more often than crashes, in the same places. So a near miss
is marked on the live video the moment it happens (a crash that follows is confirmed with higher confidence), and the
**Statistics** page ranks the roads by near misses and risky driving. The roads at the top are where crashes are most
likely to happen *before* anybody gets hurt, which makes them good places for patrols or a better road design.

**What the officer sees:**
* **Telegram:** what happened, the vehicle ("white car #14, 72 km/h, toward the camera"), the reason, a map pin, the
  live-view link, and a picture with the car highlighted, the path it drove, and a **zoomed view** of it.
  Plates and faces stay blurred. At most 4 messages per minute per camera.
* **Dashboard `/officer`:** the *Dangerous driving & crash risk* list, plus a pop-up with sound for serious events.
  In the *All cameras* table: the fastest vehicle now and the number of risky events in the last hour.
* **"Live view":** every car has a box with its **speed**. A car with a warning gets an orange or red box, the
  warning word and its path. Under the video is a ***Vehicles in view*** table (color, type, speed, warnings).

**Try it without a real crash (simulated):**
```powershell
python tools/simulate_driving.py --check        # one 150 s script, fast: prints every incident found
python tools/demo.py                            # CAM03 "Queen Rania St" is now the simulated dangerous-driving camera
```
On CAM03, a car speeds every 150 s, a car weaves, a car brakes hard and is nearly hit, then a rear-end crash happens,
and then a wrong-way driver appears. The cars go through the same rules as real video (only YOLO is replaced), and
everything is marked SIMULATED.

**3D street video for CAM03 (optional, about 1 hour):** the live view can show a realistic 3D street (Amman-style
limestone buildings, sun and shadows, brake and hazard lights) instead of the flat bird's-eye drawing:
```powershell
winget install BlenderFoundation.Blender             # once; the signed installer works with Smart App Control
.venv\Scripts\python.exe tools\render_cam03.py --preview 1100   # one test picture -> clips\cam03_preview.jpg
.venv\Scripts\python.exe tools\render_cam03.py                  # all 1875 pictures -> clips\cam03_render.mp4
```
Blender renders the **same** script the simulator runs and writes each car's box per picture
(`clips/cam03_boxes.json`), so the boxes match the video exactly. A stopped render continues where it ended.
`simulate_driving.py` uses the video automatically when it exists (`--flat` = old drawing). It is a render of a
simulation: never use it as research data.

**Set it up for a real camera** (in its `sites/*.yaml`):
```yaml
behavior:
  speed_limit_kmh: 60
  wrong_way_direction: [0, 1]       # only for a one-way road, e.g. traffic drives toward the camera
  direction_names: {"+y": "southbound to Sports City", "-y": "northbound to University Gate"}
```
The speed calibration (section 5) must be good, because every rule uses meters and km/h.

**Tested on our real clips** (see `results/pilot_results.md`): on the foggy junction the first version raised 21 false
events. All of them came from bad **measurements**, not bad driving: cars far away (where 1 pixel ≈ 0.5 m), cars cut off
at the picture border, and the tracker swapping two IDs. Now only vehicles that can be measured well are judged,
and that left **0 police alerts and 2 minor harsh-braking notes**. The Nairobi jam gave 0 events.

**Honest limits:**
* No real crash, weaving or wrong-way driver is in our test clips yet. These rules are tested on simulated paths
  (`tests/test_behavior.py`, 18 tests) and checked for false alarms on real video. Record real examples, or use public
  CCTV accident clips, to measure how many real events they catch.
* A crash is only confirmed after the cars have stood still for 5 s. This avoids alarms for cars that brake hard and then
  drive on.
* A single-vehicle crash (a car hitting a wall) is not recognised as a crash. It shows up later as a "stopped vehicle".
* Only vehicles close enough to measure are judged (`max_meters_per_pixel: 0.15`). Far down the road nothing is flagged.
* Plates stay blurred, so the system describes the car (color, type, direction), not who owns it.
