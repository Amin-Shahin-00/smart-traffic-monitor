"""Estimate the impact: waiting time saved, fuel saved, CO2 avoided.

Two ways to feed it data:
  A) From the simulation (default):
        python tools/simulate_intersection.py
        python tools/impact.py
  B) From YOUR field measurements (better for the paper):
        python tools/impact.py --before-delay 48 --after-delay 36 --vehicles-per-day 18000
     (before/after = average seconds a car waits at the light, measured with a stopwatch
      on sample cars, see docs/01_testing_plan.md)

Formulas (simple and transparent - write them in the paper):
  hours saved per day = vehicles per day x seconds saved per vehicle / 3600
  fuel saved (L)      = hours saved x idle fuel use (L per hour)
  CO2 saved (kg)      = fuel saved x 2.31 kg CO2 per liter of gasoline
  money saved (JOD)   = fuel saved x fuel price
The default constants are typical published values - CHECK and CITE them,
and update the fuel price to the current Jordanian price.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--before-delay", type=float, help="avg wait per vehicle BEFORE (s)")
    ap.add_argument("--after-delay", type=float, help="avg wait per vehicle AFTER (s)")
    ap.add_argument("--vehicles-per-day", type=float, help="vehicles through the intersection per day")
    ap.add_argument("--busy-hours", type=float, default=14, help="hours/day with real traffic")
    ap.add_argument("--idle-fuel-lph", type=float, default=0.6,
                    help="fuel burned by an idling car, L/h (US DOE: ~0.16 gal/h = 0.6 L/h for a 2.0 L compact car)")
    ap.add_argument("--co2-per-liter", type=float, default=2.35,
                    help="kg CO2 per liter gasoline (US EPA: 8,887 g per gallon = 2.35 kg/L)")
    ap.add_argument("--fuel-price", type=float, default=1.05,
                    help="JOD per liter, 90-octane, October 2026 (update to today's price)")
    ap.add_argument("--intersections", type=int, default=10, help="scale-up: number of intersections")
    ap.add_argument("--detect-before-min", type=float, default=15,
                    help="minutes until police learn about a jam today (from interviews/calls)")
    ap.add_argument("--detect-after-min", type=float, default=3.5,
                    help="alert timer + alert delay measured in tests")
    args = ap.parse_args()

    source = "field measurements"
    if args.before_delay is None or args.after_delay is None:
        sim_file = ROOT / "results" / "simulation_results.json"
        if not sim_file.exists():
            sys.exit("Run tools/simulate_intersection.py first, or give --before-delay/--after-delay.")
        sim = json.loads(sim_file.read_text(encoding="utf-8"))
        before, after = sim["fixed_avg_delay_s"], sim["adaptive_avg_delay_s"]
        per_day = args.vehicles_per_day or sim["vehicles_per_hour"] * args.busy_hours
        source = f"simulation ({sim['runs']} runs) - replace with field data for final results"
    else:
        before, after = args.before_delay, args.after_delay
        per_day = args.vehicles_per_day or 15000

    saved_s = before - after
    hours_day = per_day * saved_s / 3600
    fuel_day = hours_day * args.idle_fuel_lph
    co2_day = fuel_day * args.co2_per_liter
    money_day = fuel_day * args.fuel_price
    n = args.intersections

    lines = [
        "# Impact estimate",
        "",
        f"Data source: **{source}**",
        "",
        "| Item | One intersection / day | One intersection / year | "
        f"{n} intersections / year |",
        "|---|---|---|---|",
        f"| Avg wait per vehicle | {before:.0f} s → {after:.0f} s (−{100 * saved_s / before:.0f}%) | | |",
        f"| Vehicles | {per_day:,.0f} | {per_day * 365:,.0f} | {per_day * 365 * n:,.0f} |",
        f"| Waiting time saved | {hours_day:,.0f} h | {hours_day * 365:,.0f} h | {hours_day * 365 * n:,.0f} h |",
        f"| Fuel saved | {fuel_day:,.0f} L | {fuel_day * 365:,.0f} L | {fuel_day * 365 * n:,.0f} L |",
        f"| CO2 avoided | {co2_day:,.0f} kg | {co2_day * 365 / 1000:,.1f} t | {co2_day * 365 * n / 1000:,.1f} t |",
        f"| Fuel money saved | {money_day:,.0f} JOD | {money_day * 365:,.0f} JOD | {money_day * 365 * n:,.0f} JOD |",
        "",
        f"Jam detection: police learn about a blocked road after **{args.detect_after_min} min** "
        f"instead of about **{args.detect_before_min} min** "
        f"({args.detect_before_min - args.detect_after_min:.1f} min faster per incident).",
        "",
        "Assumptions: idle fuel use "
        f"{args.idle_fuel_lph} L/h, {args.co2_per_liter} kg CO2/L, fuel price {args.fuel_price} JOD/L, "
        f"{args.busy_hours} busy hours/day. Every car is treated as a gasoline passenger car "
        "(buses and trucks burn more, so this is a conservative estimate). Only time at the light "
        "is counted, not stop-and-go on the road.",
    ]
    report = "\n".join(lines)
    out = ROOT / "results" / "impact_report.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(report, encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    print(report)
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()
