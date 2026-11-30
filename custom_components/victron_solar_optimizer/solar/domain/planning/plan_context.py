"""Everything a PlanRule needs to decide and build a plan."""

from __future__ import annotations

from dataclasses import dataclass

from ....shared.contracts.battery_permission import BatteryPermission
from ....shared.contracts.battery_request import BatteryRequest
from ....shared.contracts.ev_demand import EvDemand
from ....shared.models.tariff import Tariff
from ..models.corrected_forecast import CorrectedForecast
from ..models.solar_controls import SolarControls
from ..models.solar_memory import SolarMemory
from ..models.solar_snapshot import SolarSnapshot
from ..models.system_limits import SystemLimits
from ..solar_tuning import SolarTuning
from .plan_metrics import PlanMetrics


@dataclass(frozen=True, slots=True)
class PlanContext:
    """Everything a PlanRule needs: inputs, the computed metrics and the battery permission.

    ``ev`` is the demand as Solar uses it (stale -> absent, shadow rule applied by BudgetPublisher).
    """

    snapshot: SolarSnapshot
    forecast: CorrectedForecast
    ev: EvDemand
    permission: BatteryPermission
    controls: SolarControls
    memory: SolarMemory
    limits: SystemLimits
    tariff: Tariff
    tuning: SolarTuning
    metrics: PlanMetrics

    @property
    def protect_allowed(self) -> bool:
        """The car grid-charges and Economics allowed the battery (tariff policy)."""
        return (self.ev.battery_request is BatteryRequest.PROTECT
                and self.permission.answers is BatteryRequest.PROTECT and self.permission.allowed)
