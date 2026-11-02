"""A simple second-by-second simulation of one intersection (two directions).

It lets us compare, on EXACTLY the same random traffic:
    FIXED timing  (what the city has today)   vs   ADAPTIVE timing (our system)
and also test:
    * a camera failure  -> the controller must fall back to FIXED timing
    * an ambulance      -> how long it waits with and without priority

Model (kept simple on purpose, so it is easy to explain):
  * Cars arrive randomly (Poisson process) at a rate that changes over time.
  * While a direction is green, cars leave the queue at the "saturation flow"
    (about 0.8 cars per second for two lanes).
  * A car's delay = time it left the queue - time it joined it.
"""
import math
import random
from collections import deque

from .traffic_light import ADAPTIVE, EMERGENCY, FIXED, TrafficLightController

# Traffic demand: (from minute, {direction: cars per second})
DEFAULT_SCENARIO = {
    "minutes": 60,
    "saturation_flow": 0.8,
    "arrivals": [
        (0,  {"NS": 0.30, "EW": 0.12}),   # normal: north-south busier
        (20, {"NS": 0.38, "EW": 0.10}),   # rush on north-south
        (40, {"NS": 0.14, "EW": 0.30}),   # rush switches to east-west
    ],
}


def _rate(scenario, minute):
    rates = scenario["arrivals"][0][1]
    for start, r in scenario["arrivals"]:
        if minute >= start:
            rates = r
    return rates


def _poisson(rng, lam):
    """Random number of arrivals in one second (Knuth's method)."""
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


class _SignalPhases:
    """Cycles through: NS green -> yellow/all-red -> EW green -> yellow/all-red -> ..."""

    def __init__(self, ctrl, directions, lost):
        self.ctrl, self.dirs, self.lost = ctrl, directions, lost
        self.i = -1
        self.forced = None
        self.state, self.remaining, self.current = "lost", 0, None
        self.mode, self.greens = None, {}

    def _next_green(self, t):
        if self.forced is not None:               # emergency: jump to that direction
            d, self.forced = self.forced, None
            self.current, self.state = d, "green"
            self.remaining = self.ctrl.cfg["max_green"]
            return
        for _ in range(len(self.dirs) + 1):
            self.i = (self.i + 1) % len(self.dirs)
            if self.i == 0:                        # new cycle -> ask the controller
                self.mode, self.greens = self.ctrl.plan(t)
            g = self.greens.get(self.dirs[self.i], 0)
            if g > 0:
                self.current, self.state, self.remaining = self.dirs[self.i], "green", round(g)
                return

    def preempt(self, direction):
        """Ambulance coming: end the current green now and go to `direction`."""
        if self.state == "green" and self.current == direction:
            self.remaining = max(self.remaining, self.ctrl.cfg["max_green"])
            return
        self.forced = direction
        if self.state == "green":
            self.state, self.remaining = "lost", self.lost

    def tick(self, t):
        if self.remaining <= 0:
            if self.state == "green":
                self.state, self.remaining = "lost", self.lost
            else:
                self._next_green(t)
        self.remaining -= 1

    def green_for(self, d):
        return self.state == "green" and self.current == d


def run_simulation(tl_cfg, adaptive=True, priority=True, scenario=None, seed=7,
                   camera_failure=None, emergency=None, record=False):
    """
    adaptive       : True = cameras report queues (adaptive), False = fixed timing only
    priority       : give green to emergency vehicles
    camera_failure : (start_min, end_min) during which no camera data arrives
    emergency      : (minute, direction) when an ambulance arrives
    record         : also return the state of every second (used to draw the video)
    """
    frames = []
    scn = scenario or DEFAULT_SCENARIO
    rng = random.Random(seed)
    dirs = list(tl_cfg["fixed_green_seconds"])
    lost = tl_cfg["yellow_seconds"] + tl_cfg["all_red_seconds"]
    ctrl = TrafficLightController(tl_cfg)
    phases = _SignalPhases(ctrl, dirs, lost)

    queues = {d: deque() for d in dirs}
    credit = {d: 0.0 for d in dirs}
    served, total_delay = 0, 0.0
    max_queue = {d: 0 for d in dirs}
    mode_seconds = {ADAPTIVE: 0, FIXED: 0, EMERGENCY: 0}
    timeline = []
    em_arrival, em_wait = None, None

    for t in range(scn["minutes"] * 60):
        minute = t / 60
        # 1) new cars arrive
        arrived = {}
        for d, lam in _rate(scn, minute).items():
            arrived[d] = _poisson(rng, lam)
            queues[d].extend([t] * arrived[d])
        # 2) cameras report queue lengths + new arrivals (unless adaptive is off or cameras failed)
        failed = camera_failure and camera_failure[0] <= minute < camera_failure[1]
        if adaptive and not failed:
            for d in dirs:
                ctrl.report(d, len(queues[d]), t, new_arrivals=arrived.get(d, 0))
        # 3) emergency vehicle arrives
        if emergency and t == int(emergency[0] * 60):
            em_arrival = t
            if priority:
                ctrl.emergency(emergency[1], t)
                phases.preempt(emergency[1])
        # 4) advance the signal and let cars go on green
        phases.tick(t)
        departed = {d: 0 for d in dirs}
        for d in dirs:
            if phases.green_for(d):
                credit[d] += scn["saturation_flow"]
                while credit[d] >= 1 and queues[d]:
                    total_delay += t - queues[d].popleft()
                    served += 1
                    departed[d] += 1
                    credit[d] -= 1
                if not queues[d]:
                    credit[d] = 0.0   # an empty green can't be "saved" for later
            max_queue[d] = max(max_queue[d], len(queues[d]))
        if em_arrival is not None and em_wait is None and phases.green_for(emergency[1]):
            em_wait = t - em_arrival
        mode_seconds[ctrl.mode(t)] += 1
        if record:
            lights = {}
            for d in dirs:
                if phases.green_for(d):
                    lights[d] = "green"
                elif phases.state == "lost" and phases.current == d and \
                        phases.remaining >= tl_cfg["all_red_seconds"]:
                    lights[d] = "yellow"
                else:
                    lights[d] = "red"
            frames.append({"t": t, "queues": {d: len(queues[d]) for d in dirs}, "lights": lights,
                           "greens": dict(phases.greens), "mode": ctrl.mode(t),
                           "avg_delay": total_delay / served if served else 0.0, "served": served,
                           "departed": departed,
                           "rates": _rate(scn, minute)})
        if t % 60 == 0:
            timeline.append({"minute": int(minute), "mode": ctrl.mode(t),
                             **{f"queue_{d}": len(queues[d]) for d in dirs}})

    return {
        "avg_delay_s": total_delay / served if served else 0.0,
        "served": served,
        "total_wait_hours": total_delay / 3600,
        "max_queue": max_queue,
        "left_in_queue": sum(len(q) for q in queues.values()),
        "mode_seconds": mode_seconds,
        "emergency_wait_s": em_wait,
        "timeline": timeline,
        "frames": frames,
    }
