"""Learns the house load between sunset and sunrise (kW) for the sunrise outlook."""

from __future__ import annotations

from datetime import datetime

from ..solar_tuning import SolarTuning


class NightLoadLearner:
    """Learns the house load between sunset and sunrise (kW) for the sunrise outlook.

    ``add(now, house_w, night)`` is called with every house sample (house without the EV).
    During the night it integrates energy (left Riemann sum; gaps longer than ``night_max_gap``
    are not counted). At the first day sample after a night, ``add`` returns the night's mean
    load in kW when at least ``night_learn_min_hours`` were covered, else None. ``blend`` folds a
    measured night into the stored value (EMA, clamped). A restart in the middle of a night just
    loses that night. Pure.
    """

    def __init__(self, tuning: SolarTuning) -> None:
        self._t = tuning
        self._in_night = False
        self._last: tuple[datetime, float] | None = None
        self._kwh = 0.0
        self._hours = 0.0

    def add(self, now: datetime, house_w: float | None, night: bool) -> float | None:
        if night:
            if not self._in_night:
                self._in_night, self._kwh, self._hours, self._last = True, 0.0, 0.0, None
            if house_w is None:
                self._last = None
                return None
            if self._last is not None:
                at, w = self._last
                dt = now - at
                if dt <= self._t.night_max_gap:
                    h = dt.total_seconds() / 3600
                    self._kwh += w / 1000 * h
                    self._hours += h
            self._last = (now, house_w)
            return None
        if not self._in_night:
            return None
        self._in_night, self._last = False, None
        if self._hours < self._t.night_learn_min_hours:
            return None
        return self._kwh / self._hours

    def blend(self, stored: float | None, measured: float) -> float:
        """New stored value: EMA of ``stored`` (or the measurement when none yet), clamped."""
        t = self._t
        value = measured if stored is None else stored + t.night_learn_alpha * (measured - stored)
        return round(min(max(value, t.night_kw_min), t.night_kw_max), 3)
