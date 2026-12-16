"""Web dashboard (Flask) - three pages served by one small server.

    /officer  - live map of all cameras (green/yellow/red), active problems with
                how long they have lasted, alert history with snapshots,
                and tomorrow's predicted hot-spots (where to place officers).
    /public   - for drivers: which roads are free + suggested alternative route.
    /stats    - daily and weekly reports: worst roads, peak times, causes.

Run:   python dashboard/app.py      then open http://127.0.0.1:5000

Optional protection: set OFFICER_PASSWORD in .env and the officer page,
alerts and snapshots will ask for a password (user name: officer).
"""
import base64
import json
import os
import sys
import time
from datetime import date, timedelta
from functools import wraps
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
from flask import Flask, Response, jsonify, redirect, render_template, request, send_from_directory

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # so "import traffic" works
from traffic import storage                                        # noqa: E402
from traffic.config import load_config                             # noqa: E402
from traffic.congestion import LEVEL                               # noqa: E402
from traffic.predictor import local_times                          # noqa: E402
from traffic.officers import DEMO_OFFICERS, RANK_SHORT, avatar_svg  # noqa: E402
from traffic.routing import segment_coords, suggest_route          # noqa: E402

cfg = load_config()
SHAPES = Path(__file__).resolve().parent.parent / "road_shapes.json"   # street paths, tools/fetch_road_shapes.py
if SHAPES.exists():
    _net = cfg["road_network"]
    _net["shapes"] = json.loads(SHAPES.read_text(encoding="utf-8"))
    for _e in _net["edges"]:    # real road length instead of the straight-line guess in config.yaml
        _e["km"] = _net["shapes"].get(f"{_e['from']}-{_e['to']}", {}).get("km", _e["km"])
DB = cfg["database"]
SNAPS = cfg["snapshot_dir"]
MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "jam_predictor.joblib"
OFFLINE_AFTER_S = 60          # no data for 60 s -> camera shown as OFFLINE (grey)
OFFICER_PHOTOS = Path(DB).parent / "officer_photos"   # uploaded officer photos (data/ is never published)
MAX_PHOTO_BYTES = 3 * 1024 * 1024
storage.seed_officers(DB, DEMO_OFFICERS)              # first start: fictional demo roster
app = Flask(__name__)
VENDOR = Path(__file__).resolve().parent / "static" / "vendor"
CDN = {"leaflet.js": "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js",
       "leaflet.css": "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css",
       "chart.umd.min.js": "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"}


@app.context_processor
def web_libraries():
    """Use the downloaded copy of a library if it exists (works offline), else the internet copy."""
    def lib(name):
        return f"/static/vendor/{name}" if (VENDOR / name).exists() else CDN[name]
    # Google base map needs a Map Tiles API key (.env GOOGLE_MAPS_API_KEY); without it the map uses OpenStreetMap
    return {"lib": lib, "google_maps_key": os.environ.get("GOOGLE_MAPS_API_KEY", "")}


# ---------------------------------------------------------------- security
def is_officer():
    password = os.environ.get("OFFICER_PASSWORD")
    auth = request.authorization
    return not password or bool(auth and auth.username == "officer" and auth.password == password)


def login_required():
    return Response("Officer login required", 401,
                    {"WWW-Authenticate": 'Basic realm="Traffic officers"'})


