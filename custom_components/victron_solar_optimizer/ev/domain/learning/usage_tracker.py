"""Daily car SoC use and its 14-day average (spec 2.2)."""

from __future__ import annotations

from collections.abc import Sequence

from ..tuning import DEFAULT_TUNING, EvTuning


class UsageTracker:
    """Daily car SoC use and its 14-day average (spec 2.2). Functional: state in, state out.

    - ``on_soc(used_today, old_soc, new_soc)``: a real reading (> 0, quirk 1; the caller filters
      0 % and unavailable) that dropped by 0 < drop < 40 % adds the drop to today's use; drops of
      40 % or more are glitches (not counted; the reading is still stored by the caller).
    - ``rollover(history, used_today)``: at 23:55 append today's use (1 decimal), keep 14 days.
    - ``daily_use(history)``: mean (1 decimal) when >= 3 days are known, else 17 %/day. Zero days count.
    """

    def __init__(self, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._t = tuning

    def on_soc(self, used_today: float, old_soc: float | None, new_soc: float) -> float:
        if old_soc is None or new_soc <= 0:
            return used_today
        drop = old_soc - new_soc
        if 0 < drop < self._t.usage_max_drop_pct:
            return round(used_today + drop, 1)
        return used_today

    def rollover(self, history: Sequence[float], used_today: float) -> list[float]:
        return [*history, round(used_today, 1)][-self._t.usage_history_days:]

    def daily_use(self, history: Sequence[float]) -> float:
        if len(history) >= self._t.usage_min_entries:
            return round(sum(history) / len(history), 1)
        return self._t.usage_default_pct_per_day

    def days_left(self, soc: float | None, min_soc: float, history: Sequence[float]) -> float:
        """YAML ``ev_days_left``: max(soc - min, 0) / max(daily, 1), 1 decimal."""
        return round(max((soc or 0.0) - min_soc, 0.0) / max(self.daily_use(history), 1.0), 1)
