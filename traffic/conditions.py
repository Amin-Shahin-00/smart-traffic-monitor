"""Night and bad-weather handling.

Two simple measurements tell us a lot about the picture:
  * brightness = average pixel value (0 = black, 255 = white)  -> low = night
  * contrast   = how different the pixels are (std-dev)        -> low = fog / heavy rain

When the picture is dark or foggy we:
  1. enhance it with CLAHE (a local contrast boost) and gamma (brightening), and
  2. lower YOLO's confidence threshold a little so faint cars are not missed.
We also save the condition with every reading so we can later compare
accuracy at day / night / fog in the testing plan.
"""
import cv2
import numpy as np


def ensure_color(frame):
    """Infrared (night-vision) cameras give grey images. YOLO wants 3 channels."""
    if frame.ndim == 2 or frame.shape[2] == 1:
        return cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
    return frame


def haze_level(small_bgr):
    """'Dark channel' haze measure (He et al., 2009 - a well-known dehazing paper).

    In a clear outdoor picture, almost every small patch contains some very dark
    pixel (a shadow, a dark car, a tree trunk). Fog adds a bright grey veil, so
    even the darkest pixel of each patch becomes light. We measure this in the
    UPPER half of the picture (far away = where fog is strongest).
    0 = perfectly clear ... 255 = white-out.
    """
    darkest_color = small_bgr.min(axis=2)                                   # darkest of B,G,R per pixel
    dark_channel = cv2.erode(darkest_color, np.ones((9, 9), np.uint8))      # darkest in each 9x9 patch
    return float(dark_channel[: dark_channel.shape[0] // 2].mean())


def assess(frame, cfg):
    """Measure the frame and return a label: 'day', 'night', 'fog' or 'night+fog'."""
    # Use a small copy - it's much faster and gives the same averages
    small = cv2.resize(frame, (320, 180))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    brightness = float(gray.mean())
    contrast = float(gray.std())
    haze = haze_level(small)

    night = brightness < cfg["night_brightness"]
    # (Plain contrast is NOT enough for fog: in our foggy test clip, dark cars and
    #  tree trunks in front kept the contrast high. The haze level was 90-98 in fog
    #  and 44-48 in clear air.)
    fog = haze > cfg["fog_haze"]
    if night and (fog or contrast < cfg["fog_contrast"]):
        label = "night+fog"
    elif night:
        label = "night"
    elif fog:
        label = "fog"
    else:
        label = "day"
    return {"label": label, "brightness": brightness, "contrast": contrast, "haze": haze,
            "bad": label != "day"}


def enhance(frame, condition):
    """Make a dark or foggy frame easier for YOLO to read."""
    if not condition["bad"]:
        return frame

    # CLAHE works on the lightness channel only, so colors don't get weird
    lab = cv2.cvtColor(frame, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    l = clahe.apply(l)
    out = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)

    if "night" in condition["label"]:
        # Gamma < 1 brightens dark areas more than bright ones (headlights stay readable)
        gamma = 0.6
        table = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)], dtype=np.uint8)
        out = cv2.LUT(out, table)
    return out
