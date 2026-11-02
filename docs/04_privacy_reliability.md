# Privacy, Ethics, Night & Weather, Failure Plan

## 1. Privacy by design

| Principle | How the system does it | Where in the code |
|---|---|---|
| **Process on the device** | Video is analysed on the Pi/Jetson next to the camera | `run_camera.py` |
| **Don't store footage** | No video is ever written to disk (`privacy.save_video: false`) | there is no video writer in `run_camera.py` |
| **Only numbers leave the device** | counts, speeds, occupancy, status, cause | `traffic/reporter.py` |
| **Blur faces** | top part of every detected person + OpenCV face detector (OpenCV 4.x) | `traffic/privacy.py` |
| **Blur plates** | lower-middle area of every vehicle box | `traffic/privacy.py` |
| **Minimal snapshots** | only when an alert is sent, blurred first, deleted after 24 h | `storage.purge_old_snapshots` |
| **No tracking of people** | vehicle IDs are temporary numbers, forgotten 2 s after leaving the view | `detector.py` |
| **Restricted officer page** | optional password (`OFFICER_PASSWORD`); the public page shows colors only | `dashboard/app.py` |

**Ethics checklist for the project:**
- [ ] Get written permission before filming (school supervisor; if filming near a signal or from
      private property, the owner and/or the traffic police). Film only public roads.
- [ ] Never film from the road itself. Stay on the sidewalk, a bridge, or a building.
- [ ] Mention Jordan's Personal Data Protection Law (Law No. 24 of 2023) in the paper and explain how
      the design minimises personal data. Check the details with your supervisor.
- [ ] Don't publish raw clips. Show only blurred frames in the presentation.
- [ ] Delete raw test clips after the project, or keep them encrypted.
- [ ] Be honest about limits: blurring is rule-based and can miss a plate. Report the result of the
      "privacy check" metric from the testing plan.

## 2. Night and bad weather

| Problem | What the system does | What you should test |
|---|---|---|
| Darkness | detects night (brightness < 60), applies CLAHE + gamma brightening, lowers YOLO's threshold 0.35 → 0.25 | night clip accuracy vs day |
| Headlight glare | CLAHE keeps bright areas readable; counting uses tracking over many frames | count accuracy at night |
| Infrared (IR) cameras | grey images are converted to 3 channels so YOLO accepts them | if possible, an IR clip |
| Fog / dust / heavy rain | detected by low contrast; same enhancement | fog/rain clips |
| Raindrops on the lens | not solved in software → use a camera hood; mention as a limitation | rain clip |
| Wet road reflections | may cause double detections → check counts in the rain clip | rain clip |

The **condition label** (`day / night / fog / night+fog`) is saved with every reading, so the statistics can show
accuracy per condition.

**Improvement for future work:** fine-tune YOLO on night/rain images from public driving datasets
(e.g. BDD100K, which has weather and time-of-day labels, or UA-DETRAC, a traffic-camera dataset) plus
your own labelled night frames.

## 3. Failure plan: "never worse than today"

| Failure | How it's detected | What happens | Code |
|---|---|---|---|
| Camera stops sending frames | no frame received | light controller switches to **FIXED** timing after 15 s; reconnect every 2 s; camera shown **grey/OFFLINE** on the map | `traffic_light.py → mode()`, `run_camera.py` |
| Wrong/noisy data | data missing for a direction | same FIXED fallback | `traffic_light.py` |
| Internet down | POST to server fails | readings and alerts wait in a buffer (up to 5000) and are sent when the connection is back; local light control continues | `reporter.py` |
| Telegram unreachable | request error | alert still saved and shown on the dashboard. *(Future: SMS via a GSM modem as a backup.)* | `alerts.py` |
| Edge device crashes / power cut | — | run the program as a **systemd service** with `Restart=always`, plus the Pi's hardware watchdog; a small UPS keeps it running for short power cuts | deployment |
| Server down | dashboard unreachable | edge devices keep working and buffering; alerts still go directly to Telegram | design |

**Most important safety rule:** in a real deployment our system would **never switch the lamps directly**.
It would only *suggest* green times to the city's certified traffic-signal controller. That controller always keeps:
* its own fixed-time plan (used automatically if our suggestions stop), and
* its **conflict monitor**, the hardware that makes two crossing directions green at the same time impossible.

The failure behaviour is tested in `tools/simulate_intersection.py` (camera cut from minute 45 to 50 → FIXED for
285 of the 300 s, i.e. after the 15 s timeout) and in `tests/test_logic.py::test_fallback_to_fixed_when_camera_data_stops`.

### Example systemd service (Raspberry Pi)
```ini
# /etc/systemd/system/traffic-cam.service
[Unit]
Description=Smart Traffic Monitor camera
After=network-online.target

[Service]
WorkingDirectory=/home/pi/smart-traffic-monitor
ExecStart=/home/pi/smart-traffic-monitor/.venv/bin/python run_camera.py --video rtsp://CAMERA_IP/stream --camera CAM01 --mode server
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```
Enable it with `sudo systemctl enable --now traffic-cam`.
