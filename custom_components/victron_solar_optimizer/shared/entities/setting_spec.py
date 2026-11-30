"""Declarative descriptions of user settings (number / select / toggle / datetime), pure Python.

One file holds the four small spec classes on purpose: they are one concept (a setting spec) and
modules declare them as class-level constants, e.g.
``TARGET_SOC = NumberSpec("target_soc", 80, 20, 100, 1, "%")``. The key is also the translation
key and the unique-id suffix. ``entity_category`` is "config", "diagnostic" or None.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime


@dataclass(frozen=True, slots=True)
class NumberSpec:
    """A restored number setting."""

    key: str
    default: float
    min: float
    max: float
    step: float = 1.0
    unit: str | None = None
    mode: str = "box"                      # "box" | "slider" | "auto"
    entity_category: str | None = None
    icon: str | None = None
    device_class: str | None = None

    def with_range(self, min_value: float | None = None, max_value: float | None = None) -> NumberSpec:
        """Copy with a runtime range (e.g. max amps from the charger entity); default clamped into it."""
        lo = self.min if min_value is None else min_value
        hi = self.max if max_value is None else max_value
        return replace(self, min=lo, max=hi, default=min(max(self.default, lo), hi))

    def clamp(self, value: float) -> float:
        return min(max(value, self.min), self.max)


@dataclass(frozen=True, slots=True)
class SelectSpec:
    """A restored select setting; ``options`` are the stored values (labels come from translations)."""

    key: str
    options: tuple[str, ...]
    default: str
    entity_category: str | None = None
    icon: str | None = None

    def __post_init__(self) -> None:
        if self.default not in self.options:
            raise ValueError(f"{self.key}: default {self.default!r} not in options")


@dataclass(frozen=True, slots=True)
class ToggleSpec:
    """A restored on/off setting (switch)."""

    key: str
    default: bool
    entity_category: str | None = None
    icon: str | None = None


@dataclass(frozen=True, slots=True)
class DateTimeSpec:
    """A restored date+time setting (timezone-aware, None = not set)."""

    key: str
    default: datetime | None = None
    entity_category: str | None = None
    icon: str | None = None
