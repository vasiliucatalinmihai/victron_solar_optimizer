"""Daily quiet period (e.g. 22:00-08:00) for notifications."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta


@dataclass(frozen=True, slots=True)
class QuietHours:
    """Daily quiet period [start, end) in local wall time; may wrap midnight. start == end: never quiet.

    ``at`` must be a timezone-aware local datetime (wall-clock arithmetic keeps 08:00 across DST).
    """

    start: time = time(22, 0)
    end: time = time(8, 0)

    def is_quiet(self, at: datetime) -> bool:
        t = at.timetz().replace(tzinfo=None)
        if self.start == self.end:
            return False
        if self.start < self.end:
            return self.start <= t < self.end
        return t >= self.start or t < self.end

    def next_end(self, at: datetime) -> datetime:
        """First moment after ``at`` at which the quiet period ends (``end`` today or tomorrow)."""
        candidate = datetime.combine(at.date(), self.end, tzinfo=at.tzinfo)
        if candidate <= at:
            candidate = datetime.combine(at.date() + timedelta(days=1), self.end, tzinfo=at.tzinfo)
        return candidate
