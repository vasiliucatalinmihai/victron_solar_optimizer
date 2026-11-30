"""Base class for one config/options form: builds a voluptuous schema pre-filled with current values."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import voluptuous as vol


class StepSchema(ABC):
    """Base class for one config/options form: builds a voluptuous schema pre-filled with current values."""

    step_id: str

    @abstractmethod
    def build(self, current: dict[str, Any]) -> vol.Schema:
        """Schema with defaults taken from the current settings."""

    @staticmethod
    def optional(key: str, current: dict[str, Any]) -> vol.Optional:
        """Optional field that keeps its current value as suggestion (can be cleared)."""
        value = current.get(key)
        return vol.Optional(key, description={"suggested_value": value} if value is not None else None)
