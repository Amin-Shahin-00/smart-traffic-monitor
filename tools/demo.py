"""Start the whole demo with one command:

    python tools/demo.py

It starts:
  1. the dashboard (http://127.0.0.1:5000/officer opens in your browser)
  2. CAM01 = the real foggy-junction video, analysed live by YOLO, with officer live view
  3. CAM02 = the real Nairobi jam video, analysed live by YOLO, with officer live view
     (fast alerts: a RED alert after 20 s, so you can press "View camera" on it)
  4. CAM03 = SIMULATED dangerous driving (speeding, weaving, near miss, crash, wrong way),
     every 150 s, with live view - see tools/simulate_driving.py (3D street video if
     clips/cam03_render.mp4 exists, made by tools/render_cam03.py)
  5. simulated data for the other 3 cameras

Press Ctrl+C in this window to stop everything.

For judges:  python tools/demo.py --tour   opens the browser with the guided demo tour
(12 steps across the three pages; Right arrow / clicker = next). The "Demo tour"
button in the header starts it too.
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


MAX_RESTARTS = 5   # Windows Smart App Control sometimes blocks torch's DLLs at start; a retry usually works


def start(args, logs, mode="w"):
    # Each part writes its messages to logs/<name>.log (useful if something goes wrong)
    name = Path(args[0]).stem + ("_" + args[args.index("--camera") + 1] if "--camera" in args else "")
    log = open(logs / f"{name}.log", mode, encoding="utf-8")
    return {"name": name, "args": args, "restarts": 0,
            "p": subprocess.Popen([PY, "-u", *args], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)}


def main():
    procs = []
    logs = ROOT / "logs"
    logs.mkdir(exist_ok=True)
    try:
        for args in PROCESSES:
            procs.append(start(args, logs))
            time.sleep(2)
        time.sleep(4)
        webbrowser.open("http://127.0.0.1:5000/officer" + ("?tour=1" if "--tour" in sys.argv else ""))
        print("\nDemo running. Officer page: http://127.0.0.1:5000/officer  (Ctrl+C to stop)")
        print(f"Messages from each part are in {logs}\n")
        while True:
            # the dashboard is restarted too, so restarting it never takes the cameras down
            for i, s in enumerate(procs):
                if s["p"].poll() is None or s["restarts"] >= MAX_RESTARTS:
                    continue
                print(f"[demo] '{s['name']}' stopped (exit code {s['p'].returncode}) - restarting "
                      f"({s['restarts'] + 1}/{MAX_RESTARTS}), see logs/{s['name']}.log")
                restarts = s["restarts"] + 1
                procs[i] = start(s["args"], logs, "a")
                procs[i]["restarts"] = restarts
            time.sleep(3)
    except KeyboardInterrupt:
        pass
    finally:
        for s in procs:
            s["p"].terminate()
        print("Demo stopped.")


if __name__ == "__main__":
    main()
