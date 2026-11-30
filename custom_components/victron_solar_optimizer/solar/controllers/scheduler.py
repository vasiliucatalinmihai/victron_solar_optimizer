"""Timer and event-loop operations the Solar controllers need (abstract; HA and test implementations)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Coroutine, Iterable
from datetime import datetime, time, timedelta
from typing import Any

Unsub = Callable[[], None]
TimeCallback = Callable[[datetime], None]


class Scheduler(ABC):
    """Timer and event-loop operations the Solar controllers need.

    Keeps the controllers free of Home Assistant imports (``HaScheduler`` implements it with the
    ``homeassistant.helpers.event`` trackers; tests use a fake). Every method returns an
    idempotent unsubscribe. Callbacks run in the event loop and must not block.
    """

    @abstractmethod
    def every(self, interval: timedelta, cb: TimeCallback) -> Unsub:
        """Call ``cb(now)`` every ``interval``."""

    @abstractmethod
    def at_minutes(self, minutes: Iterable[int], cb: TimeCallback) -> Unsub:
        """Call ``cb(now)`` at second 0 of the given minutes of every hour (e.g. 0, 15, 30, 45)."""

    @abstractmethod
    def daily(self, at: time, cb: TimeCallback) -> Unsub:
        """Call ``cb(now)`` every day at local wall time ``at``."""

    @abstractmethod
    def sunrise(self, cb: TimeCallback, offset: timedelta = timedelta(0)) -> Unsub:
        """Call ``cb(now)`` at sunrise + offset every day."""

    @abstractmethod
    def sunset(self, cb: TimeCallback, offset: timedelta = timedelta(0)) -> Unsub:
        """Call ``cb(now)`` at sunset + offset every day."""

    @abstractmethod
    def later(self, delay_s: float, cb: Callable[[], None]) -> Unsub:
        """Call ``cb()`` once after ``delay_s`` seconds."""

    @abstractmethod
    def track_states(self, entity_ids: Iterable[str], cb: Callable[[], None]) -> Unsub:
        """Call ``cb()`` whenever one of the entities changes state."""

    @abstractmethod
    def spawn(self, coro: Coroutine[Any, Any, Any], name: str) -> None:
        """Run a coroutine as a background task."""
