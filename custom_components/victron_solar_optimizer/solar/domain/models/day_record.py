"""One day of actual vs forecast PV and house consumption (calibration history)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True, slots=True)
class DayRecord:
    """One day of actual vs forecast PV and house consumption, kWh, rounded to 0.1 (YAML history).

    0 means "invalid / not measured" (MPPT unavailable, meter not reset at midnight) and is
    skipped by the scale calculation. ``day`` is None for entries migrated from the YAML history.
    """

    day: date | None
    pv_actual: float
    pv_forecast: float
    cons_actual: float
    cons_forecast: float

    @classmethod
    def rounded(cls, day: date | None, pv_actual: float, pv_forecast: float, cons_actual: float,
                cons_forecast: float) -> DayRecord:
        return cls(day, round(pv_actual, 1), round(pv_forecast, 1), round(cons_actual, 1),
                   round(cons_forecast, 1))

    def to_dict(self) -> dict[str, Any]:
        return {"day": self.day.isoformat() if self.day else None, "pv_actual": self.pv_actual,
                "pv_forecast": self.pv_forecast, "cons_actual": self.cons_actual,
                "cons_forecast": self.cons_forecast}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> DayRecord:
        day = raw.get("day")
        return cls(date.fromisoformat(day) if day else None, float(raw.get("pv_actual") or 0),
                   float(raw.get("pv_forecast") or 0), float(raw.get("cons_actual") or 0),
                   float(raw.get("cons_forecast") or 0))

    @classmethod
    def from_legacy(cls, row: Sequence[Any], day: date | None = None) -> DayRecord:
        """YAML history entry ``[pv_act, pv_fc, cons_act, cons_fc]``."""
        values = [float(v) for v in list(row)[:4]]
        if len(values) != 4:
            raise ValueError(f"legacy history row needs 4 numbers: {row!r}")
        return cls(day, *values)

    def as_legacy(self) -> list[float]:
        return [self.pv_actual, self.pv_forecast, self.cons_actual, self.cons_forecast]
