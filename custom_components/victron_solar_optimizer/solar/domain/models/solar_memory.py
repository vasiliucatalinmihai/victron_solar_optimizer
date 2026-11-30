"""Everything the Solar module learns and must keep across restarts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from .day_record import DayRecord


@dataclass(frozen=True, slots=True)
class SolarMemory:
    """Everything the Solar module learns and must keep across restarts (one storage section).

    ``last_full_charge`` None means "unknown": no forced balancing until a full charge is recorded
    or migrated (fixes bug B22). ``house_meter`` is the persisted HouseEnergyMeter state.
    ``array_peak_kw`` None = use the tuning constant (learning is not enabled yet).
    """

    pv_scale: float = 1.0
    consumption_scale: float = 1.0
    history: tuple[DayRecord, ...] = ()
    last_full_charge: datetime | None = None
    balancing_active: bool = False
    house_meter: Mapping[str, Any] = field(default_factory=dict)
    array_peak_kw: float | None = None
    night_house_kw: float | None = None   # learned overnight house load (None = tuning default)
    migrated: bool = False

    def with_changes(self, **changes: Any) -> SolarMemory:
        return replace(self, **changes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pv_scale": self.pv_scale,
            "consumption_scale": self.consumption_scale,
            "history": [r.to_dict() for r in self.history],
            "last_full_charge": self.last_full_charge.isoformat() if self.last_full_charge else None,
            "balancing_active": self.balancing_active,
            "house_meter": dict(self.house_meter),
            "array_peak_kw": self.array_peak_kw,
            "night_house_kw": self.night_house_kw,
            "migrated": self.migrated,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any] | None) -> SolarMemory:
        """Inverse of ``to_dict``; tolerant of missing keys and bad entries (defaults)."""
        if not raw:
            return cls()
        history: list[DayRecord] = []
        for item in raw.get("history") or []:
            try:
                history.append(DayRecord.from_dict(item))
            except (TypeError, ValueError, AttributeError):
                continue
        last_full = raw.get("last_full_charge")
        try:
            last_full_dt = datetime.fromisoformat(last_full) if last_full else None
        except (TypeError, ValueError):
            last_full_dt = None
        peak = raw.get("array_peak_kw")
        return cls(
            pv_scale=_float(raw.get("pv_scale"), 1.0),
            consumption_scale=_float(raw.get("consumption_scale"), 1.0),
            history=tuple(history),
            last_full_charge=last_full_dt,
            balancing_active=bool(raw.get("balancing_active", False)),
            house_meter=dict(raw.get("house_meter") or {}),
            array_peak_kw=_float(peak, None) if peak is not None else None,
            night_house_kw=_float(raw.get("night_house_kw"), None),
            migrated=bool(raw.get("migrated", False)),
        )


def _float(value: Any, default: float | None) -> Any:
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default
