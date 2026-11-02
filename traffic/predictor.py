"""Forecast jams by time of day, so officers can be placed BEFORE the jam.

Idea: traffic repeats. Monday 8:00 on University St looks like last
Monday 8:00. We teach a Random Forest (a set of many decision trees that
vote) to answer:

    "For camera X, on weekday W, at hour H -> GREEN, YELLOW or RED?"

Inputs (features): hour, weekday, weekend yes/no, camera
Output (label):    the most common status in that hour

We compare against a simple baseline ("always predict the most common
status for that camera and hour") - a fair test for the research paper.
"""
import math
import random
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from .congestion import GREEN, LEVEL, RED, YELLOW

NAMES = {0: GREEN, 1: YELLOW, 2: RED}
# In Jordan the weekend is Friday (4) and Saturday (5) in Python's numbering (Mon=0)
WEEKEND = {4, 5}


def local_times(ts_series):
    """Unix timestamps -> LOCAL date/time. (pandas would give UTC by default, and
    then "8:00 rush hour" would show up at the wrong hour.)"""
    local_tz = datetime.now().astimezone().tzinfo
    return pd.to_datetime(ts_series, unit="s", utc=True).dt.tz_convert(local_tz).dt.tz_localize(None)


def hourly_table(readings):
    """Turn raw readings (every few seconds) into one row per camera per hour."""
    df = pd.DataFrame(readings)
    if df.empty:
        return df
    df["time"] = local_times(df["ts"])
    df["date"] = df["time"].dt.date
    df["hour"] = df["time"].dt.hour
    df["weekday"] = df["time"].dt.weekday
    df["level"] = df["status"].map(LEVEL)
    table = (df.groupby(["camera_id", "date", "hour", "weekday"])
               .agg(level=("level", "mean"), occupancy=("occupancy", "mean"))
               .reset_index())
    table["label"] = table["level"].round().astype(int)   # 0/1/2
    table["weekend"] = table["weekday"].isin(WEEKEND).astype(int)
    return table


class JamPredictor:
    def __init__(self):
        self.model = RandomForestClassifier(n_estimators=150, max_depth=10, random_state=0)
        self.cameras = []

    def _features(self, cameras, hours, weekdays):
        rows = []
        for cam, h, wd in zip(cameras, hours, weekdays):
            row = {"hour_sin": math.sin(2 * math.pi * h / 24),   # so 23:00 and 00:00 are "close"
                   "hour_cos": math.cos(2 * math.pi * h / 24),
                   "hour": h, "weekday": wd, "weekend": int(wd in WEEKEND)}
            for c in self.cameras:                               # one-hot camera columns
                row[f"cam_{c}"] = int(cam == c)
            rows.append(row)
        return pd.DataFrame(rows)

    def fit(self, table):
        self.cameras = sorted(table["camera_id"].unique())
        X = self._features(table["camera_id"], table["hour"], table["weekday"])
        self.model.fit(X, table["label"])
        return self

    def evaluate(self, table, test_days=7):
        """Train on older days, test on the last `test_days` days (like real life)."""
        dates = sorted(table["date"].unique())
        cut = dates[-test_days]
        train, test = table[table["date"] < cut], table[table["date"] >= cut]
        self.fit(train)
        X = self._features(test["camera_id"], test["hour"], test["weekday"])
        pred = self.model.predict(X)
        accuracy = float((pred == test["label"].values).mean())

        # Baseline: most common label for (camera, hour) in the training data
        common = train.groupby(["camera_id", "hour"])["label"].agg(lambda s: s.mode()[0])
        base = [common.get((c, h), 0) for c, h in zip(test["camera_id"], test["hour"])]
        baseline = float((np.array(base) == test["label"].values).mean())

        # How well do we catch the RED hours? (that's what matters for officers)
        red_true = test["label"].values == 2
        red_pred = pred == 2
        recall = float((red_true & red_pred).sum() / max(red_true.sum(), 1))
        precision = float((red_true & red_pred).sum() / max(red_pred.sum(), 1))
        self.fit(table)   # final model uses all the data
        return {"accuracy": accuracy, "baseline_accuracy": baseline,
                "red_recall": recall, "red_precision": precision,
                "train_rows": len(train), "test_rows": len(test)}

    def forecast_day(self, date):
        """Probability of GREEN/YELLOW/RED for every camera and hour of a given day."""
        wd = date.weekday()
        cams = [c for c in self.cameras for _ in range(24)]
        hours = [h for _ in self.cameras for h in range(24)]
        proba = self.model.predict_proba(self._features(cams, hours, [wd] * len(cams)))
        classes = list(self.model.classes_)
        out = []
        for cam, h, p in zip(cams, hours, proba):
            probs = {NAMES[c]: float(p[classes.index(c)]) if c in classes else 0.0 for c in (0, 1, 2)}
            out.append({"camera_id": cam, "hour": h, **{f"p_{k.lower()}": v for k, v in probs.items()},
                        "predicted": max(probs, key=probs.get)})
        return out


def officer_plan(forecast, red_threshold=0.5):
    """Where and when to send officers: hours with a high chance of RED."""
    plan = [f for f in forecast if f["p_red"] >= red_threshold]
    return sorted(plan, key=lambda f: (f["hour"], -f["p_red"]))


# ----------------------------------------------------------------------
# Synthetic history - lets you demo the system before collecting real data.
# Replace with your own recorded readings for the final results!
# ----------------------------------------------------------------------
def synthetic_readings(cameras, days=28, step_minutes=5, seed=1, end=None):
    rng = random.Random(seed)
    end = end or datetime.now().replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)
    # Each camera gets a "busyness" factor so some roads are worse than others
    busy = {c: 0.7 + 0.6 * rng.random() for c in cameras}
    rows, t = [], start
    while t < end:
        h = t.hour + t.minute / 60
        weekend = t.weekday() in WEEKEND
        # Two rush hours: morning (~8:00) and afternoon (~15:30); weaker on weekends
        morning = math.exp(-((h - 8.0) ** 2) / 1.2)
        afternoon = math.exp(-((h - 15.5) ** 2) / 2.5)
        evening = 0.5 * math.exp(-((h - 20.0) ** 2) / 3.0)
        base = 12 + 70 * (0.4 * morning + 0.9 * afternoon + evening) if weekend else \
               12 + 70 * (morning + 0.9 * afternoon + 0.4 * evening)
        for c in cameras:
            occ = max(0.0, min(100.0, base * busy[c] + rng.gauss(0, 6)))
            speed = max(2.0, 60 - 0.65 * occ + rng.gauss(0, 4))
            status = RED if (occ > 60 or speed < 10) else YELLOW if (occ >= 30 or speed < 25) else GREEN
            rows.append({"camera_id": c, "ts": t.timestamp(), "status": status,
                         "vehicles": int(occ / 3), "avg_speed": round(speed, 1),
                         "occupancy": round(occ, 1), "flow_per_min": round(occ * 0.35, 1),
                         "condition": "night" if (h < 5.5 or h > 19) else "day"})
        t += timedelta(minutes=step_minutes)
    return rows
