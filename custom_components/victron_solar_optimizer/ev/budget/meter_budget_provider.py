"""Solar module disabled or stale: budget from the meter only (share 1, battery never allowed)."""

from __future__ import annotations

from datetime import datetime

from ...shared.contracts.battery_permission import BatteryPermission
from ...shared.contracts.energy_budget import EnergyBudget
from ...shared.victron.power_flow_reader import PowerFlowReader
from ..domain.models.budget_view import BudgetView
from .budget_provider import EnergyBudgetProvider


class MeterBudgetProvider(EnergyBudgetProvider):
    """Solar module disabled or stale: budget from the meter only.

    ``EnergyBudget.from_meter`` (battery share 1.0: battery first, the car gets export only; no
    forecasts) and ``BatteryPermission.denied(SOLAR_DISABLED)``. EV-only installs run this path.
    """

    SOURCE = "meter"

    def __init__(self, power_flow: PowerFlowReader) -> None:
        self._power_flow = power_flow

    def current(self, now: datetime, source: str | None = None) -> BudgetView:
        soc = self._power_flow.battery_soc_pct()
        return BudgetView(
            budget=EnergyBudget.from_meter(now, soc if soc is not None else 0.0),
            permission=BatteryPermission.denied(now),
            source=source or self.SOURCE,
        )
