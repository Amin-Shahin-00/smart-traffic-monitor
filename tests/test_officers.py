"""Officer roster: seeding, assigning, freeing, and the dashboard API's input checks."""
import importlib
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from traffic import storage                                   # noqa: E402
from traffic.officers import DEMO_OFFICERS, avatar_svg        # noqa: E402


def test_roster_assign_and_clear(tmp_path):
    db = str(tmp_path / "t.db")
    assert storage.seed_officers(db, DEMO_OFFICERS) == len(DEMO_OFFICERS)
    assert storage.seed_officers(db, DEMO_OFFICERS) == 0              # never re-seeds an existing roster
    first = storage.list_officers(db)[0]
    assert first["camera_id"] is None
    assert storage.assign_officer(db, first["id"], "CAM02", "clear the right lane", 100.0)
    assert storage.assign_officer(db, first["id"], "CAM04", "", 200.0)  # reassign ends the old one
    rows = [o for o in storage.list_officers(db) if o["id"] == first["id"]]
    assert len(rows) == 1 and rows[0]["camera_id"] == "CAM04" and rows[0]["assigned_ts"] == 200.0
    assert storage.clear_officer(db, first["id"], 300.0)
    assert not storage.clear_officer(db, first["id"], 301.0)          # already free
    assert not storage.assign_officer(db, 9999, "CAM02", "", 1.0)     # unknown officer


def test_avatar_escapes_name():
    svg = avatar_svg({"id": 3, "name": "<b>x y"})
    assert svg.startswith("<svg") and "<b>" not in svg


def test_api_checks_input(tmp_path, monkeypatch):
    monkeypatch.delenv("OFFICER_PASSWORD", raising=False)
    app_mod = importlib.import_module("dashboard.app")
    db = str(tmp_path / "api.db")
    monkeypatch.setattr(app_mod, "DB", db)
    monkeypatch.setattr(app_mod, "OFFICER_PHOTOS", tmp_path / "photos")
    storage.seed_officers(db, DEMO_OFFICERS)
    client = app_mod.app.test_client()

    officers = client.get("/api/officers").get_json()
    oid = officers[0]["id"]
    assert client.post(f"/api/officers/{oid}/assign", json={"camera_id": "NOPE"}).status_code == 400
    assert client.post(f"/api/officers/{oid}/assign", data={"camera_id": "CAM02"}).status_code == 400   # form post refused
    assert client.post("/api/officers/9999/assign", json={"camera_id": "CAM02"}).status_code == 404
    ok = client.post(f"/api/officers/{oid}/assign", json={"camera_id": "CAM02", "note": "x" * 500})
    assert ok.status_code == 200
    me = next(o for o in client.get("/api/officers").get_json() if o["id"] == oid)
    assert me["assignment"]["camera_id"] == "CAM02" and len(me["assignment"]["note"]) == 200

    # photos: drawn portrait first; junk upload refused; a real image is stored re-encoded
    assert client.get(f"/api/officers/{oid}/photo").mimetype == "image/svg+xml"
    bad = client.post(f"/api/officers/{oid}/photo", data={"photo": (__import__("io").BytesIO(b"not an image"), "x.jpg")})
    assert bad.status_code == 400
    png = cv2.imencode(".png", np.full((200, 300, 3), 120, np.uint8))[1].tobytes()
    good = client.post(f"/api/officers/{oid}/photo", data={"photo": (__import__("io").BytesIO(png), "me.png")})
    assert good.status_code == 200
    r = client.get(f"/api/officers/{oid}/photo")
    assert r.mimetype == "image/jpeg"
    img = cv2.imdecode(np.frombuffer(r.data, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape[:2] == (320, 320)
