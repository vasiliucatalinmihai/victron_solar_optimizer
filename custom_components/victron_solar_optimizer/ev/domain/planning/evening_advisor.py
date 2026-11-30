"""The 20:00 evening check: does the car need a grid top-up tonight, or is sun coming soon?"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime, timedelta

from ..models.charge_mode import ChargeMode
from ..models.daily_weather import DailyWeather
from ..notifications.notification_texts import NotificationTexts
from ..tuning import DEFAULT_TUNING, EvTuning
from .evening_advice import AdviceKind, EveningAdvice


class EveningAdvisor:
    """The 20:00 evening check (spec 2.3 branch 2).

    ``good_tomorrow = tomorrow_kwh >= 5``. ``days_to_sun`` = 1 if good tomorrow, else the first
    forecast day d with condition sunny / partlycloudy, default 7. The YAML searched from d = 2
    only, so tomorrow never came from the weather (B14). Fix: when no solar-tomorrow kWh is
    available (Solar module disabled or stale), the weather forecast for tomorrow (d = 1) counts.
    When the kWh value exists and is < 5, tomorrow is not a good day (the kWh wins, as before).
    Then ``soc_at_sun = soc - daily * (d - 0.5)``; ``need_grid = soc_at_sun < min_soc``;
    ``grid_target = min(ceil(max(min_soc + daily * (min(d, 3) - 0.5) + 5, soc + 5)), target)``.

    Smoothing (not in the YAML): a tomorrow between ``partial_sun_kwh`` (2.5) and ``good_sun_kwh``
    (5) counts in part, ``w = (kwh - 2.5) / 2.5``, and the formulas use the effective days
    ``w + (1 - w) * d`` (soc_at_sun) and ``w + (1 - w) * min(d, 3)`` (grid_target). Without it
    4.9 kWh tomorrow gave a 90 % target where 5.0 gave 42 % (30 Nov). Outside that band the result
    is the YAML's.
    """

    def __init__(self, texts: NotificationTexts, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._texts = texts
        self._t = tuning

    def days_to_sun(self, now: datetime, tomorrow_kwh: float | None,
                    weather: Sequence[DailyWeather] | None) -> int:
        t = self._t
        if tomorrow_kwh is not None and tomorrow_kwh >= t.good_sun_kwh:
            return 1
        first = 1 if tomorrow_kwh is None else 2
        today = now.date()
        for day in sorted(weather or (), key=lambda w: w.day):
            d = (day.day - today).days
            if d >= first and day.condition in t.sunny_conditions:
                return d
        return t.sun_search_default_days

    def tomorrow_weight(self, tomorrow_kwh: float | None) -> float:
        """0..1: how much tomorrow counts as the sunny day (1 at >= good_sun_kwh)."""
        t = self._t
        if tomorrow_kwh is None:
            return 0.0
        span = t.good_sun_kwh - t.partial_sun_kwh
        if span <= 0:
            return 1.0 if tomorrow_kwh >= t.good_sun_kwh else 0.0
        return min(max((tomorrow_kwh - t.partial_sun_kwh) / span, 0.0), 1.0)

    def effective_days(self, d: int, tomorrow_kwh: float | None, cap: bool = False) -> float:
        """Days until sun blended towards 1 by ``tomorrow_weight`` (``cap``: min(d, 3) first)."""
        if d <= 1:
            return float(d)
        days = min(d, self._t.grid_days_cap) if cap else d
        w = self.tomorrow_weight(tomorrow_kwh)
        return w + (1 - w) * days

    def sun_day(self, now: datetime, d: int) -> str:
        if d == 1:
            return "tomorrow"
        if d >= self._t.sun_search_default_days:
            return "in a week or more"
        return (now + timedelta(days=d)).strftime("%A")

    def advise(self, now: datetime, soc: float, daily_use_pct: float, min_soc: float, target: float,
               mode: ChargeMode, connected: bool, tomorrow_kwh: float | None,
               weather: Sequence[DailyWeather] | None, capacity_kwh: float) -> EveningAdvice:
        t = self._t
        soc_i = int(soc)
        daily = max(daily_use_pct, 1.0)
        days_left = max(soc - min_soc, 0.0) / daily
        good_tomorrow = tomorrow_kwh is not None and tomorrow_kwh >= t.good_sun_kwh
        d = self.days_to_sun(now, tomorrow_kwh, weather)
        weather_tomorrow = d == 1 and not good_tomorrow
        sun_day = self.sun_day(now, d)
        soc_at_sun = soc_i - daily * (self.effective_days(d, tomorrow_kwh) - 0.5)
        need_grid = soc_at_sun < min_soc
        d_target = self.effective_days(d, tomorrow_kwh, cap=True)
        grid_target = int(min(
            math.ceil(max(min_soc + daily * (d_target - 0.5) + t.grid_margin_pct,
                          soc_i + t.grid_margin_pct)),
            target,
        ))
        kpp = (capacity_kwh if capacity_kwh > 0 else t.default_capacity_kwh) / 100
        grid_kwh = round(max(grid_target - soc_i, 0) * kpp, 1)
        if need_grid and mode is ChargeMode.SCHEDULED:
            # an active schedule plans its own last-resort grid charge: no night top-up, no warning
            return EveningAdvice(AdviceKind.NONE, False, None, d, sun_day)
        if need_grid and (mode is ChargeMode.AUTO or mode.is_now):
            title, message = self._texts.evening_top_up(soc_i, days_left, sun_day, connected,
                                                        grid_target, grid_kwh)
            return EveningAdvice(AdviceKind.TOP_UP, True, grid_target, d, sun_day, title, message)
        if need_grid:
            title, message = self._texts.evening_low(soc_i, days_left, sun_day, mode)
            return EveningAdvice(AdviceKind.LOW_NO_GRID, None, None, d, sun_day, title, message)
        if (good_tomorrow or weather_tomorrow) and soc_i <= t.plug_sun_max_soc and not connected:
            title, message = self._texts.evening_sunny(soc_i, tomorrow_kwh if good_tomorrow else None)
            return EveningAdvice(AdviceKind.SUNNY_TOMORROW, False, None, d, sun_day, title, message)
        return EveningAdvice(AdviceKind.NONE, False, None, d, sun_day)