def officer_only(view):
    """Ask for a password if OFFICER_PASSWORD is set (basic protection for the demo)."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not is_officer():
            return login_required()
        return view(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------- pages
@app.route("/")
def index():
    return redirect("/public")


@app.route("/officer")
@officer_only
def officer_page():
    return render_template("officer.html", page="officer")


@app.route("/public")
def public_page():
    nodes = cfg["road_network"]["nodes"]
    return render_template("public.html", page="public", nodes=nodes)


@app.route("/media/traffic_light_demo.mp4")
def traffic_light_video():
    """Fixed vs smart traffic light video, shown in the demo tour (made by tools/make_traffic_light_video.py)."""
    return send_from_directory(Path(__file__).resolve().parent.parent / "results", "traffic_light_demo.mp4")


@app.route("/stats")
def stats_page():
    return render_template("stats.html", page="stats")


# ---------------------------------------------------------------- data API
def camera_statuses():
    """Config cameras + their latest state from the database."""
    states = {s["camera_id"]: s for s in storage.latest_states(DB)}
    now = time.time()
    # risky-driving events per camera in the last hour (near misses, speeding, ...)
    risky = {}
    for i in storage.recent_incidents(DB, 10000, since_ts=now - 3600):
        risky[i["camera_id"]] = risky.get(i["camera_id"], 0) + 1
    out = []
    for cam in cfg["cameras"]:
        s = states.get(cam["id"], {})
        status = s.get("status")
        offline = not s or now - (s.get("ts") or 0) > OFFLINE_AFTER_S
        if offline:
            status = "OFFLINE"
        problem = s.get("problem_since")
        cam = {k: v for k, v in cam.items() if k != "stream_url"}   # never send stream addresses to browsers
        live = (lambda key: None) if offline else s.get     # an offline camera's last numbers are stale
        out.append({**cam, "status": status, "vehicles": live("vehicles"),
                    "has_live": bool(stream_source(cam["id"], s)) and status != "OFFLINE",
                    "avg_speed": live("avg_speed"), "occupancy": live("occupancy"),
                    "cause": live("cause"), "condition": live("condition"),
                    "emergency": bool(live("emergency")), "light_mode": live("light_mode"),
                    "updated": s.get("ts"),
                    "problem_duration_s": (now - problem) if (problem and status in ("YELLOW", "RED"))
                    else None,
                    # every vehicle on the road right now (id, type, color, speed, warnings)
                    "tracked": [] if offline or not s.get("tracked_json") else json.loads(s["tracked_json"]),
                    "max_speed": None if offline else s.get("max_speed"),
                    "speed_limit": s.get("speed_limit"),
                    "incidents_1h": risky.get(cam["id"], 0)})
    return out


@app.route("/api/cameras")
def api_cameras():
    data = camera_statuses()
    # The public doesn't need the cause / emergency / live-view details
    if request.args.get("public"):
        keep = ("id", "name", "lat", "lon", "status", "avg_speed")
        return jsonify([{k: c[k] for k in keep} for c in data])
    if not is_officer():
        return login_required()
    return jsonify(data)


# ---------------------------------------------------------------- officers on duty
def _officer_json(o, names):
    photo_v = o["photo"] or "drawn"     # changes when a photo is uploaded, so browsers reload it
    return {"id": o["id"], "name": o["name"], "name_ar": o["name_ar"], "rank": o["rank"],
            "rank_short": RANK_SHORT.get(o["rank"], ""), "badge": o["badge"], "unit": o["unit"],
            "call_sign": o["call_sign"], "vehicle": o["vehicle"], "shift": o["shift"],
            "lat": o["lat"], "lon": o["lon"], "has_photo": bool(o["photo"]),
            "photo_url": f"/api/officers/{o['id']}/photo?v={photo_v}",
            "assignment": None if not o["camera_id"] else {
                "camera_id": o["camera_id"], "camera_name": names.get(o["camera_id"], o["camera_id"]),
                "note": o["note"], "since": o["assigned_ts"]}}


@app.route("/api/officers")
@officer_only
def api_officers():
    names = {c["id"]: c["name"] for c in cfg["cameras"]}
    return jsonify([_officer_json(o, names) for o in storage.list_officers(DB)])


@app.route("/api/officers/<int:officer_id>/assign", methods=["POST"])
@officer_only
def api_assign_officer(officer_id):
    body = request.get_json(silent=True)      # JSON only: a plain cross-site form can't send this
    if not isinstance(body, dict):
        return jsonify({"error": "send JSON"}), 400
    camera_id = body.get("camera_id")
    if camera_id not in {c["id"] for c in cfg["cameras"]}:
        return jsonify({"error": "unknown camera"}), 400
    note = str(body.get("note") or "").strip()[:200]
    if not storage.assign_officer(DB, officer_id, camera_id, note, time.time()):
        return jsonify({"error": "unknown officer"}), 404
    return jsonify({"ok": True})


@app.route("/api/officers/<int:officer_id>/clear", methods=["POST"])
@officer_only
def api_clear_officer(officer_id):
    if not request.is_json:
        return jsonify({"error": "send JSON"}), 400
    return jsonify({"ok": storage.clear_officer(DB, officer_id, time.time())})


@app.route("/api/officers/<int:officer_id>/photo")
@officer_only
def api_officer_photo(officer_id):
    o = storage.get_officer(DB, officer_id)
    if not o:
        return Response(status=404)
    if o["photo"] and (OFFICER_PHOTOS / o["photo"]).is_file():
        return send_from_directory(OFFICER_PHOTOS, o["photo"])
    return Response(avatar_svg(o), mimetype="image/svg+xml")


@app.route("/api/officers/<int:officer_id>/photo", methods=["POST"])
@officer_only
def api_upload_officer_photo(officer_id):
    """Real photo for an officer: decoded and re-encoded as a small square JPEG (never stored as sent)."""
    if not storage.get_officer(DB, officer_id):
        return jsonify({"error": "unknown officer"}), 404
    if (request.content_length or 0) > MAX_PHOTO_BYTES:
        return jsonify({"error": "photo too big (max 3 MB)"}), 413
    f = request.files.get("photo")
    data = f.read(MAX_PHOTO_BYTES + 1) if f else b""
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if img is None or len(data) > MAX_PHOTO_BYTES:
        return jsonify({"error": "not a JPEG/PNG photo, or too big"}), 400
    h, w = img.shape[:2]
    side = min(h, w)                                          # centre square crop, then 320 px
    img = img[(h - side) // 2:(h - side) // 2 + side, (w - side) // 2:(w - side) // 2 + side]
    img = cv2.resize(img, (320, 320), interpolation=cv2.INTER_AREA)
    OFFICER_PHOTOS.mkdir(parents=True, exist_ok=True)
    name = f"officer_{officer_id}_{int(time.time())}.jpg"
    cv2.imwrite(str(OFFICER_PHOTOS / name), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
    storage.set_officer_photo(DB, officer_id, name)
    return jsonify({"ok": True})


# ---------------------------------------------------------------- live camera view
def stream_source(camera_id, state=None):
    """Where the camera's live stream is: reported by the camera itself, or fixed in config.yaml."""
    if state is None:
        state = next((s for s in storage.latest_states(DB) if s["camera_id"] == camera_id), {})
    cam = next((c for c in cfg["cameras"] if c["id"] == camera_id), {})
    return state.get("stream_url") or cam.get("stream_url")


