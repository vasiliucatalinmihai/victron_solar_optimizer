"""Clock backed by Home Assistant (local time zone and the configured home location's sun)."""

from __future__ import annotations

from datetime import date, datetime

from homeassistant.const import SUN_EVENT_SUNRISE, SUN_EVENT_SUNSET
from homeassistant.core import HomeAssistant
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.util import dt as dt_util

from ..models.time_window import TimeWindow
from .clock import Clock


class HaClock(Clock):
    """Clock backed by Home Assistant (local time zone and the configured home location's sun)."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._cache: dict[date, TimeWindow] = {}

    def now(self) -> datetime:
        return dt_util.now()

    def sun_window(self, day: date) -> TimeWindow:
        cached = self._cache.get(day)
        if cached is not None:
            return cached
        rise = get_astral_event_date(self._hass, SUN_EVENT_SUNRISE, day)
        sett = get_astral_event_date(self._hass, SUN_EVENT_SUNSET, day)
        if rise is None or sett is None or sett <= rise:
            midnight = dt_util.start_of_local_day(day)
            window = TimeWindow(midnight, midnight)
        else:
            window = TimeWindow(dt_util.as_local(rise), dt_util.as_local(sett))
        if len(self._cache) > 8:
            self._cache.clear()
        self._cache[day] = window
        return window
