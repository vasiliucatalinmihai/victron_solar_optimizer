"""Scheduler implemented with the Home Assistant event helpers."""

from __future__ import annotations

from collections.abc import Callable, Coroutine, Iterable
from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_sunrise,
    async_track_sunset,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .scheduler import Scheduler, TimeCallback, Unsub


class HaScheduler(Scheduler):
    """Scheduler implemented with the Home Assistant event helpers (``homeassistant.helpers.event``).

    Every callback is wrapped in a plain ``@callback`` function, so it runs in the event loop, and
    receives local time (the HA trackers pass UTC; the controllers use local dates).
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    def every(self, interval: timedelta, cb: TimeCallback) -> Unsub:
        return async_track_time_interval(self._hass, self._time_cb(cb), interval)

    def at_minutes(self, minutes: Iterable[int], cb: TimeCallback) -> Unsub:
        return async_track_time_change(self._hass, self._time_cb(cb), minute=list(minutes), second=0)

    def daily(self, at: time, cb: TimeCallback) -> Unsub:
        return async_track_time_change(self._hass, self._time_cb(cb), hour=at.hour,
                                       minute=at.minute, second=at.second)

    def sunrise(self, cb: TimeCallback, offset: timedelta = timedelta(0)) -> Unsub:
        return async_track_sunrise(self._hass, self._now_cb(cb), offset)

    def sunset(self, cb: TimeCallback, offset: timedelta = timedelta(0)) -> Unsub:
        return async_track_sunset(self._hass, self._now_cb(cb), offset)

    def later(self, delay_s: float, cb: Callable[[], None]) -> Unsub:
        @callback
        def _fire(_now: datetime) -> None:
            cb()

        return async_call_later(self._hass, delay_s, _fire)

    def track_states(self, entity_ids: Iterable[str], cb: Callable[[], None]) -> Unsub:
        ids = [e for e in entity_ids if e]
        if not ids:
            return lambda: None

        @callback
        def _changed(_event: Event[EventStateChangedData]) -> None:
            cb()

        return async_track_state_change_event(self._hass, ids, _changed)

    def spawn(self, coro: Coroutine[Any, Any, Any], name: str) -> None:
        self._hass.async_create_task(coro, name)

    @staticmethod
    def _time_cb(cb: TimeCallback) -> Callable[[datetime], None]:
        """Plain function wrapper (``@callback`` cannot mark bound methods); passes local time."""

        @callback
        def _fire(now: datetime) -> None:
            cb(dt_util.as_local(now))

        return _fire

    @staticmethod
    def _now_cb(cb: TimeCallback) -> Callable[[], None]:
        @callback
        def _fire() -> None:
            cb(dt_util.now())

        return _fire
