# Cost Estimate — one monitored location

**Idea:** reuse the city's **existing cameras** (most traffic cameras can stream video over the
network, RTSP) and add only a small computer next to each one.

Prices are in USD (1 USD ≈ 0.709 JOD) and were **checked in October 2026**. Edge-AI hardware got much
more expensive during 2026 because of a worldwide memory shortage: Raspberry Pi raised prices several
times, and NVIDIA raised the Jetson Orin Nano Super from $249 to $399. **Check again just before
submitting**, and cite the source and date in the paper.

## 1. Edge device options

| Item | A: Raspberry Pi 5 4 GB (CPU only) | B: Pi 5 4 GB + AI HAT+ 2 | C: NVIDIA Jetson Orin Nano Super |
|---|---|---|---|
| Computer | Pi 5 4 GB ≈ $110 ¹ | Pi 5 4 GB ≈ $110 | Dev kit ≈ $399 ² |
| AI accelerator | — | AI HAT+ 2 ≈ $200 ² | built in |
| Power supply | ≈ $12 | ≈ $12 | included |
| Storage | 64 GB microSD ≈ $12 | ≈ $12 | 128 GB SSD ≈ $20 |
| Case + cooling | ≈ $15 | ≈ $15 | ≈ $15 |
| Outdoor IP65 box | ≈ $30 | ≈ $30 | ≈ $30 |
| 4G modem (if no cable) | ≈ $45 | ≈ $45 | ≈ $45 |
| Small UPS / battery | ≈ $35 | ≈ $35 | ≈ $35 |
| **Total per location** | **≈ $260 (≈ 185 JOD)** | **≈ $460 (≈ 325 JOD)** | **≈ $545 (≈ 385 JOD)** |
| Expected speed (YOLOv8n) | ~8–12 FPS with NCNN export | 25+ FPS | 30+ FPS |
| Cameras per device | 1 | 2–3 | 3–4 |

¹ Sources disagree ($85 vs $110). We use the higher figure to be safe. The 2 GB model ($77.50) can also run
YOLOv8n, which needs less than 1 GB of RAM, so it is a cheaper option worth testing.
² Current list prices after the 2026 increases (launch prices were $130 and $249).

*Note: the original Jetson Nano (2019) is discontinued. The Orin Nano is its replacement.*
We only need about **5 FPS**, because traffic doesn't change in a fraction of a second. **Option A is enough for one camera.**
(Measured on the test laptop: about 14–24 FPS on CPU, see the results table.)

## 2. If a location has no camera

| Item | Price |
|---|---|
| Outdoor IP camera with infrared night vision (PoE, 4 MP) | ≈ $60–150 |
| PoE switch/injector + cable | ≈ $25 |
| Pole bracket — mount **high** (5 m+), see testing plan | ≈ $15 |

## 3. Running costs (per location, per month)

| Item | Cost |
|---|---|
| Mobile data (only numbers + a few small snapshots, under 1 GB/month) | ≈ 3–5 JOD |
| Electricity (Pi 5 ≈ 5–8 W ≈ 5 kWh/month) | < 1 JOD |
| Telegram alerts | free |
| Central server (small cloud VPS or a municipality PC), shared by all locations | ≈ 5–10 USD total |

## 4. Example: pilot with 10 intersections (option A, existing cameras)

| | Cost |
|---|---|
| 10 edge devices | ≈ 1,850 JOD |
| Server for one year | ≈ 85 JOD |
| Data + electricity, 1 year | ≈ 600 JOD |
| **First-year total** | **≈ 2,535 JOD** |

## 5. Comparison with commercial adaptive signal systems

U.S. Department of Transportation reports put the **installation** of commercial adaptive signal control at
roughly **$8,000–$60,000 per intersection**, depending on the system (2010 dollars, so higher today). A survey of
22 agencies found an average of about **$28,700–$38,200 per intersection**, plus about $1,000 per year in
maintenance.

- [ITS JPO: ASCT installation $8,000–$35,000 per intersection](https://www.itskrs.its.dot.gov/2015-sc00355)
- [FHWA-related cost data (ROSA P)](https://rosap.ntl.bts.gov/view/dot/26729/dot_26729_DS1.pdf)

Our device costs about **185 JOD (≈ $260)** per location because it:
* reuses existing cameras,
* uses open-source software (YOLO, OpenCV, Flask) and free Telegram alerts,
* processes video on the device, so only small numbers are sent.

**Fair note for the paper:** commercial systems include certified signal hardware, support, and years of field
testing. Our cost covers monitoring and alerting. Connecting to real signal controllers safely would add
integration and certification costs.

## 6. Payback (link to the impact estimate)
Fuel saved for drivers at one intersection, from `02_impact_estimate.md`, at **1.050 JOD/L** (90-octane, October 2026):

| Case | Fuel saved / day | Value / day | A 185 JOD device pays back in |
|---|---|---|---|
| Realistic (moderately uneven traffic, −10% delay) | ≈ 7 L | ≈ 7 JOD | ≈ 4 weeks |
| Best case (shifting rush hour, −54% delay) | ≈ 82 L | ≈ 86 JOD | ≈ 2–3 days |

This counts fuel only. It leaves out the drivers' time, faster clearing of blocked roads, and faster emergency response,
which are the system's main benefits.

## Price sources (checked October 2026)
- Pi 5 2 GB price rise: [Phoronix](https://www.phoronix.com/news/Raspberry-Pi-5-2GB-Price-77.50), [Raspberry Pi news](https://www.raspberrypi.com/news/more-memory-driven-price-rises/), [Tom's Hardware](https://www.tomshardware.com/raspberry-pi/component-shortages-drive-raspberry-pi-prices-up-by-up-to-23-percent-escalating-lpddr4-lpddr5-costs-trigger-the-third-price-hike-of-the-year)
- AI HAT+ 2 and Jetson prices: [computingforgeeks](https://computingforgeeks.com/edge-llm-jetson-orin-vs-ai-hat-2-vs-hailo-10h/), [kunalganglani.com](https://www.kunalganglani.com/blog/raspberry-pi-5-vs-jetson-orin-nano-edge-ai)
- Jordan fuel price: [Jordan News, October 2026](https://www.jordannews.jo/Section-112/Economy/Jordan-Raises-Gasoline-and-Diesel-Prices-for-October-56784), [Petra news agency](https://petra.gov.jo/ar/index.php/en/news/kerosene-price-unchanged-90-octane-gasoline-diesel-rise-jd01-1)
