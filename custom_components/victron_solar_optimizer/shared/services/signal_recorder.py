"""Feeds TimeWeightedMeans from HA entities: samples on state change plus a safety interval."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta

from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval

from ..models.rolling_mean import TimeWeightedMean
from .clock import Clock


class SignalRecorder:
    """Feeds TimeWeightedMeans from HA entities: samples on state change plus a safety interval.

    ``value_fn`` computes the signal (e.g. consumption - EV power) and returns None when it cannot;
    None samples are skipped. The same value goes to every sink (e.g. PV 15-min and 60-min means).
    """

    def __init__(self, hass: HomeAssistant, clock: Clock, entity_ids: Iterable[str],
                 value_fn: Callable[[], float | None], sinks: Iterable[TimeWeightedMean],
                 interval: timedelta = timedelta(seconds=30)) -> None:
        self._hass = hass
        self._clock = clock
        self._entity_ids = [e for e in entity_ids if e]
        self._value_fn = value_fn
        self._sinks = list(sinks)
        self._interval = interval
        self._unsubs: list[Callable[[], None]] = []

    def start(self) -> None:
        self.stop()
        if self._entity_ids:
            self._unsubs.append(
                async_track_state_change_event(self._hass, self._entity_ids, self._on_state_change)
            )
        self._unsubs.append(async_track_time_interval(self._hass, self._on_interval, self._interval))
        self.sample_now()

    def stop(self) -> None:
        while self._unsubs:
            self._unsubs.pop()()

    def sample_now(self) -> float | None:
        """Take one sample now; returns the value recorded (or None if skipped)."""
        value = self._value_fn()
        if value is None:
            return None
        now = self._clock.now()
        for sink in self._sinks:
            sink.add(now, value)
        return value

    @callback
    def _on_state_change(self, _event: Event[EventStateChangedData]) -> None:
        self.sample_now()

    @callback
    def _on_interval(self, _now: datetime) -> None:
        self.sample_now()
