"""Check your Telegram setup by sending one test alert (with a picture and a map pin).

    python tools/test_telegram.py

Needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in the .env file (see README section 6).
"""
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from traffic.alerts import TelegramNotifier, build_message   # noqa: E402
from traffic.config import camera_info, load_config         # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")
cfg = load_config()
bot = TelegramNotifier(cfg["telegram"])
if not bot.configured:
    sys.exit("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID are missing in .env - see README section 6.")

cam = camera_info(cfg, cfg["cameras"][0]["id"])
img = np.full((360, 640, 3), 70, np.uint8)
cv2.putText(img, "TEST ALERT - Smart Traffic Monitor", (30, 180), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
jpg = cv2.imencode(".jpg", img)[1].tobytes()
text = "🧪 TEST\n" + build_message(
    {"type": "ALERT", "status": "RED", "duration_s": 200, "reason": "test"}, cam,
    {"n_vehicles": 18, "avg_speed": 6, "occupancy": 71},
    {"label": "Stopped / broken-down vehicle", "confidence": 0.75, "evidence": "this is only a test"})
ok = bot.send(text, jpg, cam["lat"], cam["lon"])
print("Sent! Check Telegram." if ok else "Telegram refused the message - check the token and chat id.")
