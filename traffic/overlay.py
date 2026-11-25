"""Drawing on video frames: boxes, speeds, warnings, the status banner, and the
picture attached to an incident alert.

Always draw on an ALREADY BLURRED copy of the frame (traffic/privacy.py).
"""
from datetime import datetime

import cv2
import numpy as np

from . import privacy
from .behavior import KINDS
from .congestion import GREEN, RED, YELLOW

COLORS = {GREEN: (0, 200, 0), YELLOW: (0, 220, 255), RED: (0, 0, 255)}   # OpenCV uses B,G,R
SEVERITY_COLORS = {"high": (0, 0, 255), "medium": (0, 140, 255), "low": (0, 215, 255)}
LINK_COLORS = {"crash": (0, 0, 255), "near_miss": (0, 200, 255)}


def label(img, text, org, color, scale=0.5, thickness=1):
    """Text with a dark outline, readable on any background."""
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thickness + 2, cv2.LINE_AA)
    cv2.putText(img, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thickness, cv2.LINE_AA)


def _center(bbox):
    return int((bbox[0] + bbox[2]) / 2), int((bbox[1] + bbox[3]) / 2)


def draw_vehicles(img, vehicles, behavior=None, t=None):
    """Every vehicle: a box and '#id type speed'. A vehicle with a warning gets a thick
    orange/red box, the warning words under it, and the path it just drove."""
    for v in vehicles:
        x1, y1, x2, y2 = (int(c) for c in v.bbox)
        flags = behavior.active_flags(v.track_id, t) if behavior else []
        if flags:
            col, thick = SEVERITY_COLORS[flags[0][1]], 3
            trail = np.array(list(v.pixel_trail)[-90:], np.int32)
            if len(trail) > 1:
                cv2.polylines(img, [trail], False, col, 2, cv2.LINE_AA)
        else:
            col, thick = ((0, 0, 255) if v.stopped_since is not None else (0, 255, 0)), 2
        cv2.rectangle(img, (x1, y1), (x2, y2), col, thick)
        spd = "-" if v.speed_kmh is None else f"{v.speed_kmh:.0f}km/h"
        label(img, f"#{v.track_id} {v.cls_name} {spd}", (x1, y1 - 5), col)
        if flags:
            label(img, " ".join(KINDS[k][0] for k, _ in flags), (x1, y2 + 17), col, 0.55, 2)
    if behavior:
        where = {v.track_id: v.bbox for v in vehicles}
        for a, b, kind in behavior.active_links(t):
            if a in where and b in where:
                cv2.line(img, _center(where[a]), _center(where[b]), LINK_COLORS[kind], 2, cv2.LINE_AA)


def draw_overlay(img, result, status, values, cause, cfg, mode, emergencies, behavior=None, t=None):
    """Road area, count line, vehicles with speeds + warnings, and the status banner."""
    cv2.polylines(img, [np.array(cfg["congestion"]["road_polygon"], np.int32)], True, (255, 255, 0), 2)
    line = cfg["congestion"].get("count_line")
    if line:
        cv2.line(img, tuple(line[0]), tuple(line[1]), (255, 0, 255), 2)
    draw_vehicles(img, result["vehicles"], behavior, t)
    for e in emergencies:
        x1, y1, x2, y2 = (int(c) for c in e["bbox"])
        cv2.rectangle(img, (x1, y1), (x2, y2), (255, 0, 255), 3)
        cv2.putText(img, "EMERGENCY", (x1, y2 + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 255), 2)

    cv2.rectangle(img, (0, 0), (img.shape[1], 70), (30, 30, 30), -1)
    cv2.circle(img, (35, 35), 22, COLORS[status], -1)
    spd = values["avg_speed"]
    limit = f"  limit {behavior.cfg['speed_limit_kmh']}" if behavior else ""
    text = (f"{status}  occ {values['occupancy']:.0f}%  speed {'-' if spd is None else f'{spd:.0f}'} km/h{limit}  "
            f"on road {values['n_vehicles']}  counted {result['total_count']}  light {mode}")
    cv2.putText(img, text, (70, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    if cause and status != GREEN:
        cv2.putText(img, f"cause: {cause['label']}", (70, 58), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                    (200, 200, 255), 1)
    return img


def incident_snapshot(frame, result, incident, priv, max_width=640, zoom=True, note=None):
    """The picture sent with an incident: the blurred scene, the vehicles involved
    highlighted with the path they drove, and a zoomed view of them in the corner."""
    safe = privacy.anonymize(frame, result["vehicle_boxes"], result["persons"],
                             priv.get("blur_faces", True), priv.get("blur_plates", True))
    clean = safe.copy()                       # blurred but not drawn on: used for the zoom
    col = SEVERITY_COLORS[incident["severity"]]
    boxes = []
    for n, tr in enumerate(incident["tracks"]):
        x1, y1, x2, y2 = (int(c) for c in tr.bbox)
        trail = np.array(list(tr.pixel_trail)[-90:], np.int32)
        if len(trail) > 1:
            cv2.polylines(safe, [trail], False, col, 3, cv2.LINE_AA)
        cv2.rectangle(safe, (x1, y1), (x2, y2), col, 3)
        spd = "" if tr.speed_kmh is None else f" {tr.speed_kmh:.0f}km/h"
        # 1st vehicle: label above its box, 2nd: below (two crashed cars' labels would overlap)
        org = (x1, max(14, y1 - 6)) if n == 0 else (x1, min(safe.shape[0] - 4, y2 + 20))
        label(safe, f"#{tr.track_id}{spd}", org, col, 0.6, 2)
        boxes.append((x1, y1, x2, y2))

    crop = None
    if zoom and boxes:
        # Cut out the vehicles (from the full-size, already blurred picture) with some margin
        X1, Y1 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        X2, Y2 = max(b[2] for b in boxes), max(b[3] for b in boxes)
        mx, my = int(0.25 * (X2 - X1)) + 10, int(0.25 * (Y2 - Y1)) + 10
        h, w = clean.shape[:2]
        cx, cy = max(0, X1 - mx), max(0, Y1 - my)
        crop = clean[cy:min(h, Y2 + my), cx:min(w, X2 + mx)].copy()
        for x1, y1, x2, y2 in boxes:          # thin outline only, so the vehicle itself stays visible
            cv2.rectangle(crop, (x1 - cx, y1 - cy), (x2 - cx, y2 - cy), col, 1)

    out = privacy.limit_resolution(safe, max_width)
    h, w = out.shape[:2]
    cv2.rectangle(out, (0, 0), (w, 28), (30, 30, 30), -1)
    title = f"{incident['label'].upper()}  {datetime.now():%H:%M:%S}" + (f"  {note}" if note else "")
    label(out, title, (8, 20), col, 0.55, 1)
    if crop is not None and crop.size:
        ih = int(h * 0.42)
        iw = int(crop.shape[1] * ih / crop.shape[0])
        if iw > w * 0.45:
            iw = int(w * 0.45)
            ih = int(crop.shape[0] * iw / crop.shape[1])
        if iw > 10 and ih > 10:
            inset = cv2.resize(crop, (iw, ih), interpolation=cv2.INTER_AREA)
            y0, x0 = 34, w - iw - 6
            out[y0:y0 + ih, x0:x0 + iw] = inset
            cv2.rectangle(out, (x0 - 1, y0 - 1), (x0 + iw, y0 + ih), col, 2)
            label(out, "ZOOM", (x0 + 4, y0 + 16), (255, 255, 255), 0.45, 1)
    return out
