"""BatteryPlanner: priority order balancing > ev_grid > ev_free > night > ev_solar > export > normal."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest
from custom_components.victron_solar_optimizer.solar.domain.models.plan_mode import PlanMode
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.planning.battery_planner import BatteryPlanner
from custom_components.victron_solar_optimizer.solar.domain.planning.rules.normal_rule import NormalRule
from tests.solar.solar_builders import NOON, at, car, evaluate, snapshot

BALANCING = SolarMemory(balancing_active=True, last_full_charge=NOON - timedelta(days=6))
FULL = snapshot(soc=100)          # would export


class TestPriority:
    def test_default_order(self) -> None:
        modes = [r.mode for r in BatteryPlanner().rules]
        assert modes == [PlanMode.BALANCING, PlanMode.EV_GRID, PlanMode.EV_FREE, PlanMode.NIGHT,
                         PlanMode.EV_SOLAR, PlanMode.EXPORT, PlanMode.NORMAL]
        assert "ev_hold" not in {m.value for m in PlanMode}          # B1

    @pytest.mark.parametrize(("kw", "mode"), [
        ({"memory": BALANCING, "ev": car(battery_request=BatteryRequest.PROTECT)}, PlanMode.BALANCING),
        ({"ev": car(battery_request=BatteryRequest.PROTECT, wants_solar=True)}, PlanMode.EV_GRID),
        ({"ev": car(battery_request=BatteryRequest.USE, wants_solar=True)}, PlanMode.EV_FREE),
        ({"snap": snapshot(now=at(20), soc=100), "ev": car(wants_solar=True, published_at=at(20))},
         PlanMode.NIGHT),
        ({"snap": FULL, "ev": car(wants_solar=True)}, PlanMode.EV_SOLAR),
        ({"snap": FULL}, PlanMode.EXPORT),
        ({"snap": snapshot(soc=30, pv15=500, pv60=500)}, PlanMode.NORMAL),
    ])
    def test_first_matching_rule_wins(self, kw: dict, mode: PlanMode) -> None:
        assert evaluate(**kw).plan.mode is mode

    def test_ev_grid_beats_night(self) -> None:
        plan = evaluate(snap=snapshot(now=at(21), soc=70.9),
                        ev=car(battery_request=BatteryRequest.PROTECT, published_at=at(21))).plan
        assert plan.mode is PlanMode.EV_GRID and plan.min_soc_pct == 67   # sunset hold, 95 cap (B7)

    def test_custom_rules(self) -> None:
        planner = BatteryPlanner([NormalRule()])
        assert planner.plan(evaluate(snap=FULL).ctx).mode is PlanMode.NORMAL

    def test_needs_a_rule(self) -> None:
        with pytest.raises(ValueError):
            BatteryPlanner([])


class TestPlanFields:
    def test_inputs_and_share(self) -> None:
        plan = evaluate().plan
        assert {"k", "pv_left_kwh", "share", "hold_grid", "export_w"} <= set(plan.inputs)
        assert 0 <= plan.battery_share <= 1
        assert set(plan.summary()) == {"mode", "setpoint_w", "min_soc", "reason"}
