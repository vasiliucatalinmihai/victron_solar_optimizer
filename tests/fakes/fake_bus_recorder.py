"""Subscribes to a MessageBus and records every message of the given types, in order."""

from __future__ import annotations

from typing import Any, TypeVar

from custom_components.victron_solar_optimizer.shared.bus.message_bus import MessageBus

M = TypeVar("M")


class FakeBusRecorder:
    """Subscribes to a MessageBus and records every message of the given types, in order."""

    def __init__(self, bus: MessageBus, *message_types: type) -> None:
        self.messages_seen: list[Any] = []
        self._unsubs = [bus.subscribe(t, self.messages_seen.append) for t in message_types]

    def messages(self, message_type: type[M]) -> list[M]:
        return [m for m in self.messages_seen if type(m) is message_type]

    def last(self, message_type: type[M]) -> M | None:
        found = self.messages(message_type)
        return found[-1] if found else None

    def clear(self) -> None:
        self.messages_seen.clear()

    def stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
