"""Source of the current time and the sun window (injected; tests use FakeClock)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, datetime

from ..models.time_window import TimeWindow


class Clock(ABC):
    """Source of the current time and the sun window (injected; tests use FakeClock).

    Controllers and services ask the Clock; domain code never does, it receives ``now`` and
    ``TimeWindow`` arguments. All datetimes are timezone-aware local time.
    """

    @abstractmethod
    def now(self) -> datetime:
        """Current local time (timezone-aware)."""

    def today(self) -> date:
        """Local date of ``now()``."""
        return self.now().date()

    @abstractmethod
    def sun_window(self, day: date) -> TimeWindow:
        """Sunrise..sunset of a local day (an empty window at midnight if the sun does not rise)."""

    def is_sun_up(self, at: datetime) -> bool:
        """True between sunrise and sunset of ``at``'s day."""
        return self.sun_window(at.date()).contains(at)
