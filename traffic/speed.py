"""Turn pixel movement into real speed (km/h).

The problem: a car far from the camera moves only a few pixels per second,
while a car close to the camera moves many pixels - even at the same speed.

The fix (called a "homography" or "bird's-eye view"):
  We mark 4 points on the road in the image and tell the program where those
  points are in real life (in meters). OpenCV then computes a formula that
  maps ANY pixel on the road to real-world meters. Speed is then simply:

        speed = distance in meters / time in seconds  * 3.6   (-> km/h)
"""
import cv2
import numpy as np


class SpeedEstimator:
    def __init__(self, calibration_cfg):
        img_pts = calibration_cfg.get("image_points")
        world_pts = calibration_cfg.get("world_points")
        self.meters_per_pixel = calibration_cfg.get("meters_per_pixel", 0.05)

        if img_pts and world_pts and len(img_pts) == 4 and len(world_pts) == 4:
            # 3x3 matrix that converts image pixels -> road meters
            self.matrix = cv2.getPerspectiveTransform(
                np.float32(img_pts), np.float32(world_pts)
            )
        else:
            self.matrix = None  # fall back to the simple meters_per_pixel rule

    def to_meters(self, x, y):
        """Convert one image point (pixels) into road coordinates (meters)."""
        if self.matrix is None:
            return x * self.meters_per_pixel, y * self.meters_per_pixel
        point = np.array([[[x, y]]], dtype=np.float32)
        mx, my = cv2.perspectiveTransform(point, self.matrix)[0][0]
        return float(mx), float(my)

    @staticmethod
    def speed_from_history(history, window_s=1.0, min_dt=0.3):
        """Compute speed from a list of (time, x_meters, y_meters) points.

        We compare the newest position with the position about `window_s`
        seconds ago. Using a 1-second window (instead of frame-to-frame)
        hides the small jitter of the detection boxes.
        Returns km/h, or None if we don't have enough history yet.
        """
        if len(history) < 2:
            return None
        t_now, x_now, y_now = history[-1]
        # Oldest point that is still inside the time window
        old = history[0]
        for point in history:
            if t_now - point[0] <= window_s:
                old = point
                break
        dt = t_now - old[0]
        if dt < min_dt:
            return None
        distance = ((x_now - old[1]) ** 2 + (y_now - old[2]) ** 2) ** 0.5
        return distance / dt * 3.6  # m/s -> km/h