@app.route("/live/<camera_id>")
@officer_only
def live(camera_id):
    """Relay the camera's live stream to a logged-in officer.

    The browser only ever talks to this server (behind the officer password).
    The edge device's address and STREAM_KEY stay secret.
    """
    import requests
    url = stream_source(camera_id)
    if not url:
        return Response("No live video for this camera", 404)
    key = os.environ.get("STREAM_KEY")
    if key:
        url += ("&" if "?" in url else "?") + f"key={key}"
    try:
        upstream = requests.get(url, stream=True, timeout=(3, 30))
        upstream.raise_for_status()
    except requests.RequestException:
        return Response("Camera live view is not reachable right now", 503)

    def relay():
        try:
            for chunk in upstream.iter_content(chunk_size=16384):
                yield chunk
        finally:
            upstream.close()       # officer closed the view -> the camera stops streaming

    return Response(relay(), content_type=upstream.headers.get("Content-Type"),
                    headers={"Cache-Control": "no-store"})


@app.route("/api/alerts")
@officer_only
def api_alerts():
    return jsonify(storage.recent_alerts(DB, request.args.get("limit", 50, type=int)))


@app.route("/api/incidents")
@officer_only
def api_incidents():
    """Per-vehicle events: crash, near miss, weaving, wrong way, speeding, harsh braking."""
    return jsonify(storage.recent_incidents(DB, request.args.get("limit", 50, type=int)))


@app.route("/snapshots/<path:name>")
@officer_only
def snapshot(name):
    return send_from_directory(SNAPS, name)


@app.route("/api/network")
def api_network():
    statuses = {c["id"]: c["status"] for c in camera_statuses()}
    net = cfg["road_network"]
    edges = [{**e, "status": statuses.get(e["camera"]),
              "coords": segment_coords(net, e["from"], e["to"])}
             for e in net["edges"]]
    return jsonify({"nodes": net["nodes"], "edges": edges})


@app.route("/api/route")
def api_route():
    statuses = {c["id"]: c["status"] for c in camera_statuses()}
    return jsonify(suggest_route(cfg["road_network"], statuses,
                                 request.args.get("from", "A"), request.args.get("to", "C")))


def rounded(x, digits=1):
    """None instead of NaN (a camera that saw no vehicles has no speed) - NaN is not valid JSON."""
    return None if pd.isna(x) else round(float(x), digits)


