"""Rating of a Victron inverter/charger, parsed from its model name (e.g. 'MultiPlus-II 48/5000/70-50')."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MultiplusModel:
    """Rating of a Victron inverter/charger, parsed from its model name (e.g. 'MultiPlus-II 48/5000/70-50')."""

    name: str
    battery_voltage: int
    rated_va: int

    # Victron datasheets: continuous AC power at 25 °C is ~80 % of the VA rating (5000 VA -> 4000 W).
    CONTINUOUS_FACTOR = 0.8

    @property
    def continuous_w(self) -> int:
        """Continuous inverter power in W."""
        return int(self.rated_va * self.CONTINUOUS_FACTOR)

    @classmethod
    def parse(cls, model: str | None) -> MultiplusModel | None:
        """Parse 'xx 48/5000/70-50' style names; None if the name does not match."""
        if not model:
            return None
        match = re.search(r"(\d{2})/(\d{3,5})/", model)
        if match is None:
            return None
        return cls(name=model, battery_voltage=int(match[1]), rated_va=int(match[2]))
