"""What EV knows about the house energy situation: Solar's budget and battery permission."""

from __future__ import annotations

from dataclasses import dataclass

from ....shared.contracts.battery_permission import BatteryPermission
from ....shared.contracts.energy_budget import EnergyBudget


@dataclass(frozen=True, slots=True)
class BudgetView:
    """EnergyBudget + BatteryPermission + where they came from ("solar", "meter", "meter (...)")."""

    budget: EnergyBudget
    permission: BatteryPermission
    source: str

    @property
    def battery_share(self) -> float:
        """0..1 share of the surplus the house battery still needs (X6)."""
        return min(max(self.budget.battery_share, 0.0), 1.0)

    @property
    def battery_allowed_w(self) -> float:
        """House battery power the car may use (0 unless Solar allowed it)."""
        return max(self.permission.max_discharge_w, 0.0) if self.permission.allowed else 0.0

    @property
    def is_meter(self) -> bool:
        return self.budget.is_meter_fallback
