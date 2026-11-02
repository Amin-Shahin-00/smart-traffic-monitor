"""Decide if a road is GREEN, YELLOW or RED.

Two measurements are combined:
  * OCCUPANCY - what % of the road surface is covered by vehicles.
  * SPEED     - the average speed of the vehicles on the road.

Why both? A road can be full of cars that move fast (busy but fine),
or have few cars that don't move at all (something is wrong). Using
both gives a much better picture than counting cars alone.

The rules (numbers come from config.yaml):
  RED    if occupancy > 60%   OR  speed < 10 km/h (with enough cars on the road)
  YELLOW if occupancy > 30%   OR  speed < 25 km/h (with enough cars on the road)
  GREEN  otherwise
"""
from collections import deque

import cv2
import numpy as np

GREEN, YELLOW, RED = "GREEN", "YELLOW", "RED"
LEVEL = {GREEN: 0, YELLOW: 1, RED: 2}   # handy for charts and the prediction model


def classify_status(occupancy, avg_speed, n_vehicles, cfg):
    """The core rule. Pure function: same inputs -> same answer (easy to test)."""
    speed_rule_applies = avg_speed is not None and n_vehicles >= cfg["min_vehicles_for_speed_rule"]

    if occupancy > cfg["yellow_max_occupancy"]:
        return RED
    if speed_rule_applies and avg_speed < cfg["red_speed_kmh"]:
        return RED
    if occupancy >= cfg["green_max_occupancy"]:
        return YELLOW
    if speed_rule_applies and avg_speed < cfg["yellow_speed_kmh"]:
        return YELLOW
    return GREEN


def occupancy_percent(boxes, road_mask):
    """% of the road (white pixels in road_mask) covered by vehicle boxes.

    We paint every vehicle box onto a black image, then count how many of
    those painted pixels are ON the road. Overlapping cars are only counted once.
    """
    road_pixels = int(np.count_nonzero(road_mask))
    if road_pixels == 0:
        return 0.0
    painted = np.zeros_like(road_mask)
    for x1, y1, x2, y2 in boxes:
        # Use the lower 60% of the box: the top of a tall bus "hangs over"
        # the road behind it in the picture and would exaggerate occupancy.
        top = int(y1 + 0.4 * (y2 - y1))
        cv2.rectangle(painted, (int(x1), top), (int(x2), int(y2)), 255, thickness=-1)
    covered = np.count_nonzero(cv2.bitwise_and(painted, road_mask))
    return 100.0 * covered / road_pixels


def make_road_mask(frame_shape, polygon):
    """White polygon (the road) on a black image the same size as the frame."""
    mask = np.zeros(frame_shape[:2], dtype=np.uint8)
    cv2.fillPoly(mask, [np.array(polygon, dtype=np.int32)], 255)
    return mask


class CongestionMonitor:
    """Keeps a short history so the color is stable (no flicker every frame)."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.window = cfg["smoothing_seconds"]
        self.samples = deque()   # (t, occupancy, avg_speed, n_vehicles)
        self.trend_window = cfg.get("trend_seconds", 120)
        self.trend = deque()     # (t, occupancy) over 2 minutes, to see if it's getting worse
        self.road_mask = None

    def measure_occupancy(self, frame, boxes):
        if self.road_mask is None:
            self.road_mask = make_road_mask(frame.shape, self.cfg["road_polygon"])
        return occupancy_percent(boxes, self.road_mask)

    def update(self, t, occupancy, avg_speed, n_vehicles):
        """Add one measurement and return (status, smoothed values)."""
        self.samples.append((t, occupancy, avg_speed, n_vehicles))
        while self.samples and t - self.samples[0][0] > self.window:
            self.samples.popleft()
        self.trend.append((t, occupancy))
        while self.trend and t - self.trend[0][0] > self.trend_window:
            self.trend.popleft()

        occ =sum(s[1] for s in self.samples) / len(self.samples)
        speeds = [s[2] for s in self.samples if s[2] is not None]
        speed = sum(speeds) / len(speeds) if speeds else None
        n = round(sum(s[3] for s in self.samples) / len(self.samples))

        status = classify_status(occ, speed, n, self.cfg)
        return status, {"occupancy": occ, "avg_speed": speed, "n_vehicles": n,
                        "rising": self.is_rising()}

    def is_rising(self, min_slope_per_min=3.0):
        """Is occupancy going up? We fit a straight line through the last
        2 minutes of samples. A slope above +3% per minute = building up."""
        if len(self.trend) < 5:
            return False
        ts = np.array([s[0] for s in self.trend])
        occ = np.array([s[1] for s in self.trend])
        if ts[-1] - ts[0] < 30:   # need at least 30 s of data to judge a trend
            return False
        slope_per_sec = np.polyfit(ts - ts[0], occ, 1)[0]
        return slope_per_sec * 60 >= min_slope_per_min
