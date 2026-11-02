"""Train the jam-prediction model from the readings stored in the database.

    python tools/train_predictor.py

Needs at least ~2 weeks of readings. For a demo, first generate some:
    python tools/simulate_cameras.py --history-days 28
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import joblib

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic import storage                                              # noqa: E402
from traffic.config import PROJECT_ROOT, load_config                     # noqa: E402
from traffic.predictor import JamPredictor, hourly_table, officer_plan   # noqa: E402


def main():
    cfg = load_config()
    rows = storage.readings_since(cfg["database"], 0)
    table = hourly_table(rows)
    days = table["date"].nunique() if not table.empty else 0
    if days < 10:
        sys.exit(f"Only {days} days of data. Collect more, or run: "
                 "python tools/simulate_cameras.py --history-days 28")

    model = JamPredictor()
    scores = model.evaluate(table, test_days=min(7, days // 3))
    print("\nModel test (trained on older days, tested on the most recent days):")
    print(f"  accuracy           {scores['accuracy']:.1%}")
    print(f"  baseline accuracy  {scores['baseline_accuracy']:.1%}   (same-hour-history rule)")
    print(f"  RED recall         {scores['red_recall']:.1%}   (share of real jams we predicted)")
    print(f"  RED precision      {scores['red_precision']:.1%}   (share of predicted jams that happened)")

    out = PROJECT_ROOT / "models" / "jam_predictor.joblib"
    out.parent.mkdir(exist_ok=True)
    joblib.dump(model, out)
    print(f"\nModel saved to {out}")

    tomorrow = date.today() + timedelta(days=1)
    names = {c["id"]: c["name"] for c in cfg["cameras"]}
    print(f"\nOfficer plan for {tomorrow} (hours with >= 50% chance of RED):")
    plan = officer_plan(model.forecast_day(tomorrow))
    for p in plan:
        print(f"  {p['hour']:02d}:00  {names.get(p['camera_id'], p['camera_id']):28} {p['p_red']:.0%}")
    if not plan:
        print("  no jams expected")


if __name__ == "__main__":
    main()
