"""Download the real street path of every road segment once, so the map draws
roads and routes along the streets instead of straight lines.

    python tools/fetch_road_shapes.py

Uses the free public OSRM router (OpenStreetMap data). Only the junction
coordinates from config.yaml are sent. The result is saved to road_shapes.json
and the dashboard works offline after that. Run it again after changing the
junctions in config.yaml.
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from traffic.config import load_config   # noqa: E402

URL = ("https://router.project-osrm.org/route/v1/driving/{a_lon},{a_lat};{b_lon},{b_lat}"
       "?overview=full&geometries=geojson")


def fetch(a, b):
    req = urllib.request.Request(URL.format(a_lat=a["lat"], a_lon=a["lon"], b_lat=b["lat"], b_lon=b["lon"]),
                                 headers={"User-Agent": "smart-traffic-monitor/1.0 (student prototype)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    route = data["routes"][0]
    # GeoJSON is [lon, lat]; Leaflet wants [lat, lon]
    return [[round(lat, 6), round(lon, 6)] for lon, lat in route["geometry"]["coordinates"]], route["distance"]


def main():
    net = load_config()["road_network"]
    shapes = {}
    for e in net["edges"]:
        a, b = net["nodes"][e["from"]], net["nodes"][e["to"]]
        pts, metres = fetch(a, b)
        shapes[f"{e['from']}-{e['to']}"] = {"km": round(metres / 1000, 2), "points": pts}
        print(f"{a['name']} -> {b['name']}: {len(pts)} points, {metres / 1000:.1f} km by road "
              f"(config says {e['km']} km)")
        time.sleep(1)   # be polite to the free server
    out = ROOT / "road_shapes.json"
    out.write_text(json.dumps(shapes), encoding="utf-8")
    print(f"Saved {out}. Restart the dashboard to see the roads.")


if __name__ == "__main__":
    main()
