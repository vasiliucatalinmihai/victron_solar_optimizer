"""Minimal stand-in for HomeAssistant: a state machine plus recorded service calls."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from .fake_state import FakeState


class FakeStateMachine:
    """``hass.states``: get/set entity states."""

    def __init__(self) -> None:
        self._states: dict[str, FakeState] = {}

    def get(self, entity_id: str) -> FakeState | None:
        return self._states.get(entity_id)

    def set(self, entity_id: str, state: object, attributes: Mapping[str, Any] | None = None,
            at: datetime | None = None) -> FakeState:
        st = FakeState(entity_id, str(state), dict(attributes or {}), last_changed=at)
        self._states[entity_id] = st
        return st

    def replace_all(self, states: Iterable[FakeState]) -> None:
        self._states = {s.entity_id: s for s in states}


class FakeServices:
    """``hass.services``: records async_call invocations."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, Any]]] = []

    async def async_call(self, domain: str, service: str, data: dict[str, Any] | None = None,
                         blocking: bool = False, **_: Any) -> None:
        self.calls.append((domain, service, dict(data or {})))


class FakeHass:
    """Minimal stand-in for HomeAssistant: a state machine plus recorded service calls."""

    def __init__(self) -> None:
        self.states = FakeStateMachine()
        self.services = FakeServices()
