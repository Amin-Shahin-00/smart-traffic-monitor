# Impact Estimate — waiting time, fuel, emissions

## 1. Method (simple and transparent)

```
waiting time saved / day  = vehicles per day × seconds saved per vehicle ÷ 3600      (hours)
fuel saved / day          = waiting hours saved × idle fuel use                     (liters)
CO2 avoided / day         = fuel saved × 2.31 kg CO2 per liter of gasoline           (kg)
money saved / day         = fuel saved × fuel price                                 (JOD)
```

Calculated by `tools/impact.py`. Default constants (checked October 2026; cite them in your paper):

| Constant | Default | Source |
|---|---|---|
| Idle fuel use | 0.6 L/h | US Department of Energy figure of ~0.16 gal/h for a compact car with a 2.0 L engine (a large sedan is ~0.4 gal/h ≈ 1.5 L/h), reported in [SlashGear](https://www.slashgear.com/1680932/engine-idling-gas-usage/). Find the original DOE / [Argonne idle-reduction](https://www.anl.gov/es/idle-reduction-research) page to cite. |
| CO2 per liter of gasoline | 2.35 kg | US EPA: 8,887 g CO2 per gallon of gasoline |
| Fuel price | 1.050 JOD/L | 90-octane, from 1 October 2026 ([Jordan News](https://www.jordannews.jo/Section-112/Economy/Jordan-Raises-Gasoline-and-Diesel-Prices-for-October-56784)). It changes monthly, so update it before submitting. |
| Busy hours per day | 14 | assumption: hours with real traffic |

The estimate is **conservative**: every vehicle is treated as a small car (buses and trucks burn more),
and only time waiting at the light is counted.

## 2. Where the "seconds saved" come from

**Two sources, in order of strength:**

1. **Your field data (best).** At the intersection, time 30+ random cars from joining the queue to
   crossing the stop line (two people with stopwatches). That gives the *before* delay. Count vehicles per hour
   per direction, then run the simulation with **your** numbers:
   ```powershell
   python tools/simulate_intersection.py --ns-per-hour 950 --ew-per-hour 420 --runs 20
   python tools/impact.py --before-delay <your measured> --after-delay <simulated adaptive> --vehicles-per-day <your count>
   ```
2. **Simulation only (current numbers).** Use these for the demo only, never as your final result.

## 3. Current simulation results (20 runs × 60 min each, same random traffic for both)

| Traffic situation | Fixed timing | Adaptive (ours) | Change |
|---|---|---|---|
| Balanced, 700 / 650 veh/h | 19.8 s | 20.0 s | ≈ 0% (no gain) |
| Moderately uneven, 900 / 500 veh/h | 20.9 s | 18.8 s | −10% |
| Strongly uneven, 1100 / 400 veh/h | 24.5 s | 17.6 s | −28% |
| Rush hour that shifts direction (built-in stress test) | 41.2 s | 19.1 s | −54% |
| **Ambulance waiting at the red light** | 16.7 s | ~3.7 s | −78% |
| Camera failure test (5 min without data) | — | fixed timing for 285 of 300 s | fallback works (15 s timeout) |

**How the smart light measures demand (and a mistake we fixed):** our first version shared the green time by the
*longest queue* in each direction. Testing showed this was wrong: a quiet road sitting under a long red also builds
a queue, so both roads looked equally busy. In a short test the smart light even lost to the fixed timer. The
controller now uses **how many cars arrive per cycle** (counted by the camera as new vehicles entering its view)
plus the cars still waiting, which is the "flow" idea behind Webster's classic signal-timing method. It also needs about
**one 90-second cycle** to adapt after the traffic changes, so very short bursts of traffic gain little. Both points
are good material for the paper's Discussion section.

**Example video:** `results/traffic_light_demo.mp4` (made by `python tools/make_traffic_light_video.py`) shows the fixed
timer and the smart light side by side on the same cars. North-South is busy for 5 minutes, then East-West.
Over 20 random runs of that scenario the smart light waits 24% less on average and is better in 20 of 20.

**What this means (important for the paper):**
* Adaptive timing does **not** help when traffic is balanced and steady, because a good fixed plan is already near-optimal.
* It helps **a lot** when one direction is much busier, or when the busy direction changes during the day,
  which is exactly the situation in a rush hour.
* So the impact at a real intersection depends on how uneven its traffic is. **Measure it** before you claim a number.
* Published field studies of adaptive signal systems usually report delay reductions of about 10–40%.
  Look up and cite 2–3 such studies in the literature review, and compare your number with them.

### Example: realistic vs best case (one intersection)

| Item | Realistic: moderately uneven traffic (`results/impact_report_realistic.md`) | Best case: shifting rush hour (`results/impact_report.md`) |
|---|---|---|
| Wait per vehicle | 20.9 s → 18.8 s (−10%) | 41 s → 19 s (−54%) |
| Waiting time saved / year | ≈ 4,200 h | ≈ 50,000 h |
| Fuel saved / year | ≈ 2,500 L | ≈ 30,000 L |
| CO2 avoided / year | ≈ 5.9 t | ≈ 70 t |
| Driver fuel money / year | ≈ 2,600 JOD | ≈ 31,000 JOD |

⚠️ The best case uses the stress scenario's rush-hour volume for all 14 busy hours, so it is an **upper bound**.
Present the **range**, and replace both with your measured numbers.

## 4. Faster officer response (the main community benefit)

Today, police usually learn about a blocked road from patrols or citizen calls. Our system alerts after
`red_minutes` (3 min) plus the measured alert delay.

| | Before (estimate it: interview a traffic officer, or count how long blocked roads last) | After (measured in tests) |
|---|---|---|
| Time until police know about a jam | ~15 min (example — replace with your interview data) | ~3.5 min |
| Saved per incident | | ~11.5 min |

Each minute a blocked road is cleared earlier saves waiting time for **every** car stuck behind it.
For example, a jam holding 200 cars that ends 10 minutes earlier saves about 33 car-hours.

## 5. Other benefits (qualitative)
* Ambulances and fire trucks lose fewer seconds at intersections.
* Officers are placed **before** predicted jams (prediction model), not after.
* Drivers avoid red roads (public page), which spreads traffic more evenly.
* The city gets data for planning: worst roads and peak times.
