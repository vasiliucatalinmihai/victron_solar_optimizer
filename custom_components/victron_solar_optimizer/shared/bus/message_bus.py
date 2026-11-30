"""In-process publish/subscribe of typed contract messages between modules."""

from __future__ import annotations

import logging
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Any, TypeVar

M = TypeVar("M")

_LOGGER = logging.getLogger(__name__)


class MessageBus:
    """In-process publish/subscribe of typed contract messages between modules.

    Semantics:
    - Synchronous, runs in the HA event loop. Handlers must not do I/O; they cache the message
      and/or schedule work.
    - ``latest(T)`` is updated at ``publish`` time and is the cache consumers read at start.
    - Re-entrancy: a ``publish`` from inside a handler is queued and delivered after the current
      dispatch has finished (FIFO), so EvDemand -> plan -> EnergyBudget -> ... never recurses.
    - A failing handler is logged and does not stop delivery to the other handlers.
    """

    def __init__(self) -> None:
        self._subscribers: dict[type, list[Callable[[Any], None]]] = defaultdict(list)
        self._last: dict[type, Any] = {}
        self._pending: deque[object] = deque()
        self._dispatching = False

    def subscribe(self, message_type: type[M], handler: Callable[[M], None]) -> Callable[[], None]:
        """Call handler for every message of this type; returns an (idempotent) unsubscribe function."""
        self._subscribers[message_type].append(handler)

        def unsubscribe() -> None:
            handlers = self._subscribers.get(message_type, [])
            if handler in handlers:
                handlers.remove(handler)

        return unsubscribe

    def publish(self, message: object) -> None:
        """Remember the message as the latest of its type and deliver it to every subscriber."""
        self._last[type(message)] = message
        self._pending.append(message)
        if self._dispatching:
            return
        self._dispatching = True
        try:
            while self._pending:
                self._dispatch(self._pending.popleft())
        finally:
            self._dispatching = False
            self._pending.clear()

    def latest(self, message_type: type[M]) -> M | None:
        """Last message of this type, or None if none was published yet."""
        return self._last.get(message_type)

    def clear(self) -> None:
        """Drop all subscribers, queued and remembered messages."""
        self._subscribers.clear()
        self._last.clear()
        self._pending.clear()

    def _dispatch(self, message: object) -> None:
        for handler in list(self._subscribers.get(type(message), [])):
            try:
                handler(message)
            except Exception:  # noqa: BLE001 - one bad handler must not starve the others
                _LOGGER.exception("Bus handler %s failed for %s", handler, type(message).__name__)
