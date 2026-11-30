"""One full planning pass: correct the forecast, compute the metrics, decide the permission, plan."""

from __future__ import annotations

from dataclasses import dataclass

from ....shared.contracts.battery_permission import BatteryPermission
from ....shared.contracts.ev_demand import EvDemand
from ....shared.models.tariff import Tariff
from ..models.battery_plan import BatteryPlan
from ..models.solar_controls import SolarControls
from ..models.solar_forecast import SolarForecast
from ..models.solar_memory import SolarMemory
from ..models.solar_snapshot import SolarSnapshot
from ..models.system_limits import SystemLimits
from ..solar_tuning import SolarTuning
from .battery_planner import BatteryPlanner
from .economics import Economics, OvernightOutlook
from .forecast_corrector import ForecastCorrector
from .plan_context import PlanContext
from .plan_metrics import PlanMetricsCalculator


@dataclass(frozen=True, slots=True)
class PlanResult:
    """The plan with its context, the battery permission and the overnight outlook."""

    ctx: PlanContext
    plan: BatteryPlan
    permission: BatteryPermission
    outlook: OvernightOutlook


class PlanEngine:
    """One full planning pass: correct the forecast, compute the metrics, decide the permission, plan.

    Pure: the controller gathers the inputs and applies the result.
    """

    def __init__(self, tuning: SolarTuning, planner: BatteryPlanner | None = None,
                 economics: Economics | None = None, corrector: ForecastCorrector | None = None,
                 metrics: PlanMetricsCalculator | None = None) -> None:
        self._t = tuning
        self._planner = planner or BatteryPlanner()
        self._economics = economics or Economics(tuning)
        self._corrector = corrector or ForecastCorrector(tuning)
        self._metrics = metrics or PlanMetricsCalculator(tuning)

    @property
    def tuning(self) -> SolarTuning:
        return self._t

    @property
    def economics(self) -> Economics:
        return self._economics

    def evaluate(self, snapshot: SolarSnapshot, raw: SolarForecast, ev: EvDemand,
                 controls: SolarControls, memory: SolarMemory, limits: SystemLimits,
                 tariff: Tariff) -> PlanResult:
        forecast = self._corrector.correct(raw, memory, snapshot.mppt_yield_today_kwh)
        metrics = self._metrics.compute(snapshot, forecast, ev.wants_solar, controls, memory, limits)
        permission = self._economics.decide(ev, forecast, snapshot, metrics, limits, tariff,
                                            controls.ev_battery_policy, memory.balancing_active)
        ctx = PlanContext(snapshot=snapshot, forecast=forecast, ev=ev, permission=permission,
                          controls=controls, memory=memory, limits=limits, tariff=tariff,
                          tuning=self._t, metrics=metrics)
        plan = self._planner.plan(ctx)
        outlook = self._economics.outlook(snapshot, forecast, metrics, limits)
        return PlanResult(ctx=ctx, plan=plan, permission=permission, outlook=outlook)
