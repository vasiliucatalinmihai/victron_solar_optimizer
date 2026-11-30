"""Clock for tests: fixed, manually advanced time and a configurable daily sun window."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from custom_components.victron_solar_optimizer.shared.models.time_window import TimeWindow
from custom_components.victron_solar_optimizer.shared.services.clock import Clock


class FakeClock(Clock):
    """Clock for tests: fixed, manually advanced time and a configurable daily sun window."""

    def __init__(self, now: datetime, sunrise: time = time(7, 30), sunset: time = time(17, 0)) -> None:
        if now.tzinfo is None:
            raise ValueError("FakeClock needs a timezone-aware datetime")
        self._now = now
        self._sunrise = sunrise
        self._sunset = sunset

    def now(self) -> datetime:
        return self._now

    def sun_window(self, day: date) -> TimeWindow:
        tz = self._now.tzinfo
        return TimeWindow(datetime.combine(day, self._sunrise, tzinfo=tz),
                          datetime.combine(day, self._sunset, tzinfo=tz))

    def advance(self, delta: timedelta) -> datetime:
        self._now = self._now + delta
        return self._now

    def set(self, now: datetime) -> None:
        self._now = now
