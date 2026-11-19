"""Pure match rules. Rewards and rendering never decide a result."""

import math
from dataclasses import dataclass

from .config import DT, Rules


@dataclass(frozen=True)
class Verdict:
    winner: int | None  # Physical side, 0 west / 1 east; mapped to entrants by match.py.
    reason: str


class Referee:
    def __init__(self, rules: Rules):
        self.rules = rules
        self.outside_ticks = [0, 0]
        self.required_ticks = max(1, math.ceil(rules.ringout_grace / DT - 1e-9))

    def check(self, xy, elapsed: float) -> Verdict | None:
        """Call after each 5 ms physics step. Trunk XY decides; falls stay in play."""
        for i in (0, 1):
            outside = math.hypot(float(xy[i][0]), float(xy[i][1])) > self.rules.radius
            self.outside_ticks[i] = self.outside_ticks[i] + 1 if outside else 0
        out = [ticks >= self.required_ticks for ticks in self.outside_ticks]
        if all(out):
            return Verdict(None, "double_ringout")
        if any(out):
            return Verdict(1 - out.index(True), "ringout")
        if elapsed >= self.rules.time_limit - 1e-9:
            return Verdict(None, "timeout")
        return None
