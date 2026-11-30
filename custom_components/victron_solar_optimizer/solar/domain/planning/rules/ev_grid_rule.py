"""The car charges from the grid: hold the house battery just below its SoC."""

from __future__ import annotations

from .....shared.contracts.battery_request import BatteryRequest
from ...models.battery_plan import BatteryPlan
from ...models.plan_mode import PlanMode
from ..plan_context import PlanContext
from ..plan_rule import PlanRule


class EvGridRule(PlanRule):
    """The car charges from the grid (X1, PROTECT) and the battery is not allowed: setpoint 30 W, min SoC hold_grid.

    hold_grid = clamp(int(soc - 3), reserve, 95).
    """

    mode = PlanMode.EV_GRID

    def applies(self, ctx: PlanContext) -> bool:
        return ctx.ev.battery_request is BatteryRequest.PROTECT and not ctx.protect_allowed

    def build(self, ctx: PlanContext) -> BatteryPlan:
        hold = ctx.metrics.hold_grid
        return self._plan(ctx, ctx.tuning.normal_setpoint_w, hold,
                          f"EV charging from the grid: house battery held at {hold} %")
