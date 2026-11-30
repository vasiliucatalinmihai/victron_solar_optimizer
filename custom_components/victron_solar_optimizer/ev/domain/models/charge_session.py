"""One charging session: from plug-in to unplug (not reset by solar stop/start, B8 fix)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from .energy_split import EnergySplit


@dataclass(frozen=True, slots=True)
class ChargeSession:
    """One charging session: from plug-in to unplug. Energy in kWh, SoC in %."""

    started_at: datetime
    total_kwh: float = 0.0
    solar_kwh: float = 0.0
    grid_kwh: float = 0.0
    battery_kwh: float = 0.0
    soc_at_start: float | None = None
    ended_at: datetime | None = None

    def with_energy(self, split: EnergySplit) -> ChargeSession:
        return replace(self, total_kwh=self.total_kwh + split.total_kwh,
                       solar_kwh=self.solar_kwh + split.solar_kwh,
                       grid_kwh=self.grid_kwh + split.grid_kwh,
                       battery_kwh=self.battery_kwh + split.battery_kwh)

    def ended(self, at: datetime) -> ChargeSession:
        return replace(self, ended_at=at)

    def share_pct(self, part_kwh: float) -> int:
        """Part of the total in whole % (YAML ``int(round(s/e*100))``, 0 when nothing charged)."""
        return int(round(part_kwh / self.total_kwh * 100)) if self.total_kwh > 0 else 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at.isoformat(),
            "total_kwh": round(self.total_kwh, 6),
            "solar_kwh": round(self.solar_kwh, 6),
            "grid_kwh": round(self.grid_kwh, 6),
            "battery_kwh": round(self.battery_kwh, 6),
            "soc_at_start": self.soc_at_start,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ChargeSession:
        ended = raw.get("ended_at")
        soc = raw.get("soc_at_start")
        return cls(
            started_at=datetime.fromisoformat(str(raw["started_at"])),
            total_kwh=float(raw.get("total_kwh") or 0.0),
            solar_kwh=float(raw.get("solar_kwh") or 0.0),
            grid_kwh=float(raw.get("grid_kwh") or 0.0),
            battery_kwh=float(raw.get("battery_kwh") or 0.0),
            soc_at_start=float(soc) if soc is not None else None,
            ended_at=datetime.fromisoformat(str(ended)) if ended else None,
        )
