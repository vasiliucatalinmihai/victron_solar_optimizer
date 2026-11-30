"""Learns the current the car really takes below and at/above 80 % (spec 2.5)."""

from __future__ import annotations

from datetime import datetime

from ..tuning import DEFAULT_TUNING, EvTuning


class CarCurrentLearner:
    """Learns the current the car really takes below and at/above 80 % (spec 2.5).

    Runs every minute while the charging switch is on, the current limit has been unchanged for
    >= 180 s and the measured current is > 3 A. The value updated is ``high`` if the estimated SoC
    >= 80 %, else ``low``. Car-limited (current < limit - 2.5 A): store the actual current (it may
    go down); otherwise only ratchet up (``max(old, cur)``). Changes < 0.3 A are ignored; stored
    values are rounded to 0.1 A.
    B17 kept on purpose: a one-off high reading sticks while not car-limited, and the 80 % split
    uses the SoC estimate, not the real SoC (parity; the trip planner caps at max_amps anyway).
    """

    def __init__(self, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._t = tuning

    def observe(self, now: datetime, switch_on: bool, limit_a: float | None, current_a: float,
                soc: float, limit_since: datetime | None, amps_low: float | None,
                amps_high: float | None) -> tuple[float | None, float | None]:
        """Return the new (low, high); unchanged when the conditions do not hold."""
        t = self._t
        if not switch_on or current_a <= t.learner_min_current_a:
            return amps_low, amps_high
        if limit_since is not None and now - limit_since < t.learner_settle:
            return amps_low, amps_high
        lim = float(limit_a or 0.0)
        high = soc >= t.trip_split_soc
        old = (amps_high if high else amps_low) or 0.0
        new = current_a if current_a < lim - t.learner_car_limited_margin_a else max(old, current_a)
        if abs(new - old) < t.learner_min_change_a:
            return amps_low, amps_high
        new = round(new, 1)
        return (amps_low, new) if high else (new, amps_high)


