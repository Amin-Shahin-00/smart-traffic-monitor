# Pilot run on public videos (real YOLOv8n, October 2026)

This checks that the full system works on **real** video before field recording.
These are **not** the paper's final results: there is no hand-counted ground truth for these clips yet,
so accuracy can't be calculated. Clip sources and licenses: `clips/ATTRIBUTION.md`.

## Commands
```powershell
python run_camera.py --video clips/poland_morning.ogv --camera CAM01 --site sites/poland_morning.yaml `
    --log-csv results/poland_morning.csv --preview-dir results/previews/poland
python run_camera.py --video clips/nairobi_rush.webm --camera CAM02 --site sites/nairobi_rush.yaml `
    --log-csv results/nairobi_rush.csv --preview-dir results/previews/nairobi --fast-alerts
```

## Results

| | Poland junction (fog, dawn) | Nairobi jam (in-car view) |
|---|---|---|
| Length | 92 s, 1280×720 | 25 s, 3840×2160 (4K) |
| Weather detected | fog in 93 of 93 s ✅ | day (clear) in 26 of 26 s ✅ |
| Vehicles counted crossing the line | 29 (28 cars, 1 bus) | 6 (traffic barely moving) |
| Status (seconds) | GREEN 1 · YELLOW 56 · RED 36 | RED 26 ✅ |
| Alerts | none (no false alarm) ✅ | 1 RED alert at 20 s (demo timer) ✅ |
| Cause | heavy volume | heavy volume ✅ |
| False emergency alerts | 0 ✅ (after fix 2 below) | 0 ✅ |
| Snapshot privacy | blurred | blurred + 640 px, no readable plate ✅ |
| Processing speed (laptop CPU) | ≈ 15 FPS | ≈ 12 FPS (4K decoding) |

**Note on Poland RED/YELLOW:** the camera is at car height, so a single nearby car fills much of the picture and
occupancy reads high. This is a camera-placement problem, not a traffic one. See "Camera placement" in the
testing plan.

## Problems found on real video, and how they were fixed

| # | Problem seen | Cause | Fix |
|---|---|---|---|
| 1 | Fog not recognised (labelled "day") | dark cars and tree trunks kept the overall contrast high | new haze measure using the "dark channel prior" (He et al., 2009): fog 90–98 vs clear 44–48, threshold 75 |
| 2 | False "emergency vehicle" alert | a tail light slowly appearing out of the fog wobbled around the on/off level | on/off hysteresis, and red **and** blue must both be seen (brake lights and turn signals are one color) |
| 3 | A far car measured at 113 km/h | low camera: points near the horizon are badly stretched by the calibration | speeds above 150 km/h are ignored as glitches; mount cameras high |
| 4 | "Possible accident" in a normal jam | queued cars' boxes overlap in perspective, and a hanging ornament was detected as a person | an accident now **requires** a sudden stop (−25 km/h within 3 s) |
| 5 | A license plate readable in a preview | the plate sat higher in the box than the blur zone covered; a half-visible car wasn't detected | wider plate zone, and snapshots shrunk to 640 px so plates can't be read even on missed vehicles |

These are good material for the paper's **Discussion** section: they show the system was tested on real conditions and improved.

## Dangerous-driving rules on the same clips (November 2026)

The per-vehicle rules (crash, near miss, weaving, wrong way, speeding, harsh braking; `traffic/behavior.py`) were run
on both clips to look for **false alarms**. Neither clip contains real dangerous driving, so every event is a false alarm.

| | Poland junction (fog) | Nairobi jam |
|---|---|---|
| First version | 21 events: 18 harsh braking, 2 near misses, 1 weaving (1 near miss + 1 weaving = police alerts) | 0 |
| After the fixes below | **0 police alerts**, 2 minor harsh-braking notes (dashboard only) | **0** |
| Vehicles counted / status per second | unchanged (29; GREEN 1 · YELLOW 56 · RED 36) | 4 (the old and new detector code both give 4 today; the 6 above was measured in October) |

| # | Problem seen | Cause | Fix |
|---|---|---|---|
| 6 | "Near miss" with a car at 122 km/h | the car was near the horizon, where 1 pixel ≈ 0.5 m, so a few pixels of box jitter look like a huge speed | only vehicles where 1 pixel ≤ 0.15 m are judged (`max_meters_per_pixel`) |
| 7 | "Weaving" with a 19.8 m swing | the tracker moved ID #185 from a far car onto a near one, so the path jumped | a path with an impossible jump (> 150 km/h between frames, or a speed change > 2 g) is not judged for a few seconds; a swing wider than 4.5 m is never weaving |
| 8 | Harsh braking of 34 m/s² | measurement jumps (cars partly hidden or cut off at the picture border) | braking above 10 m/s² (~1 g) is physically impossible → ignored; boxes touching the border are not judged |

Of the 2 remaining notes, one is a car really slowing down hard for the crosswalk, and the other is a car still
entering the picture. **These clips can't tell us how many REAL dangerous events are caught.** That needs field video
with real events, or public CCTV accident clips, plus a hand-made list of what really happened.

## Preview images (already blurred, for slides)
`results/previews/poland/` and `results/previews/nairobi/`: one frame every 10 s with boxes, speeds, the road area and the status.
