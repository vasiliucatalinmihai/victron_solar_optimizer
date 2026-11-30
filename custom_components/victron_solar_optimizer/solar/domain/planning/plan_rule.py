"""One plan mode: when it applies and which setpoint / min SoC it writes."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models.battery_plan import BatteryPlan
from ..models.plan_mode import PlanMode
from .plan_context import PlanContext


class PlanRule(ABC):
    """One plan mode: when it applies and which setpoint / min SoC it writes (spec 1.2 table)."""

    mode: PlanMode

    @abstractmethod
    def applies(self, ctx: PlanContext) -> bool:
        """True if this mode is chosen (the planner asks the rules in priority order)."""

    @abstractmethod
    def build(self, ctx: PlanContext) -> BatteryPlan:
        """The plan of this mode."""

    def _plan(self, ctx: PlanContext, setpoint_w: int, min_soc: int, reason: str) -> BatteryPlan:
        m = ctx.metrics
        return BatteryPlan(
            mode=self.mode,
            setpoint_w=int(setpoint_w),
            min_soc_pct=int(min_soc),
            battery_goal_pct=m.battery_goal_pct,
            battery_share=m.share,
            export_w=m.export_w if self.mode is PlanMode.EXPORT else 0,
            reason=reason,
            inputs=m.as_inputs(),
        )

    @staticmethod
    def _share_pct(ctx: PlanContext) -> int:
        return int(round(ctx.metrics.share * 100))
