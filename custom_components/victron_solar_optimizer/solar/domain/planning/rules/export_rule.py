"""Export the planned surplus."""

from __future__ import annotations

from ...models.battery_plan import BatteryPlan
from ...models.plan_mode import PlanMode
from ..plan_context import PlanContext
from ..plan_rule import PlanRule


class ExportRule(PlanRule):
    """Export the planned surplus (sun up and export_w >= 100 W): setpoint -export_w, min SoC hold_min.

    export_w is floored to 100 W steps; hold_min = clamp(floor5(soc - 3 - deficit*0.5/capacity*100),
    reserve, 95).
    """

    mode = PlanMode.EXPORT

    def applies(self, ctx: PlanContext) -> bool:
        m = ctx.metrics
        return m.sun_up and m.export_w >= ctx.tuning.min_export_w

    def build(self, ctx: PlanContext) -> BatteryPlan:
        m = ctx.metrics
        return self._plan(
            ctx, -m.export_w, m.hold_min,
            f"Plan: export {m.export_w} W (PV ~{m.p_ref_kw:.1f} kW, house {m.house_hour_kw:.1f} kW, "
            f"battery share {self._share_pct(ctx)} %, room {m.room_kwh:.1f} kWh)")
