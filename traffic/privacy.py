"""Privacy protection: blur faces and license plates.

Our privacy rules:
  * Video is processed ON the device and never recorded (save_video: false).
  * Only NUMBERS leave the device: counts, speeds, occupancy, status.
  * The only image ever sent is the alert snapshot, and it is blurred
    FIRST. Snapshots are deleted automatically after 24 hours.

How we blur:
  * Faces  - YOLO already finds people. We blur the top part of every
             person box (where the head is). An OpenCV face detector is
             also used for close-up faces (e.g. a driver through the windshield).
  * Plates - plates are almost always in the lower-middle of a vehicle,
             so we blur that area of every vehicle box. (A trained plate
             detector would be more precise - listed as future work.)
"""
import cv2

_face_detector = None


def _faces():
    """Load OpenCV's built-in face detector once (ships with opencv-python 4.x).
    Returns None if this OpenCV version doesn't have it (OpenCV 5 removed it) -
    the head-area blur from the person boxes still protects faces."""
    global _face_detector
    if _face_detector is None:
        if not hasattr(cv2, "CascadeClassifier"):
            _face_detector = False
        else:
            path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            _face_detector = cv2.CascadeClassifier(path)
    return _face_detector or None


def _blur_region(img, x1, y1, x2, y2):
    h, w = img.shape[:2]
    x1, y1 = max(0, int(x1)), max(0, int(y1))
    x2, y2 = min(w, int(x2)), min(h, int(y2))
    if x2 - x1 < 2 or y2 - y1 < 2:
        return
    roi = img[y1:y2, x1:x2]
    # Pixelate (shrink to ~12 blocks, enlarge again) then smooth the blocks.
    # Unreadable at any size, and fast even on 4K video (a giant blur kernel was very slow).
    w, h = x2 - x1, y2 - y1
    tiny = cv2.resize(roi, (max(1, min(12, w // 4)), max(1, min(12, h // 4))), interpolation=cv2.INTER_AREA)
    img[y1:y2, x1:x2] = cv2.GaussianBlur(cv2.resize(tiny, (w, h), interpolation=cv2.INTER_LINEAR), (9, 9), 0)


def anonymize(frame, vehicle_boxes, person_boxes, blur_faces=True, blur_plates=True):
    """Return a COPY of the frame with faces and plates blurred."""
    out = frame.copy()
    if blur_faces:
        for x1, y1, x2, y2 in person_boxes:
            _blur_region(out, x1, y1, x2, y1 + 0.3 * (y2 - y1))   # head = top 30%
        detector = _faces()
        if detector is not None:
            gray = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)
            for (x, y, w, h) in detector.detectMultiScale(gray, 1.1, 5, minSize=(20, 20)):
                _blur_region(out, x, y, x + w, y + h)
    if blur_plates:
        for x1, y1, x2, y2 in vehicle_boxes:
            w, h = x2 - x1, y2 - y1
            # plate zone: middle 80% of the width, lower 65% of the height.
            # (A narrower zone missed a plate in our test clip: seen from a low
            #  angle, the plate sits almost halfway up the vehicle's box.)
            _blur_region(out, x1 + 0.1 * w, y1 + 0.35 * h, x2 - 0.1 * w, y2)
    return out


def limit_resolution(img, max_width=640):
    """Second privacy layer for snapshots: shrink the picture.

    Blurring only protects vehicles and people that YOLO found. In a small picture
    (640 px wide) plates and faces are only a few pixels big and can't be read,
    even on a vehicle YOLO missed - but the officer still sees the scene clearly.
    """
    h, w = img.shape[:2]
    if w <= max_width:
        return img
    return cv2.resize(img, (max_width, int(h * max_width / w)), interpolation=cv2.INTER_AREA)
