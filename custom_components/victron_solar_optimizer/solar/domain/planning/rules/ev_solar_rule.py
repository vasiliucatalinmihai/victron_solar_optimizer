"""The car wants solar: surplus to the car instead of export."""

from __future__ import annotations

from ...models.battery_plan import BatteryPlan
from ...models.plan_mode import PlanMode
from ..plan_context import PlanContext
from ..plan_rule import PlanRule


class EvSolarRule(PlanRule):
    """The car wants solar (X2, ``wants_solar`` computed by EV with the effective target, bug B2):
    setpoint 30 W (no export), min SoC hold_ev, battery goal = the EV-day reserve (100 when balancing due).

    hold_ev = clamp(int(soc - 3 - house_deficit*0.5/capacity*100), reserve, 95).
    """

    mode = PlanMode.EV_SOLAR

    def applies(self, ctx: PlanContext) -> bool:
        return ctx.ev.wants_solar

    def build(self, ctx: PlanContext) -> BatteryPlan:
        m = ctx.metrics
        return self._plan(
            ctx, ctx.tuning.normal_setpoint_w, m.hold_ev,
            f"Plan: EV solar - surplus to the car instead of export (~{m.export_w} W), house battery "
            f"aims for {int(m.battery_goal_pct)} % (share {self._share_pct(ctx)} %, room "
            f"{m.room_kwh:.1f} kWh)")
