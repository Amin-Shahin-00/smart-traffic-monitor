"""Sends a camera's numbers to the central server - and survives internet cuts.

Two ways to run:
  * "direct" mode  - camera and dashboard on the same computer: write straight
                     into the SQLite database (good for the demo).
  * "server" mode  - camera on a Raspberry Pi / Jetson at the street: POST the
                     numbers to the dashboard server over the internet.

Failure plan: if the internet is down, messages wait in a local buffer
(up to 5000) and are sent as soon as the connection comes back. Nothing
is lost for short outages, and the traffic light keeps working locally.
"""
import base64
import os
import time
from collections import deque

import requests

from . import storage


class Reporter:
    def __init__(self, cfg, mode="direct"):
        self.mode = mode
        self.db = cfg["database"]
        self.snapshot_dir = cfg["snapshot_dir"]
        self.url = cfg["server"]["url"].rstrip("/") + "/api/ingest"
        self.buffer = deque(maxlen=5000)
        self.online = True

    def save_snapshot(self, camera_id, jpg_bytes):
        """Store an (already blurred) alert snapshot and return its file name."""
        os.makedirs(self.snapshot_dir, exist_ok=True)
        name = f"{camera_id}_{int(time.time() * 1000)}.jpg"
        with open(os.path.join(self.snapshot_dir, name), "wb") as f:
            f.write(jpg_bytes)
        return name

    def send(self, kind, payload, snapshot_jpg=None):
        """kind = 'reading', 'alert' or 'incident'."""
        if self.mode == "direct":
            if snapshot_jpg is not None:
                payload["snapshot"] = self.save_snapshot(payload["camera_id"], snapshot_jpg)
            if kind == "alert":
                storage.save_alert(self.db, payload)
            elif kind == "incident":
                storage.save_incident(self.db, payload)
            else:
                storage.save_reading(self.db, payload)
            return True

        msg = {"kind": kind, "payload": payload}
        if snapshot_jpg is not None:
            msg["snapshot_b64"] = base64.b64encode(snapshot_jpg).decode()
        self.buffer.append(msg)
        return self.flush()

    def flush(self):
        """Try to send everything waiting in the buffer, oldest first."""
        while self.buffer:
            try:
                r = requests.post(self.url, json=self.buffer[0], timeout=5,
                                  headers={"X-Api-Key": os.environ.get("INGEST_KEY", "")})
                r.raise_for_status()
            except requests.RequestException:
                if self.online:
                    print(f"[reporter] server unreachable - buffering ({len(self.buffer)} waiting)")
                self.online = False
                return False
            self.buffer.popleft()
            if not self.online:
                print("[reporter] connection back - buffer sent")
                self.online = True
        return True
