"""Publishes EnergyBudget and BatteryPermission and provides the latest EvDemand as Solar uses it."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from ...shared.bus.message_bus import MessageBus
from ...shared.contracts.battery_permission import BatteryPermission
from ...shared.contracts.energy_budget import EnergyBudget
from ...shared.contracts.ev_demand import EvDemand
from ..domain.models.plan_mode import PlanMode
from ..domain.planning.plan_engine import PlanResult
from ..domain.solar_tuning import SolarTuning


class BudgetPublisher:
    """Publishes EnergyBudget and BatteryPermission and provides the latest EvDemand as Solar uses it.

    - ``latest_demand``: the latest EvDemand on the bus; missing or older than 3 min ->
      ``EvDemand.absent()`` (Solar-only behaviour). Shadow rule: a live (non-dry-run) Solar ignores
      the intents of a dry-run demand (``without_intents()``); measured fields are always used.
    - ``publish``: EnergyBudget first, then BatteryPermission (architecture 1.3/1.4).
    Pure (the bus is pure): no Home Assistant imports.
    """

    def __init__(self, bus: MessageBus, tuning: SolarTuning) -> None:
        self._bus = bus
        self._t = tuning
        self._last_budget: EnergyBudget | None = None
        self._last_permission: BatteryPermission | None = None

    @property
    def last_budget(self) -> EnergyBudget | None:
        return self._last_budget

    @property
    def last_permission(self) -> BatteryPermission | None:
        return self._last_permission

    # --- demand ------------------------------------------------------------------------------
    def measured_demand(self, now: datetime) -> EvDemand:
        """Latest fresh demand (intents untouched), else absent: for the measured fields."""
        demand = self._bus.latest(EvDemand)
        if demand is None or not demand.is_fresh(now):
            return EvDemand.absent(now)
        return demand

    def effective(self, demand: EvDemand, solar_dry_run: bool) -> EvDemand:
        """Shadow rule applied to one demand."""
        if demand.dry_run and not solar_dry_run:
            return demand.without_intents()
        return demand

    def latest_demand(self, now: datetime, solar_dry_run: bool) -> EvDemand:
        return self.effective(self.measured_demand(now), solar_dry_run)

    def on_demand(self, cb: Callable[[EvDemand], None]) -> Callable[[], None]:
        return self._bus.subscribe(EvDemand, cb)

    # --- budget ------------------------------------------------------------------------------
    def build_budget(self, result: PlanResult, now: datetime) -> EnergyBudget:
        ctx = result.ctx
        m = ctx.metrics
        t = self._t
        cap = ctx.limits.battery_kwh
        # B18: on balancing days the battery aims for 100 %, so the car gets less (plan parity)
        goal = 100.0 if m.balancing_due else float(ctx.controls.ev_day_reserve_pct)
        need_today = max(goal - m.soc, 0.0) / 100 * cap
        surplus_today = (max(m.pv_left_kwh - m.house_dc_kw * m.sun_h_left - need_today, 0.0)
                         if m.sun_h_left > 0 else 0.0)
        pv_t = ctx.forecast.pv_tomorrow_kwh
        cons_t = ctx.forecast.consumption_tomorrow_kwh
        surplus_t: float | None = None
        if pv_t is not None:
            day_h = ctx.snapshot.sun.duration.total_seconds() / 3600
            sunrise_soc = t.assumed_sunrise_soc if m.sun_up else result.outlook.soc_at_sunrise_pct
            need_t = max(float(ctx.controls.ev_day_reserve_pct) - sunrise_soc, 0.0) / 100 * cap
            surplus_t = round(max(pv_t - (cons_t or 0.0) * day_h / 24 - need_t, 0.0), 2)
        planned = m.export_w if result.plan.mode in (PlanMode.EXPORT, PlanMode.EV_SOLAR) else 0
        return EnergyBudget(
            published_at=now,
            valid_until=now + EnergyBudget.VALIDITY,
            plan_mode=result.plan.mode.value,
            battery_share=m.share,
            house_soc_pct=m.soc,
            ev_day_battery_goal_pct=goal,
            pv_left_today_kwh=round(m.pv_left_kwh, 2),
            surplus_left_today_kwh=round(surplus_today, 2),
            pv_tomorrow_kwh=round(pv_t, 2) if pv_t is not None else None,
            consumption_tomorrow_kwh=round(cons_t, 2) if cons_t is not None else None,
            surplus_tomorrow_kwh=surplus_t,
            planned_export_w=float(planned),
        )

    def publish(self, result: PlanResult, now: datetime) -> tuple[EnergyBudget, BatteryPermission]:
        budget = self.build_budget(result, now)
        permission = result.permission
        self._last_budget = budget
        self._last_permission = permission
        self._bus.publish(budget)
        self._bus.publish(permission)
        return budget, permission
