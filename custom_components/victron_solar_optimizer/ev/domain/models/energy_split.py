"""Energy of one integration step, split by source."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class EnergySplit:
    """Energy (kWh) of one integration step split by source; total = solar + grid + battery."""

    total_kwh: float = 0.0
    solar_kwh: float = 0.0
    grid_kwh: float = 0.0
    battery_kwh: float = 0.0

    def __add__(self, other: EnergySplit) -> EnergySplit:
        return EnergySplit(self.total_kwh + other.total_kwh, self.solar_kwh + other.solar_kwh,
                           self.grid_kwh + other.grid_kwh, self.battery_kwh + other.battery_kwh)
