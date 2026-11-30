"""Snapshot of the live Cerbo power values at one instant."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class PowerFlow:
    """Snapshot of the live Cerbo power values at one instant.

    Units: W and %. Sign conventions: ``grid_w > 0`` is import, ``< 0`` export;
    ``battery_w > 0`` is charging, ``< 0`` discharging. ``pv_w`` is DC PV (MPPTs).
    ``consumption_w`` is the AC consumption (L1..L3 summed); it contains the EV when the
    charger is on AC-out. A field is None when the Cerbo entity is unavailable: callers choose
    their own default (the YAML defaults differ per use).
    """

    at: datetime
    pv_w: float | None
    grid_w: float | None
    battery_w: float | None
    battery_soc_pct: float | None
    consumption_w: float | None

    @property
    def is_complete(self) -> bool:
        """True if every value is available."""
        return None not in (self.pv_w, self.grid_w, self.battery_w, self.battery_soc_pct, self.consumption_w)

    @property
    def import_w(self) -> float:
        """Grid import in W (0 when exporting or unknown)."""
        return max(self.grid_w or 0.0, 0.0)

    @property
    def export_w(self) -> float:
        """Grid export in W, positive (0 when importing or unknown)."""
        return max(-(self.grid_w or 0.0), 0.0)

    @property
    def battery_discharge_w(self) -> float:
        """Battery discharge in W, positive (0 when charging or unknown)."""
        return max(-(self.battery_w or 0.0), 0.0)
