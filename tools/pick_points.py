"""Click on a video frame to get pixel coordinates for config.yaml.

    python tools/pick_points.py --video clips/my_street.mp4

* Left-click to add a point (its coordinates are printed and drawn).
* Press  r  to reset,  q  to quit.

Use it to fill in:
  calibration.image_points  - 4 corners of a road rectangle you measured in meters
                              (order: top-left, top-right, bottom-right, bottom-left)
  congestion.road_polygon   - the outline of the road surface
  congestion.count_line     - 2 points across the road (e.g. on the stop line)
"""
import argparse

import cv2

points = []


def on_click(event, x, y, flags, param):
    if event == cv2.EVENT_LBUTTONDOWN:
        points.append([x, y])
        print(f"point {len(points)}: [{x}, {y}]    all so far: {points}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", required=True)
    ap.add_argument("--second", type=float, default=1.0, help="which moment of the video to show")
    args = ap.parse_args()

    cap = cv2.VideoCapture(int(args.video) if args.video.isdigit() else args.video)
    cap.set(cv2.CAP_PROP_POS_MSEC, args.second * 1000)
    ok, frame = cap.read()
    if not ok:
        raise SystemExit("Could not read a frame from the video.")
    print(f"Frame size: {frame.shape[1]} x {frame.shape[0]} pixels. Click points, q to quit.")

    cv2.namedWindow("pick points")
    cv2.setMouseCallback("pick points", on_click)
    while True:
        view = frame.copy()
        for i, p in enumerate(points):
            cv2.circle(view, tuple(p), 6, (0, 0, 255), -1)
            cv2.putText(view, str(i + 1), (p[0] + 8, p[1] - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
        if len(points) > 1:
            for a, b in zip(points, points[1:] + points[:1]):
                cv2.line(view, tuple(a), tuple(b), (0, 255, 255), 1)
        cv2.imshow("pick points", view)
        key = cv2.waitKey(30) & 0xFF
        if key == ord("q"):
            break
        if key == ord("r"):
            points.clear()
    cv2.destroyAllWindows()
    print(f"\nCopy into config.yaml:  {points}")


if __name__ == "__main__":
    main()
