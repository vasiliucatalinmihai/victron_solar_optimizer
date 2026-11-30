"""Timer / state-change scheduling used by the EV controllers (HA-free interface)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Coroutine
from datetime import datetime, time, timedelta
from typing import Any

Unsub = Callable[[], None]
TimeCallback = Callable[[datetime], None]
ChangeCallback = Callable[[str, str | None, str | None], None]  # entity_id, old state, new state


class Scheduler(ABC):
    """Timer / state-change scheduling used by the EV controllers.

    ``HaScheduler`` (services/ha_scheduler.py) implements it with the HA event helpers; tests use
    a fake. Callbacks are synchronous and run in the event loop; async work goes through ``spawn``.
    """

    @abstractmethod
    def every(self, interval: timedelta, cb: TimeCallback) -> Unsub: ...

    @abstractmethod
    def daily(self, at: time, cb: TimeCallback) -> Unsub: ...

    @abstractmethod
    def on_change(self, entity_ids: list[str], cb: ChangeCallback) -> Unsub: ...

    @abstractmethod
    def later(self, delay: timedelta, cb: TimeCallback) -> Unsub: ...

    @abstractmethod
    def spawn(self, coro: Coroutine[Any, Any, Any]) -> None: ...

    @abstractmethod
    def at_started(self, cb: Callable[[], None]) -> Unsub: ...
