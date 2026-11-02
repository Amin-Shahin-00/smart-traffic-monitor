"""Compare FIXED vs ADAPTIVE traffic lights, and test the failure plan + emergency priority.

    python tools/simulate_intersection.py
    python tools/simulate_intersection.py --runs 20      # average over 20 random days

Writes results/simulation_results.json (used by tools/impact.py).
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic.config import PROJECT_ROOT, load_config   # noqa: E402
from traffic.simulation import run_simulation          # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=10, help="number of random repetitions")
    ap.add_argument("--ns-per-hour", type=float, help="YOUR measured vehicles/hour north-south")
    ap.add_argument("--ew-per-hour", type=float, help="YOUR measured vehicles/hour east-west")
    ap.add_argument("--saturation", type=float, default=0.8,
                    help="cars/second leaving on green (measure: count cars in 10 s of green)")
    args = ap.parse_args()
    tl = load_config()["traffic_light"]

    # Default = built-in rush-hour scenario (demand changes over the hour and at times exceeds
    # what fixed timing can serve -> a STRESS test). With your counts = a realistic test.
    scenario = None
    if args.ns_per_hour and args.ew_per_hour:
        scenario = {"minutes": 60, "saturation_flow": args.saturation,
                    "arrivals": [(0, {"NS": args.ns_per_hour / 3600, "EW": args.ew_per_hour / 3600})]}

    fixed, adaptive, em_fixed, em_prio, fail = [], [], [], [], []
    for seed in range(args.runs):
        # Same seed = exactly the same cars arrive in both runs -> fair comparison.
        # The ambulance arrives at a different moment in each run (minute 20-40),
        # so we don't always catch the light at the same point of its cycle.
        # Delay comparison WITHOUT ambulances (so both runs face exactly the same traffic)
        fixed.append(run_simulation(tl, adaptive=False, seed=seed, scenario=scenario))
        adaptive.append(run_simulation(tl, adaptive=True, seed=seed, scenario=scenario))
        fail.append(run_simulation(tl, adaptive=True, seed=seed, camera_failure=(45, 50),
                                   scenario=scenario))
        # Separate ambulance test: same moment, with and without priority
        em = (20 + (seed * 7.37) % 20, "EW")
        em_fixed.append(run_simulation(tl, adaptive=False, priority=False, seed=seed,
                                       emergency=em, scenario=scenario)["emergency_wait_s"])
        em_prio.append(run_simulation(tl, adaptive=True, priority=True, seed=seed,
                                      emergency=em, scenario=scenario)["emergency_wait_s"])

    def mean(key, runs):
        return statistics.mean(r[key] for r in runs)

    f_delay, a_delay = mean("avg_delay_s", fixed), mean("avg_delay_s", adaptive)
    result = {
        "runs": args.runs,
        "scenario": "measured volumes" if scenario else "built-in rush-hour stress scenario",
        "fixed_avg_delay_s": round(f_delay, 1),
        "adaptive_avg_delay_s": round(a_delay, 1),
        "delay_reduction_pct": round(100 * (f_delay - a_delay) / f_delay, 1),
        "fixed_total_wait_hours": round(mean("total_wait_hours", fixed), 1),
        "adaptive_total_wait_hours": round(mean("total_wait_hours", adaptive), 1),
        "vehicles_per_hour": round(mean("served", fixed)),
        "fixed_max_queue": max(max(r["max_queue"].values()) for r in fixed),
        "adaptive_max_queue": max(max(r["max_queue"].values()) for r in adaptive),
        "emergency_wait_fixed_s": round(statistics.mean(w for w in em_fixed if w is not None), 1),
        "emergency_wait_priority_s": round(statistics.mean(w for w in em_prio if w is not None), 1),
        "failure_test_fixed_seconds": fail[0]["mode_seconds"]["FIXED"],
        "failure_test_note": "camera data cut from minute 45 to 50; controller must use FIXED timing",
    }

    out = PROJECT_ROOT / "results" / "simulation_results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")

    print(f"\nIntersection simulation ({args.runs} runs x 60 min)\n")
    print(f"{'':32}{'FIXED':>10}{'ADAPTIVE':>12}")
    print(f"{'Average delay per car (s)':32}{result['fixed_avg_delay_s']:>10}{result['adaptive_avg_delay_s']:>12}")
    print(f"{'Total waiting (car-hours)':32}{result['fixed_total_wait_hours']:>10}{result['adaptive_total_wait_hours']:>12}")
    print(f"{'Longest queue (cars)':32}{result['fixed_max_queue']:>10}{result['adaptive_max_queue']:>12}")
    print(f"{'Ambulance wait at light (s)':32}{result['emergency_wait_fixed_s']:>10}{result['emergency_wait_priority_s']:>12}")
    print(f"\nDelay reduction: {result['delay_reduction_pct']}%")
    print(f"Failure test: during the 5-minute camera outage the controller ran FIXED timing for "
          f"{result['failure_test_fixed_seconds']} s of 300 s (it waits data_timeout_seconds "
          f"before deciding the camera is down).")
    print(f"\nSaved to {out}")


if __name__ == "__main__":
    main()
