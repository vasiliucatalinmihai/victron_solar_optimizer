"""Daily house energy meter (replaces the YAML integration + daily utility meter)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from typing import Any

from ....shared.models.energy_integrator import EnergyIntegrator


class HouseEnergyMeter:
    """Daily house energy meter (replaces the YAML ``house_energy_without_ev_daily`` utility meter).

    Integrates the AC consumption (W) with the real dt (left Riemann, EnergyIntegrator) and rolls
    over at local midnight. ``complete`` is True only when the day was covered from midnight
    (the YAML accepted the meter only if ``last_reset`` was 00:00): a start in the middle of a day
    gives an incomplete day, which calibration records as 0 (skipped). Persisted via to_dict.
    """

    def __init__(self, max_gap: timedelta = timedelta(minutes=10)) -> None:
        self._max_gap = max_gap
        self._integrator = EnergyIntegrator(max_gap=max_gap, name="house_energy")
        self._day: date | None = None
        self._complete = False

    @property
    def day(self) -> date | None:
        return self._day

    @property
    def complete(self) -> bool:
        return self._complete

    @property
    def total_kwh(self) -> float:
        return self._integrator.total_kwh

    def add(self, at: datetime, power_w: float) -> None:
        self._roll(at)
        self._integrator.add(at, max(power_w, 0.0))

    def today_kwh(self, now: datetime) -> float:
        """Energy of ``now``'s day so far (0 if the meter holds another day)."""
        self._roll(now)
        return self._integrator.total_kwh if self._day == now.date() else 0.0

    def _roll(self, at: datetime) -> None:
        day = at.date()
        if self._day is None:
            self._day = day
            self._complete = False
            self._integrator.reset(at)
            return
        if day == self._day:
            return
        midnight = datetime.combine(day, time(0), tzinfo=at.tzinfo)
        last = self._integrator.last_at
        continuous = (day - self._day == timedelta(days=1) and last is not None
                      and midnight - last <= self._max_gap)
        self._integrator.reset(midnight if continuous else at)
        self._day = day
        self._complete = continuous

    def to_dict(self) -> dict[str, Any]:
        return {"day": self._day.isoformat() if self._day else None, "complete": self._complete,
                **self._integrator.to_dict()}

    def restore(self, raw: Mapping[str, Any]) -> None:
        if not raw:
            return
        try:
            self._day = date.fromisoformat(raw["day"]) if raw.get("day") else None
        except (TypeError, ValueError):
            self._day = None
        self._complete = bool(raw.get("complete", False))
        self._integrator.restore_from_dict(dict(raw))
