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

## Preview images (already blurred, for slides)
`results/previews/poland/` and `results/previews/nairobi/`: one frame every 10 s with boxes, speeds, the road area and the status.
