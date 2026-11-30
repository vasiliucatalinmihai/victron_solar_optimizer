"""Sun down: normal ESS."""

from __future__ import annotations

from ...models.battery_plan import BatteryPlan
from ...models.plan_mode import PlanMode
from ..plan_context import PlanContext
from ..plan_rule import PlanRule


class NightRule(PlanRule):
    """Sun down (after sunset or before sunrise): setpoint 30 W, min SoC reserve.

    The reason text always matches the mode (bug B3: the YAML showed "Normal ESS" pre-dawn).
    """

    mode = PlanMode.NIGHT

    def applies(self, ctx: PlanContext) -> bool:
        return not ctx.metrics.sun_up

    def build(self, ctx: PlanContext) -> BatteryPlan:
        t = ctx.tuning
        return self._plan(ctx, t.normal_setpoint_w, t.reserve_soc, "Sun down, normal ESS")
