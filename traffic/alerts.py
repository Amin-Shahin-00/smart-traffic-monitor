"""Smart alert timer + Telegram notifications.

Why a "smart" timer?
  If we alerted the officer every time a road turned red, they would get
  hundreds of useless messages (every red traffic light makes a short queue).
  So we only alert when the problem LASTS:

    * RED continuously for `red_minutes`                       -> alert
    * YELLOW and getting worse for `yellow_rising_minutes`     -> alert
    * a short green moment (< grace_seconds) does NOT reset the clock
    * after an alert we wait `cooldown_minutes` before repeating it
    * when the road is green again for a while -> "resolved" message
"""
import os

import requests

from .congestion import GREEN, RED, YELLOW


class _ConditionTimer:
    """Measures how long a condition has been true, forgiving short breaks."""

    def __init__(self, grace_s):
        self.grace = grace_s
        self.since = None       # when the condition started
        self.last_true = None   # last time we saw it true

    def update(self, t, condition):
        if condition:
            if self.since is None:
                self.since = t
            self.last_true = t
        elif self.since is not None and t - self.last_true > self.grace:
            self.since = None   # the break was long enough -> reset

    def elapsed(self, t):
        return 0.0 if self.since is None else t - self.since


class AlertTimer:
    def __init__(self, cfg):
        self.red_after = cfg["red_minutes"] * 60
        self.rising_after = cfg["yellow_rising_minutes"] * 60
        self.cooldown = cfg["cooldown_minutes"] * 60
        self.send_resolved = cfg["send_resolved_message"]
        self.resolved_after = cfg["resolved_after_seconds"]
        grace = cfg["grace_seconds"]

        self.red = _ConditionTimer(grace)        # how long it has been RED
        self.worsening = _ConditionTimer(grace)  # RED, or YELLOW + rising
        self.problem = _ConditionTimer(grace)    # anything that is not GREEN (for durations)
        self.green_since = None
        self.active = False                      # is there an open alert right now?
        self.last_sent = None
        self.alert_problem_start = None

    def update(self, t, status, rising=False):
        """Feed the latest status. Returns a list of events to send (often empty)."""
        self.red.update(t, status == RED)
        self.worsening.update(t, status == RED or (status == YELLOW and rising))
        self.problem.update(t, status != GREEN)
        if status == GREEN:
            self.green_since = self.green_since if self.green_since is not None else t
        else:
            self.green_since = None

        events = []
        if not self.active:
            reason = None
            if self.red.elapsed(t) >= self.red_after:
                reason = f"RED for {fmt_duration(self.red.elapsed(t))}"
            elif self.worsening.elapsed(t) >= self.rising_after:
                reason = f"traffic building up for {fmt_duration(self.worsening.elapsed(t))}"
            in_cooldown = self.last_sent is not None and t - self.last_sent < self.cooldown
            if reason and not in_cooldown:
                self.active, self.last_sent = True, t
                # remembered for the "resolved" message (explicit None check: 0 is a valid time)
                self.alert_problem_start = t if self.problem.since is None else self.problem.since
                events.append({"type": "ALERT", "status": status, "reason": reason,
                               "duration_s": self.problem_duration(t)})
        else:
            green_long_enough = (self.green_since is not None
                                 and t - self.green_since >= self.resolved_after)
            if green_long_enough:
                self.active = False
                if self.send_resolved:
                    duration = self.green_since - self.alert_problem_start
                    events.append({"type": "RESOLVED", "status": status,
                                   "duration_s": max(duration, 0.0)})
            elif t - self.last_sent >= self.cooldown and status != GREEN:
                # Still blocked after the cooldown -> remind the officer
                self.last_sent = t
                events.append({"type": "REMINDER", "status": status,
                               "reason": "still not cleared",
                               "duration_s": self.problem_duration(t)})
        return events

    def problem_duration(self, t):
        return self.problem.elapsed(t)


def fmt_duration(seconds):
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m} min {s} s"
    h, m = divmod(m, 60)
    return f"{h} h {m} min"


def build_message(event, camera, values, cause=None, live_url=None):
    """The text the officer reads on their phone.
    live_url: link that opens this camera's live view on the officer dashboard."""
    if event["type"] == "RESOLVED":
        return (f"✅ ROAD CLEAR\n"
                f"📍 {camera['name']} ({camera['id']})\n"
                f"⏱ Problem lasted {fmt_duration(event['duration_s'])}")
    icon = "🔴" if event["status"] == RED else "🟡"
    title = "REMINDER - STILL BLOCKED" if event["type"] == "REMINDER" else "TRAFFIC ALERT"
    speed = values.get("avg_speed")
    lines = [
        f"🚨 {title} {icon} {event['status']}",
        f"📍 {camera['name']} ({camera['id']})",
        f"⏱ Congested for {fmt_duration(event['duration_s'])} ({event.get('reason', '')})",
        f"🚗 Vehicles: {values.get('n_vehicles', 0)} | "
        f"Speed: {'-' if speed is None else f'{speed:.0f} km/h'} | "
        f"Occupancy: {values.get('occupancy', 0):.0f}%",
    ]
    if cause:
        lines.append(f"🔎 Likely cause: {cause['label']} ({cause['confidence']:.0%})")
        if cause.get("evidence"):
            lines.append(f"   {cause['evidence']}")
    lines.append(f"🗺 https://maps.google.com/?q={camera['lat']},{camera['lon']}")
    if live_url:
        lines.append(f"📹 Live view: {live_url}")
    return "\n".join(lines)


class TelegramNotifier:
    """Sends a message + snapshot + map pin through a Telegram bot.

    Setup (2 minutes):
      1. In Telegram, talk to @BotFather -> /newbot -> copy the token.
      2. Send any message to your new bot, then open
         https://api.telegram.org/bot<TOKEN>/getUpdates  and copy "chat":{"id": ...}
      3. Put both in the .env file. If they are missing, alerts are printed instead.
      4. Test it:  python tools/telegram_check.py
    """

    def __init__(self, cfg):
        self.enabled = cfg.get("enabled", True)
        self.timeout = cfg.get("timeout_seconds", 10)
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")

    @property
    def configured(self):
        return self.enabled and bool(self.token) and bool(self.chat_id)

    def send(self, text, image_jpg=None, lat=None, lon=None):
        """Returns True if Telegram accepted the message."""
        if not self.configured:
            print("\n----- ALERT (Telegram not configured, printing instead) -----")
            print(text)
            print("--------------------------------------------------------------\n")
            return False
        base = f"https://api.telegram.org/bot{self.token}"
        try:
            if image_jpg is not None:
                r = requests.post(f"{base}/sendPhoto", timeout=self.timeout,
                                  data={"chat_id": self.chat_id, "caption": text[:1024]},
                                  files={"photo": ("snapshot.jpg", image_jpg, "image/jpeg")})
            else:
                r = requests.post(f"{base}/sendMessage", timeout=self.timeout,
                                  data={"chat_id": self.chat_id, "text": text})
            if lat and lon:
                # A map pin the officer can tap to start navigation
                requests.post(f"{base}/sendLocation", timeout=self.timeout,
                              data={"chat_id": self.chat_id, "latitude": lat, "longitude": lon})
            return r.ok
        except requests.RequestException as e:
            # No internet: the alert is still saved locally and shown on the dashboard
            print(f"[telegram] could not send: {e}")
            return False