@app.route("/api/stats")
def api_stats():
    """Daily or weekly report computed from the stored readings."""
    period = request.args.get("period", "day")
    days = 7 if period == "week" else 1
    rows = storage.readings_since(DB, time.time() - days * 86400)
    if not rows:
        return jsonify({"empty": True})
    df = pd.DataFrame(rows)
    df = df[df["status"].isin(LEVEL)]
    df["time"] = local_times(df["ts"])     # local clock, not UTC
    df["hour"] = df["time"].dt.hour
    df["weekday"] = df["time"].dt.weekday
    df["level"] = df["status"].map(LEVEL)
    df = df.sort_values(["camera_id", "ts"])
    # Seconds each reading "covers" = gap to the next reading (capped at 10 min)
    df["dt"] = df.groupby("camera_id")["ts"].diff(-1).abs().fillna(5).clip(upper=600)

    names = {c["id"]: c["name"] for c in cfg["cameras"]}
    worst = []
    for cam_id, g in df.groupby("camera_id"):
        worst.append({"camera_id": cam_id, "name": names.get(cam_id, cam_id),
                      "red_minutes": round(g.loc[g.status == "RED", "dt"].sum() / 60, 1),
                      "yellow_minutes": round(g.loc[g.status == "YELLOW", "dt"].sum() / 60, 1),
                      "avg_speed": rounded(g["avg_speed"].mean()),
                      "avg_occupancy": rounded(g["occupancy"].mean())})
    worst.sort(key=lambda w: -w["red_minutes"])

    by_hour = df.groupby("hour").agg(occupancy=("occupancy", "mean"), level=("level", "mean"))
    hourly = [{"hour": int(h), "occupancy": rounded(r.occupancy) or 0,
               "level": round(float(r.level), 2)} for h, r in by_hour.iterrows()]
    peaks = sorted(hourly, key=lambda h: -h["occupancy"])[:3]

    result = {"period": period, "worst_roads": worst, "hourly": hourly,
              "peak_hours": [p["hour"] for p in peaks], "readings": len(df)}

    if period == "week":
        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        heat = df.groupby(["weekday", "hour"])["level"].mean().reset_index()
        result["heatmap"] = [{"day": day_names[int(r.weekday)], "weekday": int(r.weekday),
                              "hour": int(r.hour), "level": round(float(r.level), 2)}
                             for r in heat.itertuples()]
        daily = df.groupby(df["time"].dt.date).apply(
            lambda g: g.loc[g.status == "RED", "dt"].sum() / 60)
        result["daily_red_minutes"] = [{"date": str(d), "minutes": round(float(m), 1)}
                                       for d, m in daily.items()]

    alerts = [a for a in storage.recent_alerts(DB, 1000) if a["ts"] >= time.time() - days * 86400]
    opened = [a for a in alerts if a["type"] == "ALERT"]
    causes = {}
    for a in opened:
        causes[a["cause"] or "unknown"] = causes.get(a["cause"] or "unknown", 0) + 1
    durations = [a["resolved_ts"] - a["ts"] + (a["duration_s"] or 0)
                 for a in opened if a["resolved_ts"]]
    result["alerts"] = {"count": len(opened), "by_cause": causes,
                        "avg_minutes_to_clear": round(sum(durations) / len(durations) / 60, 1)
                        if durations else None}
    result["safety"] = road_safety(time.time() - days * 86400, names)
    return jsonify(result)


def road_safety(since_ts, names):
    """Risky-driving events per road. Near misses happen far more often than crashes and in
    the same places, so the roads at the top are where crashes are most likely to happen."""
    rows = {}
    for i in storage.recent_incidents(DB, 100000, since_ts=since_ts):
        r = rows.setdefault(i["camera_id"], {"camera_id": i["camera_id"],
                                             "name": names.get(i["camera_id"], i["camera_id"]),
                                             "total": 0, "police_alerts": 0})
        r[i["kind"]] = r.get(i["kind"], 0) + 1
        r["total"] += 1
        r["police_alerts"] += i["severity"] in ("medium", "high")
    # rank: crashes first, then near misses, then everything else
    return sorted(rows.values(), key=lambda r: (-r.get("crash", 0), -r.get("near_miss", 0), -r["total"]))


@app.route("/api/forecast")
@officer_only
def api_forecast():
    """Tomorrow's predicted hot-spots (needs tools/train_predictor.py to be run once)."""
    if not MODEL_PATH.exists():
        return jsonify({"available": False})
    import joblib
    from traffic.predictor import officer_plan
    model = joblib.load(MODEL_PATH)
    tomorrow = date.today() + timedelta(days=1)
    names = {c["id"]: c["name"] for c in cfg["cameras"]}
    plan = officer_plan(model.forecast_day(tomorrow))
    for p in plan:
        p["name"] = names.get(p["camera_id"], p["camera_id"])
    return jsonify({"available": True, "date": str(tomorrow), "plan": plan})


@app.route("/api/ingest", methods=["POST"])
def api_ingest():
    """Edge devices (Raspberry Pi / Jetson) send their numbers here.
    In a real deployment protect this with an API key per device (INGEST_KEY in .env)."""
    key = os.environ.get("INGEST_KEY")
    if key and request.headers.get("X-Api-Key") != key:
        return jsonify({"error": "bad key"}), 403
    msg = request.get_json(force=True)
    payload = msg["payload"]
    if msg.get("snapshot_b64"):
        os.makedirs(SNAPS, exist_ok=True)
        name = f"{payload['camera_id']}_{int(time.time() * 1000)}.jpg"
        with open(os.path.join(SNAPS, name), "wb") as f:
            f.write(base64.b64decode(msg["snapshot_b64"]))
        payload["snapshot"] = name
    if msg["kind"] == "alert":
        storage.save_alert(DB, payload)
    elif msg["kind"] == "incident":
        storage.save_incident(DB, payload)
    else:
        storage.save_reading(DB, payload)
    return jsonify({"ok": True})


if __name__ == "__main__":
    storage.connect(DB).close()   # make sure the database file and tables exist
    app.run(host=cfg["server"]["host"], port=cfg["server"]["port"], debug=False)
