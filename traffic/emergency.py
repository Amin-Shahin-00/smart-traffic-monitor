"""Emergency vehicle detection (ambulance, fire truck).

The standard YOLO model does NOT know "ambulance" - it sees a truck or car.
So we use two methods together:

  Method A - FLASHING LIGHTS (works out of the box):
     Emergency vehicles have red/blue lights on the roof that switch on and off.
     For each vehicle we look at the top part of its box and measure how much
     bright red or blue it has. If that value jumps up and down several times
     within 2 seconds -> flashing lights -> emergency vehicle.

  Method B - CUSTOM MODEL (more accurate, optional):
     Train a small YOLO model on ambulance / fire-truck photos (see README,
     "Training an emergency model"). Put its path in config: emergency.custom_model.

When an emergency vehicle is found, the traffic light controller switches
to EMERGENCY mode and gives a green light to its direction.
"""
from collections import deque

import cv2
import numpy as np


def light_score(frame, bbox):
    """Fractions of bright RED and bright BLUE pixels in the top 30% of a vehicle box (roof lights)."""
    x1, y1, x2, y2 = (int(v) for v in bbox)
    y2_roof = y1 + max(2, int(0.3 * (y2 - y1)))
    roof = frame[max(0, y1):y2_roof, max(0, x1):x2]
    if roof.size == 0:
        return 0.0, 0.0
    hsv = cv2.cvtColor(roof, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    # Very strong, glowing color only. (A softer rule made ordinary red/orange
    # cars "flicker" because video compression shifts their colors slightly.)
    bright = (s > 150) & (v > 220)
    red = bright & ((h < 10) | (h > 170))
    blue = bright & (h > 100) & (h < 130)
    return float(np.count_nonzero(red)) / red.size, float(np.count_nonzero(blue)) / red.size


def count_toggles(scores):
    """How many times a light clearly switched ON -> OFF or OFF -> ON.

    Uses two levels (called "hysteresis"): ON above 2/3 of the brightest value,
    OFF below 1/3. Values in between don't change the state. Without this, a tail
    light slowly appearing out of fog wobbled around one level and looked like flashing.
    """
    hi = max(scores, default=0.0)
    if hi <= 0:
        return 0
    state, toggles = None, 0
    for s in scores:
        new = True if s >= hi * 2 / 3 else False if s <= hi / 3 else state
        if state is not None and new is not None and new != state:
            toggles += 1
        state = new if new is not None else state
    return toggles


class EmergencyDetector:
    def __init__(self, cfg):
        self.window = cfg["flash_check_seconds"]
        self.min_toggles = cfg["flash_min_toggles"]
        # Police / ambulance light bars use BOTH red and blue. Requiring both stops
        # brake lights (red only) and turn signals (amber) from being mistaken for them.
        self.need_both = cfg.get("require_red_and_blue", True)
        self.custom_classes = set(cfg.get("custom_classes", []))
        self.history = {}        # track_id -> deque of (t, light score)
        self.model = None
        if cfg.get("custom_model"):
            from ultralytics import YOLO
            self.model = YOLO(cfg["custom_model"])

    def update(self, frame, vehicles, t):
        """Returns a list of detections: {"track_id", "method", "confidence", "bbox"}."""
        found = []
        for v in vehicles:
            hist = self.history.setdefault(v.track_id, deque())
            red, blue = light_score(frame, v.bbox)
            hist.append((t, red, blue))
            while hist and t - hist[0][0] > self.window:
                hist.popleft()
            if len(hist) < 4:
                continue
            if self.need_both and (max(h[1] for h in hist) < 0.01 or max(h[2] for h in hist) < 0.01):
                continue         # not both colors seen -> brake light / turn signal, not a light bar
            scores = [r + b for _, r, b in hist]
            lo, hi = min(scores), max(scores)
            if hi < 0.03:        # lights must cover at least 3% of the roof area
                continue
            if lo > 0.3 * hi:    # brightness barely changes -> steady light / noise, not flashing
                continue
            toggles = count_toggles(scores)
            if toggles >= self.min_toggles:
                found.append({"track_id": v.track_id, "method": "flashing lights",
                              "confidence": min(0.5 + 0.1 * toggles, 0.9), "bbox": v.bbox})

        # Forget vehicles that left
        live = {v.track_id for v in vehicles}
        for tid in [k for k in self.history if k not in live]:
            del self.history[tid]

        if self.model is not None:
            res = self.model(frame, conf=0.5, verbose=False)[0]
            for box, c, conf in zip(res.boxes.xyxy.cpu().numpy(), res.boxes.cls.cpu().numpy(),
                                    res.boxes.conf.cpu().numpy()):
                name = res.names[int(c)]
                if name in self.custom_classes:
                    found.append({"track_id": None, "method": f"model: {name}",
                                  "confidence": float(conf), "bbox": tuple(box)})
        return found
