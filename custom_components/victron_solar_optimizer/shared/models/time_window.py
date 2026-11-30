"""A start/end period (e.g. sun window, trip charge window)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

_ZERO = timedelta(0)


@dataclass(frozen=True, slots=True)
class TimeWindow:
    """A half-open period [start, end) with timezone-aware datetimes."""

    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError(f"TimeWindow end {self.end} before start {self.start}")

    @property
    def duration(self) -> timedelta:
        """end - start."""
        return self.end - self.start

    def contains(self, t: datetime) -> bool:
        """start <= t < end."""
        return self.start <= t < self.end

    def fraction_elapsed(self, t: datetime) -> float:
        """0 before start, 1 at/after end, linear in between (1 for an empty window once reached)."""
        if t <= self.start:
            return 1.0 if self.duration == _ZERO and t == self.start else 0.0
        if t >= self.end:
            return 1.0
        return (t - self.start) / self.duration

    def remaining(self, t: datetime) -> timedelta:
        """Time left until end, clamped to [0, duration]."""
        if t <= self.start:
            return self.duration
        return max(self.end - t, _ZERO)

    def shifted(self, start_delta: timedelta = _ZERO, end_delta: timedelta = _ZERO) -> TimeWindow:
        """New window with start and end moved by the given deltas (e.g. sunrise - 2 h)."""
        return TimeWindow(self.start + start_delta, self.end + end_delta)
