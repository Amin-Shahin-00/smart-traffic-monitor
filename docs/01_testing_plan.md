# Testing Plan

**Goal:** prove with real measurements how well the system works, and where it doesn't.
Every number in the paper's results section should come from this plan.

---

## 1. What we measure (metrics)

| Metric | Simple definition | How it is calculated | Target |
|---|---|---|---|
| **Counting accuracy** | Did the system count the same number of vehicles as a human? | `100 × (1 − |system − human| / human)` | ≥ 90% day, ≥ 80% night |
| Counting error per minute (MAE) | Average miscount per minute | mean of `|system − human|` per minute | ≤ 2 vehicles |
| **Speed error** | How far the measured speed is from the true speed | `|system − GPS speed|` for a test car | ≤ 15% |
| **Status accuracy** | Did the system pick the same color as a human? | % of minutes where colors match | ≥ 85% |
| **False alarm rate** | Alerts when there was no real problem | `false alerts / all alerts × 100` | ≤ 10% |
| Missed jams | Real jams with no alert | count | 0–1 |
| **Alert delay** | Time from a jam starting to the officer's phone buzzing | `alert time − jam start` | ≤ timer + 60 s |
| Cause accuracy | Was the stated cause right? | % of alerts with the correct cause | report it, no target |
| **Processing speed** | Frames analysed per second | from the log (`processing_fps`) | ≥ 5 FPS on the edge device |
| Privacy check | Readable faces / plates in snapshots | look at every snapshot | 0 readable |
| Failure response | Time to fall back to fixed timing | stopwatch / log | ≤ 15 s |
| **Dangerous-driving false alarms** | Police alerts (crash, weaving, wrong way, dangerous speed, close near miss) with nothing dangerous in the picture | look at every incident snapshot; `false / all × 100` | ≤ 10% |
| Dangerous-driving detection | Real events found (e.g. a **team member's car** doing a slow, safe, pre-planned weave or a speed run on an **empty closed road** with permission; public CCTV accident clips) | `found / real events × 100` | report it |
| Speeding accuracy | Flagged speeds vs a test car driven at a known speed (GPS) | same as speed error | ≤ 15% |

The per-second log (`--log-csv`) lists each incident in the `event` column (`SPEEDING`, `NEAR_MISS`, `WEAVING`, `CRASH`,
`WRONG_WAY`, `HARSH_BRAKE`), so they can be compared with a hand-made list of what really happened. **Safety: never
create real dangerous situations on public roads to test the system.**

---

## 2. Camera placement (lessons from our pilot on public clips)

We ran the real YOLO system on two public videos (see `results/pilot_results.md`). Results:

| Clip | What worked | What went wrong, and why |
|---|---|---|
| Poland junction, fog at dawn, camera at **car height** | vehicles detected in fog, fog recognised (93 of 93 s), plates blurred, no false alerts in 92 s | **occupancy and speed were unreliable**: one car near a low camera covers half the picture, and far points near the horizon give impossible speeds |
| Nairobi jam, filmed from inside a car | RED for all 26 s, alert on time, cause "heavy volume", snapshot with no readable plates | a moving camera can't measure speed well; the result was only usable because the car was almost stopped |

**So, when you record:**
* Film from **high up**: a pedestrian bridge, a 2nd–3rd floor window, or a rooftop, looking **along** the road.
  Higher is better (real traffic cameras are 5–10 m up).
* Keep the camera **still**: a tripod, or the phone fixed to a railing.
* The whole calibration rectangle must be on **flat road** and in the area where you measure speed.
* Avoid shooting into the sun, and wipe the lens before rain clips.

## 3. Test videos to record

Record **at least 10 minutes** per clip, from a safe and legal place (see the privacy doc).
Hold the phone still: use a small tripod, or rest it on a railing.

| Clip | Time of day | Weather | Why |
|---|---|---|---|
| morning1, morning2 | 7:30–9:00 | clear | morning rush (jams expected) |
| noon1 | 11:00–13:00 | clear | normal traffic (few alerts → false alarm test) |
| evening1, evening2 | 14:30–17:00 | clear | afternoon rush |
| night1 | after 19:00 | clear | low light |
| night-IR1 | night | clear | infrared camera if you can borrow one |
| rain1 | any | rain | wet road, reflections, drops on the lens |
| fog/dust1 | any | fog / dust | low contrast (Amman winter fog, dusty days) |
| incident1 | any | any | a real stopped car or breakdown, if you're lucky (or a staged one, safely) |

Also record **2 clips at a traffic light**: these test that normal red-light queues do **not** trigger alerts.

---

## 3. Making the ground truth (what really happened)

For each clip, fill in `docs/templates/ground_truth_template.csv`, one row per minute:

* `true_vehicles_crossed`: watch the clip and press a tally counter app every time a vehicle crosses
  the count line. **Two people count separately.** If their counts differ by more than 5%, count again.
  (In the paper, report how much the two counters agreed. This is called *inter-rater agreement*.)
* `true_status`: your human judgment of GREEN/YELLOW/RED for that minute. Write down your rule first,
  e.g. "RED = cars mostly stopped or crawling".
* `true_jam`: 1 if an officer would really be needed in that minute.

**Speed ground truth:** ask a family member to drive through the camera view at a steady 20, 40 and
60 km/h (3 passes each) with a GPS speed app open. Compare with the speed shown next to the car
in the `--show` window.

---

## 4. Running the tests

```powershell
# 1) run the system on the clip and save its per-second log
python run_camera.py --video clips/morning1.mp4 --camera CAM01 --log-csv results/morning1.csv

# 2) compare with the ground truth -> adds one row to results/results_table.csv
python tools/evaluate.py --log results/morning1.csv --truth clips/morning1_truth.csv `
    --clip morning1 --time-of-day morning --weather clear
```

`evaluate.py` prints the counting accuracy, status accuracy, a confusion matrix, false alarms,
missed jams, alert delay and FPS.

**Speed on the edge device:** run the same clip on the laptop **and** on the Raspberry Pi/Jetson, and compare `avg_processing_fps`.

**Failure tests (do them live and film them for the presentation):**

| Test | How | Expected result | Measured |
|---|---|---|---|
| Camera unplugged | pull the USB/network cable | log shows `FIXED` timing within 15 s; map shows the camera grey | |
| Internet cut | turn off Wi-Fi on the edge device | readings buffered; sent when Wi-Fi returns; alerts are not lost | |
| Device restart | unplug power | program restarts on boot (systemd service); light keeps the fixed plan | |
| Ambulance | play a video with flashing lights | EMERGENCY mode + Telegram message | |

---

## 5. Results table (copy into the paper)

The file `results/results_table.csv` is filled automatically. Its structure:

| Clip | Time | Weather | Minutes | Human count | System count | Count acc. % | Status acc. % | Alerts | False alarms | Missed jams | Alert delay (s) | FPS | Device |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| morning1 | morning | clear | | | | | | | | | | | laptop |
| noon1 | noon | clear | | | | | | | | | | | laptop |
| evening1 | evening | clear | | | | | | | | | | | laptop |
| night1 | night | clear | | | | | | | | | | | laptop |
| rain1 | noon | rain | | | | | | | | | | | laptop |
| fog1 | morning | fog | | | | | | | | | | | laptop |
| morning1 | morning | clear | | | | | | | | | | | Raspberry Pi 5 |
| **Average** | | | | | | | | | | | | | |

**Speed test**

| Pass | True speed (GPS) | System speed | Error % |
|---|---|---|---|
| 1 | 20 | | |
| 2 | 40 | | |
| 3 | 60 | | |

**Cause test** (one row per alert)

| Alert time | Real cause (what you saw) | System cause | Correct? |
|---|---|---|---|
| | | | |

---

## 6. Tips for good research

* **Don't tune on your test clips.** Use 2–3 clips to tune the thresholds in `config.yaml`, then freeze them
  and test on the *other* clips. Otherwise the results look better than they really are.
* Report the **bad** results too (night, fog). Explaining *why* they're worse shows understanding.
* Keep a lab notebook: date, place, weather, camera height, settings used.
* Software self-check: `python -m pytest -q` runs 24 automatic tests of the rules (current result: all pass).
