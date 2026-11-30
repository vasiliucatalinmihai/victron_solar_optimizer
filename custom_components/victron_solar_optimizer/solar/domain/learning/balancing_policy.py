"""Decides when the battery needs a balancing (full) charge."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..solar_tuning import SolarTuning


@dataclass(frozen=True, slots=True)
class SunsetAction:
    """What to do at sunset: start the balancing grid charge or not, and why."""

    start_balancing: bool
    days_since_full: int | None
    reason: str


class BalancingPolicy:
    """Decides when the battery needs a balancing (full) charge (spec 1.1 sunset/predawn/full).

    - ``due``: days since the last full >= balance_days: the plan aims for 100 % with margin x1.25.
    - ``at_sunset``: grid charge (3000 W, mode balancing) when >= balance_days + 1 days since full
      and SoC < 99. Otherwise the controller re-plans (night mode, or ev_grid with the capped hold
      when the car grid-charges: bugs B6/B7).
    - Balancing ends at predawn (even below 99 %) or when a full charge is recorded.
    - Unknown last full charge (never recorded / migrated): no forced balancing (bug B22).
    """

    def __init__(self, tuning: SolarTuning) -> None:
        self._t = tuning

    @staticmethod
    def days_since_full(now: datetime, last_full: datetime | None) -> int | None:
        if last_full is None:
            return None
        local = last_full.astimezone(now.tzinfo) if now.tzinfo else last_full
        return (now.date() - local.date()).days

    def due(self, now: datetime, last_full: datetime | None) -> bool:
        days = self.days_since_full(now, last_full)
        return days is not None and days >= self._t.balance_days

    def at_sunset(self, now: datetime, soc: float | None, last_full: datetime | None) -> SunsetAction:
        t = self._t
        days = self.days_since_full(now, last_full)
        soc_v = soc if soc is not None else 0.0
        if days is None:
            return SunsetAction(False, None, "Sunset: last full charge unknown, no forced balancing")
        if days >= t.balance_days + 1 and soc_v < t.balancing_soc_limit:
            return SunsetAction(True, days, (
                f"Balancing: solar attempt failed ({days} days since full, SoC {soc_v:.0f} %), "
                f"charging from grid to full"))
        return SunsetAction(False, days, "Sunset, normal ESS")
