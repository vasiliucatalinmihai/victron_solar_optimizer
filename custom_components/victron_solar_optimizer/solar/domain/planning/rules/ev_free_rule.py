"""The car charges and the house battery may help."""

from __future__ import annotations

from .....shared.contracts.battery_request import BatteryRequest
from ...models.battery_plan import BatteryPlan
from ...models.plan_mode import PlanMode
from ..plan_context import PlanContext
from ..plan_rule import PlanRule


class EvFreeRule(PlanRule):
    """The car charges and the house battery may help (X3 USE, or PROTECT allowed by the tariff policy).

    Setpoint 30 W (no export), min SoC = the permission floor (the reserve for USE, YAML parity),
    clamped to reserve..95.
    """

    mode = PlanMode.EV_FREE

    def applies(self, ctx: PlanContext) -> bool:
        return ctx.ev.battery_request is BatteryRequest.USE or ctx.protect_allowed

    def build(self, ctx: PlanContext) -> BatteryPlan:
        t = ctx.tuning
        p = ctx.permission
        floor = p.floor_soc_pct if (p.allowed and p.answers is ctx.ev.battery_request) else t.reserve_soc
        min_soc = int(min(max(int(floor), t.reserve_soc), t.hold_cap))
        return self._plan(ctx, t.normal_setpoint_w, min_soc,
                          f"Car charging: no export, house battery may help down to {min_soc} % "
                          f"({p.explanation})")
