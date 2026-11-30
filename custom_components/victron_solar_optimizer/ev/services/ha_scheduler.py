"""Scheduler backed by Home Assistant event helpers (the only HA-bound piece of the EV controllers)."""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started

from ..controllers.scheduler import ChangeCallback, Scheduler, TimeCallback, Unsub


class HaScheduler(Scheduler):
    """Scheduler backed by Home Assistant event helpers; every callback runs in the event loop."""

    def __init__(self, hass: HomeAssistant, name: str = "victron_solar_optimizer ev") -> None:
        self._hass = hass
        self._name = name

    def every(self, interval: timedelta, cb: TimeCallback) -> Unsub:
        @callback
        def _run(now: datetime) -> None:
            cb(now)

        return async_track_time_interval(self._hass, _run, interval)

    def daily(self, at: time, cb: TimeCallback) -> Unsub:
        @callback
        def _run(now: datetime) -> None:
            cb(now)

        return async_track_time_change(self._hass, _run, hour=at.hour, minute=at.minute, second=0)

    def on_change(self, entity_ids: list[str], cb: ChangeCallback) -> Unsub:
        @callback
        def _run(event: Event[EventStateChangedData]) -> None:
            old, new = event.data.get("old_state"), event.data.get("new_state")
            cb(event.data["entity_id"], old.state if old else None, new.state if new else None)

        return async_track_state_change_event(self._hass, entity_ids, _run)

    def later(self, delay: timedelta, cb: TimeCallback) -> Unsub:
        @callback
        def _run(now: datetime) -> None:
            cb(now)

        return async_call_later(self._hass, delay, _run)

    def spawn(self, coro: Coroutine[Any, Any, Any]) -> None:
        self._hass.async_create_task(coro, self._name)

    def at_started(self, cb: Callable[[], None]) -> Unsub:
        @callback
        def _run(_hass: HomeAssistant) -> None:
            cb()

        return async_at_started(self._hass, _run)
