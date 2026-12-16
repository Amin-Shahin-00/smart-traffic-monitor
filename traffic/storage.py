"""Database: stores NUMBERS only (never video).

We use SQLite - a database that is just one file (data/traffic.db).
No server to install, works on a Raspberry Pi.

Tables:
  readings      - one row every few seconds per camera (count, speed, occupancy, status)
  camera_state  - the latest status of every camera (what the live map shows)
  alerts        - every alert sent to officers, with its cause and duration
  incidents     - per-vehicle events: crash, near miss, weaving, wrong way, speeding, harsh braking
  officers      - the traffic officers on the roster (name, rank, badge, unit, post location, photo)
  assignments   - which officer was sent to which camera's road, and when they were free again
"""
import json
import os
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    camera_id TEXT, ts REAL, status TEXT, vehicles INTEGER, avg_speed REAL,
    occupancy REAL, flow_per_min REAL, condition TEXT
);
CREATE INDEX IF NOT EXISTS idx_readings ON readings(camera_id, ts);

CREATE TABLE IF NOT EXISTS camera_state (
    camera_id TEXT PRIMARY KEY, ts REAL, status TEXT, vehicles INTEGER, avg_speed REAL,
    occupancy REAL, problem_since REAL, cause TEXT, emergency INTEGER DEFAULT 0,
    condition TEXT, light_mode TEXT
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    camera_id TEXT, type TEXT, ts REAL, status TEXT, duration_s REAL,
    cause TEXT, cause_confidence REAL, message TEXT, snapshot TEXT,
    sent_ok INTEGER, resolved_ts REAL
);

CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    camera_id TEXT, ts REAL, kind TEXT, severity TEXT, label TEXT, track_ids TEXT,
    vehicle TEXT, speed_kmh REAL, confidence REAL, details TEXT, message TEXT,
    snapshot TEXT, sent_ok INTEGER
);
CREATE INDEX IF NOT EXISTS idx_incidents ON incidents(camera_id, ts);

CREATE TABLE IF NOT EXISTS officers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT, name_ar TEXT, rank TEXT, badge TEXT UNIQUE, unit TEXT, call_sign TEXT,
    vehicle TEXT, shift TEXT, lat REAL, lon REAL, photo TEXT, on_duty INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    officer_id INTEGER, camera_id TEXT, note TEXT, ts REAL, cleared_ts REAL
);
CREATE INDEX IF NOT EXISTS idx_assignments ON assignments(officer_id, cleared_ts);
"""

# Columns added in later versions (older database files don't have them yet)
NEW_STATE_COLUMNS = {"stream_url": "TEXT", "tracked_json": "TEXT", "max_speed": "REAL", "speed_limit": "REAL"}


def connect(db_path):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row      # rows behave like dictionaries
    conn.executescript(SCHEMA)
    columns = {r[1] for r in conn.execute("PRAGMA table_info(camera_state)")}
    for name, kind in NEW_STATE_COLUMNS.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE camera_state ADD COLUMN {name} {kind}")
    return conn


def save_reading(db_path, r):
    """r = dict with camera_id, ts, status, vehicles, avg_speed, occupancy, ..."""
    with connect(db_path) as c:
        c.execute("INSERT INTO readings VALUES (?,?,?,?,?,?,?,?)",
                  (r["camera_id"], r["ts"], r["status"], r.get("vehicles", 0), r.get("avg_speed"),
                   r.get("occupancy", 0), r.get("flow_per_min", 0), r.get("condition", "day")))
        # tracked = every vehicle on the road right now: id, type, color, speed, warnings
        tracked = r.get("tracked")
        c.execute("""INSERT OR REPLACE INTO camera_state
                     (camera_id, ts, status, vehicles, avg_speed, occupancy, problem_since,
                      cause, emergency, condition, light_mode, stream_url,
                      tracked_json, max_speed, speed_limit)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (r["camera_id"], r["ts"], r["status"], r.get("vehicles", 0), r.get("avg_speed"),
                   r.get("occupancy", 0), r.get("problem_since"), r.get("cause"),
                   int(bool(r.get("emergency"))), r.get("condition", "day"), r.get("light_mode"),
                   r.get("stream_url"), json.dumps(tracked) if tracked is not None else None,
                   r.get("max_speed"), r.get("speed_limit")))


def save_readings_bulk(db_path, rows):
    """Fast insert for generated history (used by the simulator)."""
    with connect(db_path) as c:
        c.executemany("INSERT INTO readings VALUES (?,?,?,?,?,?,?,?)",
                      [(r["camera_id"], r["ts"], r["status"], r["vehicles"], r["avg_speed"],
                        r["occupancy"], r["flow_per_min"], r.get("condition", "day")) for r in rows])


