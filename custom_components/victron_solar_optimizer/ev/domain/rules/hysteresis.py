"""Solar start/stop thresholds with hold times (start >= 1600 W after 5 min off, stop < 1100 W after 10 min on)."""

from __future__ import annotations

from datetime import timedelta

from ..tuning import DEFAULT_TUNING, EvTuning
from .rate_limiter import minutes_1dp


class Hysteresis:
    """Solar start/stop thresholds with hold times (quirk 9, anti-flap).

    - start: 5-min mean headroom >= 1600 W AND the charging switch has been off >= 5 min.
    - stop:  5-min mean headroom <  1100 W AND the charging switch has been on  >= 10 min.
    (The Phase 0 stub said 1.6 kW / 3 min and 1.1 kW / 5 min; the YAML and spec use 5 and 10 min.)
    Hold times are compared in minutes rounded to 0.1, as the YAML ``run_min``.
    """

    def __init__(self, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._t = tuning

    def should_start(self, head5_w: float, off_for: timedelta) -> bool:
        return (head5_w >= self._t.solar_start_w
                and minutes_1dp(off_for) >= self._t.solar_start_off_for.total_seconds() / 60)

    def should_stop(self, head5_w: float, ran_for: timedelta) -> bool:
        return (head5_w < self._t.solar_stop_w
                and minutes_1dp(ran_for) >= self._t.solar_stop_ran_for.total_seconds() / 60)
