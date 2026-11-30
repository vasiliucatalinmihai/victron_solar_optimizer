"""Balancing grid charge (started at sunset): charge the battery from the grid to full."""

from __future__ import annotations

from ...models.battery_plan import BatteryPlan
from ...models.plan_mode import PlanMode
from ..plan_context import PlanContext
from ..plan_rule import PlanRule


class BalancingRule(PlanRule):
    """Balancing grid charge (``memory.balancing_active``, started at sunset): setpoint 3000 W, min SoC reserve.

    The YAML plan stopped without writing while balancing; re-asserting the sunset values is the
    same effect. Ended by the full-charge detection or at predawn.
    """

    mode = PlanMode.BALANCING

    def applies(self, ctx: PlanContext) -> bool:
        return ctx.memory.balancing_active

    def build(self, ctx: PlanContext) -> BatteryPlan:
        t = ctx.tuning
        days = ctx.metrics.days_since_full
        since = f"{days} days since full" if days is not None else "no full charge recorded"
        return self._plan(ctx, t.grid_charge_setpoint_w, t.reserve_soc,
                          f"Balancing: charging from the grid to full ({since}, SoC "
                          f"{ctx.metrics.soc:.0f} %)")
