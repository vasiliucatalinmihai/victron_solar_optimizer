"""Default: normal ESS."""

from __future__ import annotations

from ...models.battery_plan import BatteryPlan
from ...models.plan_mode import PlanMode
from ..plan_context import PlanContext
from ..plan_rule import PlanRule


class NormalRule(PlanRule):
    """Default: setpoint 30 W, min SoC reserve (always applies; last in the priority order)."""

    mode = PlanMode.NORMAL

    def applies(self, ctx: PlanContext) -> bool:
        return True

    def build(self, ctx: PlanContext) -> BatteryPlan:
        m = ctx.metrics
        t = ctx.tuning
        return self._plan(
            ctx, t.normal_setpoint_w, t.reserve_soc,
            f"Plan: normal ESS (battery share {self._share_pct(ctx)} %, room {m.room_kwh:.1f} kWh, "
            f"surplus left {m.surplus_left_kwh:.1f} kWh)")
