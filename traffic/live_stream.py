"""Live camera view for officers (on demand, privacy-safe).

The edge device runs a tiny web server that shows its camera as a live
"MJPEG" stream (a fast series of JPEG pictures - every browser can show it
in a normal <img> tag, no plugins needed).

Privacy rules:
  * Only BLURRED pictures (faces + plates) are streamed, with the AI boxes drawn on.
  * Nothing is recorded - each picture is sent and forgotten.
  * Pictures are only made while somebody is actually watching (viewers > 0),
    so normally the camera is NOT streaming at all.
  * If STREAM_KEY is set in .env, the stream needs ?key=... - officers never see
    this key, because the dashboard relays the stream behind the officer login.
"""
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2

BOUNDARY = "frame"


class LiveStream:
    def __init__(self, port, host="0.0.0.0", max_fps=10, quality=75):
        self.port, self.host = port, host
        self.min_gap = 1.0 / max_fps
        self.quality = quality
        self.key = os.environ.get("STREAM_KEY", "")
        self.viewers = 0
        self._jpg = None
        self._cond = threading.Condition()
        self._server = None

    # ------------------------------------------------------------------
    def update(self, frame_bgr):
        """Give the stream a new (already blurred) picture. Cheap when nobody watches."""
        if self.viewers == 0:
            return
        ok, buf = cv2.imencode(".jpg", frame_bgr, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
        if ok:
            with self._cond:
                self._jpg = buf.tobytes()
                self._cond.notify_all()

    def start(self):
        stream = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):       # keep the console quiet
                pass

            def do_GET(self):
                path, _, query = self.path.partition("?")
                if stream.key and f"key={stream.key}" not in query.split("&"):
                    self.send_error(403, "bad key")
                    return
                if path == "/stream.mjpg":
                    stream._serve_mjpeg(self)
                elif path == "/health":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"ok")
                else:
                    self.send_error(404)

        self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        print(f"[live] officer live view on http://{self.host}:{self.port}/stream.mjpg (only while watched)")
        return self

    def stop(self):
        if self._server:
            self._server.shutdown()

    # ------------------------------------------------------------------
    def _serve_mjpeg(self, handler):
        handler.send_response(200)
        handler.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={BOUNDARY}")
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        with self._cond:
            self.viewers += 1
        last_sent = None
        try:
            while True:
                with self._cond:
                    # wait for a NEW picture (or 5 s, then resend the old one as a keep-alive)
                    self._cond.wait_for(lambda: self._jpg is not None and self._jpg is not last_sent,
                                        timeout=5)
                    jpg = self._jpg
                if jpg is None:
                    continue
                last_sent = jpg
                handler.wfile.write(
                    f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpg)}\r\n\r\n".encode()
                    + jpg + b"\r\n")
                handler.wfile.flush()
                time.sleep(self.min_gap)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass                                  # the officer closed the view
        finally:
            with self._cond:
                self.viewers -= 1
