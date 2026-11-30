"""Chooses the plan mode: the first rule that applies, in the spec's priority order."""

from __future__ import annotations

from collections.abc import Sequence

from ..models.battery_plan import BatteryPlan
from .plan_context import PlanContext
from .plan_rule import PlanRule
from .rules.balancing_rule import BalancingRule
from .rules.ev_free_rule import EvFreeRule
from .rules.ev_grid_rule import EvGridRule
from .rules.ev_solar_rule import EvSolarRule
from .rules.export_rule import ExportRule
from .rules.night_rule import NightRule
from .rules.normal_rule import NormalRule


class BatteryPlanner:
    """Chooses the plan mode: the first rule that applies, in the spec's priority order.

    Default order: balancing, ev_grid, ev_free, night, ev_solar, export, normal.
    """

    def __init__(self, rules: Sequence[PlanRule] | None = None) -> None:
        self._rules = tuple(rules) if rules is not None else self.default_rules()
        if not self._rules:
            raise ValueError("BatteryPlanner needs at least one rule")

    @staticmethod
    def default_rules() -> tuple[PlanRule, ...]:
        return (BalancingRule(), EvGridRule(), EvFreeRule(), NightRule(), EvSolarRule(),
                ExportRule(), NormalRule())

    @property
    def rules(self) -> tuple[PlanRule, ...]:
        return self._rules

    def plan(self, ctx: PlanContext) -> BatteryPlan:
        for rule in self._rules:
            if rule.applies(ctx):
                return rule.build(ctx)
        return self._rules[-1].build(ctx)
