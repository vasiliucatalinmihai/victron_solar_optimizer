"""Outcome of the 20:00 evening check."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class AdviceKind(StrEnum):
    """Which evening branch applied (spec 2.3, evening a / b / c / default)."""

    TOP_UP = "top_up"                  # a: grid top-up tonight (Auto / Now)
    LOW_NO_GRID = "low_no_grid"        # b: running low, Solar only won't use the grid
    SUNNY_TOMORROW = "sunny_tomorrow"  # c: no need to plug in tonight
    NONE = "none"                      # default: clear grid tonight


@dataclass(frozen=True, slots=True)
class EveningAdvice:
    """Outcome of the 20:00 evening check.

    ``grid_tonight``: True = set the switch on, False = set it off, None = leave it (branch b,
    B13 kept). ``grid_target`` is set with TOP_UP. ``title`` / ``message`` empty = no notification.
    """

    kind: AdviceKind
    grid_tonight: bool | None
    grid_target: int | None
    days_to_sun: int
    sun_day: str
    title: str = ""
    message: str = ""
