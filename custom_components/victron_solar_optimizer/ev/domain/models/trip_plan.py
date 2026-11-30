"""When to start grid charging so the car is at the trip target 1 h before departure."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class TripPlan:
    """Trip charge plan. Energy in kWh (wall), amps in A, ``hours`` = charging time needed."""

    departure: datetime
    start_at: datetime          # YAML trip_start_ts
    finish_at: datetime         # start_at + hours (= departure - buffer)
    target_soc: float
    energy_kwh: float           # low + high
    low_kwh: float              # up to the 80 % split
    high_kwh: float             # above the split (car tapers)
    amps_low: float
    amps_high: float
    hours: float

    def is_due(self, now: datetime) -> bool:
        """Grid charging for the trip should run (YAML ``now_ts >= trip_start_ts``)."""
        return now >= self.start_at
