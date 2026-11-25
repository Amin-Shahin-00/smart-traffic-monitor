"""Send per-vehicle incidents (from traffic/behavior.py) to the police.

Every incident goes to the officer dashboard (list + pop-up). Serious ones
(by default: crash, wrong-way, weaving, dangerous speeding, very close near miss)
also go to Telegram RIGHT AWAY, with a picture: the blurred scene, the vehicle
highlighted with the path it drove, and a zoomed view of it.

At most `max_telegram_per_minute` messages per camera, so a busy road can never
flood the officer's phone. Plates and faces stay blurred (privacy rules).
"""
import time
from collections import deque
from datetime import datetime

import cv2

from .behavior import DEFAULTS, SEVERITY, direction_text, velocity, vehicle_color
from .overlay import incident_snapshot

TITLES = {
    "crash": "💥 POSSIBLE CRASH - please send help",
    "wrong_way": "⛔ WRONG-WAY DRIVER",
    "weaving": "⚠️ DANGEROUS DRIVING - vehicle weaving",
    "near_miss": "⚠️ NEAR MISS - collision risk",
    "speeding": "🏎 SPEEDING",
    "harsh_brake": "🛑 HARSH BRAKING",
}


def describe_vehicle(track, frame=None, direction_names=None):
    """e.g. 'white car #14, 72 km/h, toward the camera' - what an officer needs to spot it."""
    color = vehicle_color(frame, track.bbox) if frame is not None else None
    parts = [f"{color + ' ' if color else ''}{track.cls_name} #{track.track_id}"]
    if track.speed_kmh is not None:
        parts.append(f"{track.speed_kmh:.0f} km/h")
    heading = direction_text(velocity(track), direction_names)
    if heading:
        parts.append(heading)
    return ", ".join(parts)


def build_incident_message(incident, camera, vehicles, live_url=None, when=None, note=None):
    """The text the officer reads on their phone."""
    lines = [TITLES[incident["kind"]]]
    if note:
        lines.append(note)
    lines.append(f"📍 {camera['name']} ({camera['id']})")
    lines += [f"🚗 {v}" for v in vehicles]
    lines.append(f"🔎 {incident['details']}")
    lines.append(f"🕒 {datetime.fromtimestamp(when or time.time()):%H:%M:%S} · "
                 f"confidence {incident['confidence']:.0%}")
    lines.append(f"🗺 https://maps.google.com/?q={camera['lat']},{camera['lon']}")
    if live_url:
        lines.append(f"📹 Live view: {live_url}")
    return "\n".join(lines)


class IncidentNotifier:
    def __init__(self, cfg, camera, reporter, telegram=None, live_url=None, note=None):
        b = {**DEFAULTS, **cfg.get("behavior", {})}
        self.priv = cfg["privacy"]
        self.min_rank = SEVERITY.get(b["telegram_min_severity"], 1)
        self.max_per_min = b["max_telegram_per_minute"]
        self.direction_names = b.get("direction_names") or {}
        self.camera, self.reporter, self.telegram = camera, reporter, telegram
        self.live_url, self.note = live_url, note
        self.sent_times = deque()

    def _telegram_allowed(self, severity):
        if self.telegram is None or SEVERITY[severity] < self.min_rank:
            return False                       # minor events: dashboard only
        now = time.time()
        while self.sent_times and now - self.sent_times[0] > 60:
            self.sent_times.popleft()
        if len(self.sent_times) >= self.max_per_min:
            print("[incident] Telegram limit reached this minute - shown on the dashboard only")
            return False
        self.sent_times.append(now)
        return True

    def handle(self, incident, frame, result):
        """frame = the ORIGINAL frame (the snapshot is blurred before anything is drawn)."""
        cam = self.camera
        vehicles = [describe_vehicle(tr, frame, self.direction_names) for tr in incident["tracks"]]
        text = build_incident_message(incident, cam, vehicles, self.live_url, note=self.note)
        img = incident_snapshot(frame, result, incident, self.priv, self.priv.get("snapshot_max_width", 640),
                                zoom=self.priv.get("incident_zoom", True), note=self.note)
        jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
        sent = False
        if self._telegram_allowed(incident["severity"]):
            sent = self.telegram.send(text, jpg, cam["lat"], cam["lon"])
        print(f"[incident] {cam['id']} {incident['severity'].upper()} {incident['label']}: {incident['details']}")
        self.reporter.send("incident", {
            "camera_id": cam["id"], "ts": time.time(), "kind": incident["kind"],
            "severity": incident["severity"], "label": incident["label"],
            "track_ids": ",".join(str(i) for i in incident["track_ids"]),
            "vehicle": "; ".join(vehicles), "speed_kmh": incident.get("speed_kmh"),
            "confidence": incident.get("confidence"), "details": incident["details"],
            "message": text, "sent_ok": sent}, snapshot_jpg=jpg)
        return text
