"""Download the map (Leaflet) and chart (Chart.js) libraries into the project.

Run ONCE while you have internet:
    python tools/download_web_libs.py

After that the dashboard works even if the competition hall has no Wi-Fi
(only the street-map background tiles still need internet; roads, cameras
and colors are drawn without it).
"""
from pathlib import Path

import requests

VENDOR = Path(__file__).resolve().parent.parent / "dashboard" / "static" / "vendor"
FILES = {
    "leaflet.js": "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js",
    "leaflet.css": "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css",
    "chart.umd.min.js": "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js",
}

VENDOR.mkdir(parents=True, exist_ok=True)
for name, url in FILES.items():
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    (VENDOR / name).write_bytes(r.content)
    print(f"saved {name} ({len(r.content) // 1024} KB)")
print(f"Done. Files are in {VENDOR}")
