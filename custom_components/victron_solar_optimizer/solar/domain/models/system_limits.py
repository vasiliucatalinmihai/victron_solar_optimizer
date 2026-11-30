"""Battery capacity and inverter power the planner uses (from SystemCapabilities, with fallbacks)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SystemLimits:
    """Battery capacity (kWh) and inverter AC power (W) the planner uses.

    Pure stand-in for ``shared.victron.SystemCapabilities`` (which imports HA and is therefore not
    importable from the domain). Built with ``from_values`` from the capabilities; a missing value
    falls back to the YAML constant (16 kWh, 4000 W).
    """

    battery_kwh: float
    inverter_max_w: float

    @classmethod
    def from_values(cls, battery_kwh: float | None, inverter_max_w: float | None,
                    fallback_kwh: float = 16.0, fallback_w: float = 4000.0) -> SystemLimits:
        kwh = battery_kwh if battery_kwh and battery_kwh > 0 else fallback_kwh
        w = inverter_max_w if inverter_max_w and inverter_max_w > 0 else fallback_w
        return cls(battery_kwh=float(kwh), inverter_max_w=float(w))

    @property
    def inverter_max_kw(self) -> float:
        return self.inverter_max_w / 1000
