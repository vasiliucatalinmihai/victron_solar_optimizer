"""Minimal stand-in for homeassistant.core.State (what StateReader uses)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(slots=True)
class FakeState:
    """Minimal stand-in for homeassistant.core.State (what StateReader uses)."""

    entity_id: str
    state: str
    attributes: dict[str, Any] = field(default_factory=dict)
    last_changed: datetime | None = None
    last_updated: datetime | None = None
    last_reported: datetime | None = None

    def __post_init__(self) -> None:
        self.last_updated = self.last_updated or self.last_changed
        self.last_reported = self.last_reported or self.last_updated
