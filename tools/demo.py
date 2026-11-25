"""Start the whole demo with one command:

    python tools/demo.py

It starts:
  1. the dashboard (http://127.0.0.1:5000/officer opens in your browser)
  2. CAM01 = the real foggy-junction video, analysed live by YOLO, with officer live view
  3. CAM02 = the real Nairobi jam video, analysed live by YOLO, with officer live view
     (fast alerts: a RED alert after 20 s, so you can press "View camera" on it)
  4. CAM03 = SIMULATED dangerous driving (speeding, weaving, near miss, crash, wrong way),
     every 150 s, with live view - see tools/simulate_driving.py
  5. simulated data for the other 3 cameras

Press Ctrl+C in this window to stop everything.
"""
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable

PROCESSES = [
    ["dashboard/app.py"],
    ["run_camera.py", "--video", "clips/poland_morning.ogv", "--camera", "CAM01",
     "--site", "sites/poland_morning.yaml", "--loop", "--realtime", "--stream-port", "8081"],
    ["run_camera.py", "--video", "clips/nairobi_rush.webm", "--camera", "CAM02",
     "--site", "sites/nairobi_rush.yaml", "--loop", "--realtime", "--stream-port", "8082",
     "--fast-alerts"],
    ["tools/simulate_driving.py", "--camera", "CAM03", "--stream-port", "8083"],
    ["tools/simulate_cameras.py", "--live", "--skip", "CAM01,CAM02,CAM03"],
]


def main():
    procs = []
    logs = ROOT / "logs"
    logs.mkdir(exist_ok=True)
    try:
        for args in PROCESSES:
            # Each part writes its messages to logs/<name>.log (useful if something goes wrong)
            name = Path(args[0]).stem + ("_" + args[args.index("--camera") + 1] if "--camera" in args else "")
            log = open(logs / f"{name}.log", "w", encoding="utf-8")
            procs.append((name, subprocess.Popen([PY, "-u", *args], cwd=ROOT, stdout=log,
                                                 stderr=subprocess.STDOUT)))
            time.sleep(2)
        time.sleep(4)
        webbrowser.open("http://127.0.0.1:5000/officer")
        print("\nDemo running. Officer page: http://127.0.0.1:5000/officer  (Ctrl+C to stop)")
        print(f"Messages from each part are in {logs}\n")
        while True:
            for name, p in procs:
                if p.poll() is not None and not getattr(p, "reported", False):
                    p.reported = True
                    print(f"[demo] '{name}' stopped (exit code {p.returncode}) - see logs/{name}.log")
            if procs[0][1].poll() is not None:     # without the dashboard there's no demo
                break
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for _, p in procs:
            p.terminate()
        print("Demo stopped.")


if __name__ == "__main__":
    main()
