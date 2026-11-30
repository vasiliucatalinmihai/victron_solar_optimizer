"""Time-weighted mean of a signal over a sliding window (replaces HA statistics mean sensors)."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta


class TimeWeightedMean:
    """Time-weighted mean of a signal over a sliding window (replaces HA statistics mean sensors).

    Step-hold semantics: each sample's value holds until the next sample; the last sample holds
    until ``now``. The sample older than the window start that is still in effect at the window
    start is kept, so a signal that has not changed for longer than the window still has a mean
    (HA statistics with ``keep_last_sample``). Only the covered part of the window counts: right
    after start-up the mean is over the time since the first sample. Units follow the input.
    """

    def __init__(self, window: timedelta) -> None:
        if window <= timedelta(0):
            raise ValueError("window must be positive")
        self._window = window
        self._samples: deque[tuple[datetime, float]] = deque()

    @property
    def window(self) -> timedelta:
        return self._window

    @property
    def sample_count(self) -> int:
        return len(self._samples)

    def add(self, at: datetime, value: float) -> None:
        """Add a sample; samples older than the newest one are ignored."""
        if self._samples and at < self._samples[-1][0]:
            return
        if self._samples and at == self._samples[-1][0]:
            self._samples[-1] = (at, value)
        else:
            self._samples.append((at, value))
        self._prune(at)

    def mean(self, now: datetime) -> float | None:
        """Mean over [now - window, now], or None if there are no samples."""
        self._prune(now)
        if not self._samples:
            return None
        start = now - self._window
        samples = [s for s in self._samples if s[0] <= now]
        if not samples:
            return None
        total = 0.0
        covered = 0.0
        for i, (t, v) in enumerate(samples):
            seg_start = max(t, start)
            seg_end = samples[i + 1][0] if i + 1 < len(samples) else now
            seg = (seg_end - seg_start).total_seconds()
            if seg > 0:
                total += v * seg
                covered += seg
        if covered <= 0:
            return samples[-1][1]
        return total / covered

    def latest(self) -> float | None:
        """Most recent sample value."""
        return self._samples[-1][1] if self._samples else None

    def clear(self) -> None:
        self._samples.clear()

    def _prune(self, now: datetime) -> None:
        start = now - self._window
        # drop samples whose successor is already at/before the window start
        while len(self._samples) >= 2 and self._samples[1][0] <= start:
            self._samples.popleft()
