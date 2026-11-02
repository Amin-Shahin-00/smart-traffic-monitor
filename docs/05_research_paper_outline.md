# Research Paper Outline

**Working title:** *A Low-Cost, Privacy-Preserving AI System for Real-Time Traffic Congestion Detection
and Officer Alerting Using Existing Street Cameras*

Suggested length: 8–12 pages. Write the Method first (you know it best), then Results, then the Introduction last.

---

## Abstract (150–250 words, write it LAST)
One sentence each: the problem → what you built → how you tested it → the key numbers (count accuracy,
false alarm rate, alert delay, cost per location) → why it matters for the community.

## 1. Introduction — the problem
- Traffic congestion in Amman/Jordan: lost time, fuel, pollution, delayed ambulances.
  Find local statistics (Greater Amman Municipality, Department of Statistics, news reports).
- Today: officers learn about blocked roads late (patrols, phone calls). Fixed light timings ignore real demand.
- **Research question:** *Can a low-cost edge-AI system using existing cameras detect lasting congestion,
  identify its likely cause, and notify officers quickly, with few false alarms and without storing footage?*
- Objectives (bullet list matching your features) and contributions:
  1. combined occupancy + speed classification with a "smart" alert timer,
  2. explainable cause detection,
  3. privacy-by-design on a ≈185 JOD device,
  4. an honest evaluation, including where it fails.

## 2. Literature review (aim for 12–20 sources)
Group the sources by theme, and end each theme with "what is missing → what we add".
- **2.1 Vehicle detection:** classic methods (background subtraction) → deep learning (YOLO family, ByteTrack tracking).
- **2.2 Congestion measurement:** loop detectors, GPS/phone data (e.g. map apps), camera-based occupancy and speed.
- **2.3 Incident detection:** automatic incident detection (AID) algorithms, stopped-vehicle detection.
- **2.4 Adaptive traffic signals:** SCATS, SCOOT and similar systems, Webster's formula, reported delay reductions, costs.
- **2.5 Emergency vehicle preemption.**
- **2.6 Privacy in video analytics:** edge processing, anonymisation, data protection laws.
- **2.7 Gap:** most systems are expensive, cloud-based, or monitor without notifying officers, and few report false alarms.
- Find sources on Google Scholar, IEEE Xplore and MDPI *Sensors*. Keep a citation table: source, year, method, result, limitation.

## 3. Method
- **3.1 System architecture:** the diagram from README section 1 (edge device → server → officer/public).
- **3.2 Detection & tracking:** YOLOv8n (COCO classes car, bus, motorcycle, truck), ByteTrack, frame skipping.
- **3.3 Speed estimation:** homography from 4 measured road points; 1-second window; smoothing. Include the formula.
- **3.4 Occupancy:** road polygon mask; union of vehicle boxes (lower 60%); formula.
- **3.5 Congestion classification:** the threshold table; 20 s smoothing; why both occupancy and speed are used.
- **3.6 Smart alert timer:** state diagram (GREEN → problem → timer → ALERT → REMINDER → RESOLVED); grace period;
  why the timer must be longer than 2 signal cycles.
- **3.7 Cause detection:** the 4 rules in priority order, with their thresholds.
- **3.8 Emergency detection:** flashing-light rule (+ optional trained model); preemption logic.
- **3.9 Adaptive signal logic:** green split proportional to the peak queue per cycle; min/max green; fallback modes.
  Simulation model: Poisson arrivals, saturation flow.
- **3.10 Prediction:** hourly features, Random Forest vs a same-hour baseline, train on older days / test on newer days.
- **3.11 Privacy & reliability design** (summarise doc 04).
- **3.12 Experimental setup:** locations, camera height, dates, weather, devices, the ground-truth procedure,
  inter-rater agreement, metrics (from the testing plan).

## 4. Results
- **4.1 Detection & counting:** results table by time of day and weather; a chart of accuracy per condition.
- **4.2 Speed accuracy:** GPS test table.
- **4.3 Congestion status:** confusion matrix (GREEN/YELLOW/RED).
- **4.4 Alerts:** false alarm rate, missed jams, alert delay; cause accuracy table.
- **4.5 Performance:** FPS on laptop vs Raspberry Pi (with/without NCNN).
- **4.6 Adaptive signal simulation:** the fixed vs adaptive table across balanced/uneven/shifting demand;
  ambulance wait; failure test.
- **4.7 Prediction:** accuracy vs baseline, RED recall/precision (with REAL data only).
- **4.8 Impact estimate:** time, fuel, CO2 (realistic and best case), faster officer response.
- Include 2–3 screenshots: the detection window (blurred), the officer dashboard, a Telegram alert.

## 5. Cost analysis
Table from doc 03; comparison with commercial systems; payback estimate.

## 6. Discussion & limitations (be honest, it earns marks)
- Lower accuracy at night, in fog, and with raindrops on the lens; heavy occlusion in dense jams.
- Single-camera speed error; homography only valid on the flat calibrated area.
- Rule-based causes and plate blurring can fail; thresholds depend on the site and need calibration.
- The signal results are a **simulation**: real deployment needs integration with certified controllers.
- Adaptive gains depend on how uneven the demand is (≈ 0% balanced, large for uneven).
- Limited test data (number of clips, locations, days).

## 7. Conclusion & future work
- Summary of what was achieved, answering the research question directly.
- Future work: a trained plate detector; a night/rain fine-tuned model; a model trained on Jordanian ambulances;
  multi-intersection coordination ("green waves"); integration with Google Maps/Waze-style data;
  SMS backup alerts; a field pilot with the traffic police / Greater Amman Municipality.

## References
Use one citation style consistently (APA or IEEE).

## Appendices
Configuration file, ground-truth template, extra result tables, the ethics/permission letter.