def save_alert(db_path, a):
    with connect(db_path) as c:
        if a["type"] == "RESOLVED":
            # Close the camera's last open alert
            c.execute("""UPDATE alerts SET resolved_ts=? WHERE id=(
                           SELECT id FROM alerts WHERE camera_id=? AND type='ALERT'
                           AND resolved_ts IS NULL ORDER BY ts DESC LIMIT 1)""",
                      (a["ts"], a["camera_id"]))
        c.execute("""INSERT INTO alerts (camera_id, type, ts, status, duration_s, cause,
                     cause_confidence, message, snapshot, sent_ok) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                  (a["camera_id"], a["type"], a["ts"], a.get("status"), a.get("duration_s"),
                   a.get("cause"), a.get("cause_confidence"), a.get("message"),
                   a.get("snapshot"), int(bool(a.get("sent_ok")))))


def save_incident(db_path, i):
    with connect(db_path) as c:
        c.execute("""INSERT INTO incidents (camera_id, ts, kind, severity, label, track_ids, vehicle,
                     speed_kmh, confidence, details, message, snapshot, sent_ok)
                     VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (i["camera_id"], i["ts"], i["kind"], i["severity"], i.get("label"), i.get("track_ids"),
                   i.get("vehicle"), i.get("speed_kmh"), i.get("confidence"), i.get("details"),
                   i.get("message"), i.get("snapshot"), int(bool(i.get("sent_ok")))))


def recent_incidents(db_path, limit=50, since_ts=None):
    with connect(db_path) as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM incidents WHERE ts >= ? ORDER BY ts DESC LIMIT ?",
            (since_ts or 0, limit))]


def latest_states(db_path):
    with connect(db_path) as c:
        return [dict(r) for r in c.execute("SELECT * FROM camera_state")]


def recent_alerts(db_path, limit=50):
    with connect(db_path) as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM alerts ORDER BY ts DESC LIMIT ?", (limit,))]


def readings_since(db_path, since_ts):
    with connect(db_path) as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM readings WHERE ts >= ? ORDER BY ts", (since_ts,))]


# ---------------------------------------------------------------- officers and assignments
OFFICER_FIELDS = ("name", "name_ar", "rank", "badge", "unit", "call_sign", "vehicle", "shift", "lat", "lon")


def seed_officers(db_path, officers):
    """Fill an EMPTY roster (first start of the demo). Never touches an existing roster."""
    with connect(db_path) as c:
        if c.execute("SELECT COUNT(*) FROM officers").fetchone()[0]:
            return 0
        c.executemany(f"INSERT INTO officers ({', '.join(OFFICER_FIELDS)}) VALUES ({', '.join('?' * len(OFFICER_FIELDS))})",
                      [tuple(o.get(k) for k in OFFICER_FIELDS) for o in officers])
        return len(officers)


def list_officers(db_path):
    """Every officer with their open assignment (camera_id, note, assigned_ts are None when free)."""
    with connect(db_path) as c:
        return [dict(r) for r in c.execute(
            """SELECT o.*, a.camera_id, a.note, a.ts AS assigned_ts
               FROM officers o LEFT JOIN assignments a ON a.officer_id = o.id AND a.cleared_ts IS NULL
               ORDER BY o.id""")]


def get_officer(db_path, officer_id):
    with connect(db_path) as c:
        r = c.execute("SELECT * FROM officers WHERE id=?", (officer_id,)).fetchone()
        return dict(r) if r else None


def assign_officer(db_path, officer_id, camera_id, note, ts):
    """Send an officer to a camera's road. Any earlier open assignment of theirs ends now."""
    with connect(db_path) as c:
        if not c.execute("SELECT 1 FROM officers WHERE id=?", (officer_id,)).fetchone():
            return False
        c.execute("UPDATE assignments SET cleared_ts=? WHERE officer_id=? AND cleared_ts IS NULL", (ts, officer_id))
        c.execute("INSERT INTO assignments (officer_id, camera_id, note, ts) VALUES (?,?,?,?)",
                  (officer_id, camera_id, note, ts))
        return True


def clear_officer(db_path, officer_id, ts):
    """Mark the officer free again. False if they had no open assignment."""
    with connect(db_path) as c:
        return c.execute("UPDATE assignments SET cleared_ts=? WHERE officer_id=? AND cleared_ts IS NULL",
                         (ts, officer_id)).rowcount > 0


def set_officer_photo(db_path, officer_id, filename):
    with connect(db_path) as c:
        c.execute("UPDATE officers SET photo=? WHERE id=?", (filename, officer_id))


def purge_old_snapshots(snapshot_dir, retention_hours):
    """Privacy: delete alert snapshots older than the retention time."""
    if not os.path.isdir(snapshot_dir):
        return 0
    limit = time.time() - retention_hours * 3600
    removed = 0
    for name in os.listdir(snapshot_dir):
        path = os.path.join(snapshot_dir, name)
        if os.path.isfile(path) and os.path.getmtime(path) < limit:
            os.remove(path)
            removed += 1
    return removed
