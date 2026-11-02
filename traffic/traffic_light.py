"""Adaptive traffic light controller with a safe fallback.

Three modes:
  ADAPTIVE  - normal smart mode: the busier direction gets a longer green.
  FIXED     - SAFE FALLBACK: if camera data stops arriving (camera broken,
              cable cut, device crashed) the light goes back to the normal
              fixed timing that the city uses today. Traffic is never worse
              than without our system.
  EMERGENCY - an ambulance/fire truck was detected: its direction gets green
              immediately and keeps it for `priority_hold_seconds`.

How green time is shared (ADAPTIVE):
  available green = cycle - (yellow + all-red) for every phase
  each direction gets   min_green  +  a share of the rest proportional to its demand
  (demand = number of vehicles waiting, measured by the camera)
"""

ADAPTIVE, FIXED, EMERGENCY = "ADAPTIVE", "FIXED", "EMERGENCY"


def split_green(demands, cycle, min_green, max_green, lost_per_phase):
    """Share the cycle's green time between directions according to demand.

    demands: {"NS": 12, "EW": 4}  ->  returns {"NS": 52.0, "EW": 23.0} (seconds)
    """
    directions = list(demands)
    available = cycle - lost_per_phase * len(directions)
    extra = max(0.0, available - min_green * len(directions))
    total = sum(max(d, 0) for d in demands.values())
    greens = {}
    for d in directions:
        share = (demands[d] / total) if total > 0 else 1 / len(directions)
        greens[d] = min(max_green, min_green + extra * share)
    return greens


class TrafficLightController:
    def __init__(self, cfg, hold_seconds=30):
        self.cfg = cfg
        self.fixed = dict(cfg["fixed_green_seconds"])
        self.lost = cfg["yellow_seconds"] + cfg["all_red_seconds"]
        self.timeout = cfg["data_timeout_seconds"]
        self.hold = hold_seconds
        self.demand = {d: 0 for d in self.fixed}     # vehicles waiting right now
        self.arrivals = {d: 0 for d in self.fixed}   # vehicles that ARRIVED during this cycle
        self.last_data = {d: None for d in self.fixed}
        self.emergency_dir = None
        self.emergency_until = 0.0

    def report(self, direction, vehicles_waiting, t, new_arrivals=0):
        """A camera tells us how many vehicles wait in its direction, and how many
        new vehicles arrived since its last report (new vehicles entering its view)."""
        self.demand[direction] = vehicles_waiting
        self.arrivals[direction] += new_arrivals
        self.last_data[direction] = t

    def emergency(self, direction, t):
        """Give priority to an emergency vehicle coming from `direction`."""
        self.emergency_dir = direction
        self.emergency_until = t + self.hold

    def mode(self, t):
        if self.emergency_dir is not None and t < self.emergency_until:
            return EMERGENCY
        # Any direction without fresh data -> we can't trust the numbers -> FIXED
        for last in self.last_data.values():
            if last is None or t - last > self.timeout:
                return FIXED
        return ADAPTIVE

    def plan(self, t):
        """Green seconds for each direction for the next cycle, plus the mode."""
        mode = self.mode(t)
        if mode == EMERGENCY:
            greens = {d: (self.cfg["max_green"] if d == self.emergency_dir else 0)
                      for d in self.fixed}
        elif mode == FIXED:
            greens = dict(self.fixed)
        else:
            # Work for the next cycle = cars that arrived during the last cycle (the traffic
            # FLOW, as in Webster's classic method) + cars still waiting from before.
            # (We first tried the longest queue, but a quiet road under a long red also builds
            # a long queue, so both roads looked equally busy and the smart light lost to the
            # fixed timer in our test. Arrivals measure the real demand.)
            work = {d: self.arrivals[d] + self.demand[d] for d in self.fixed}
            greens = split_green(work, self.cfg["cycle_seconds"], self.cfg["min_green"],
                                 self.cfg["max_green"], self.lost)
        self.arrivals = {d: 0 for d in self.fixed}   # start counting the next cycle
        return mode, greens
