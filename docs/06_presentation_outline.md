# 10-Slide Presentation Outline

Target: 7–10 minutes, about 1 minute per slide. Use few words on each slide and show a picture on every one.

| # | Title | What to show | What to say (key points) |
|---|---|---|---|
| 1 | **Smart Traffic Monitor** — AI that tells officers *where* and *why* the road is blocked | project name, your name/school, one strong photo of an Amman traffic jam | the one-sentence idea: cameras + AI → green/yellow/red → officer alerted automatically |
| 2 | **The problem** | 2–3 big numbers about congestion in Amman (cite them); a photo of an ambulance stuck in traffic | officers learn about jams late; lights ignore real traffic; time, fuel and lives are lost |
| 3 | **Our solution** | the architecture diagram (camera → edge AI → Telegram + dashboard) | runs next to existing cameras; video never leaves the device; only numbers are sent |
| 4 | **How the AI sees the road** | a blurred screenshot with boxes, IDs, speeds, the road polygon and the status banner | YOLO detects, ByteTrack follows, the homography gives km/h; occupancy + speed → color |
| 5 | **Smart alerts + cause** | phone screenshot of a real Telegram alert (snapshot, location, duration, cause) | alert only if it **lasts** (no spam from normal red lights); 4 cause rules: accident, broken light, stopped car, volume |
| 6 | **Live demo** | `python tools/demo.py`: the officer dashboard map turning red → alert pop-up → press **📹 View camera** to watch the (blurred) live video → resolved. Keep a 30–45 s recording as backup | point at the duration counter, the cause, the live view, the alert history; then the public page's alternative route |
| 7 | **Smart extras** | play `results/traffic_light_demo.mp4` (fixed vs smart light, side by side), then small panels: ambulance priority, tomorrow's forecast, statistics heat-map | the busier direction gets the longer green: −10% to −54% waiting when traffic is uneven, 0% when balanced; ambulance wait 17 s → 4 s; forecast lets officers be placed in advance |
| 8 | **Results** | your results table (count accuracy, false alarms, alert delay, FPS) and a day/night/rain bar chart | real field numbers; say where it's weaker (night/fog) and why |
| 9 | **Privacy, reliability, cost** | three icons: 🔒 blur + no video, 🛡 fallback to fixed timing, 💰 ≈185 JOD per location | never worse than today; roughly 30–200 times cheaper than commercial systems ($8,000–$60,000 per intersection) |
| 10 | **Impact & next steps** | impact numbers (hours, liters, CO2 per year for 10 intersections, realistic range) + a "pilot" roadmap | community benefit; next: pilot with the traffic police / municipality, night-trained model; thank you + QR code to the demo video |

## Delivery tips
- **Rehearse the demo offline.** Run `python tools/download_web_libs.py` beforehand. Have the
  simulator ready (`simulate_cameras.py --live`) and a **recorded video** of the demo in case something fails.
- Expect these judge questions, and have answers ready:
  * *"What if the camera breaks?"* → fixed-timing fallback after 15 s; the camera turns grey on the map.
  * *"Isn't this a privacy risk?"* → on-device processing, no video stored, blurring, 24 h snapshot deletion.
  * *"How do you know it's accurate?"* → hand-counted ground truth by two people; the results table.
  * *"Why not just use Google Maps?"* → Maps shows slow traffic, but it doesn't alert police, find the cause, or control lights. Our data stays local.
  * *"Does the adaptive light always help?"* → No. It barely helps with balanced traffic; it helps a lot with uneven or shifting traffic (show the table).
- Bring one printed page: the architecture diagram + results table.
