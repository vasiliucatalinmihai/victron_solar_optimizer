"""PlanPresenter: sensor state and attribute keys."""

from __future__ import annotations

import asyncio

from custom_components.victron_solar_optimizer.solar.controllers.plan_presenter import PlanPresenter
from tests.solar.controllers.solar_stack import SolarStack

PLAN_KEYS = {"setpoint_w", "min_soc", "battery_goal", "battery_share", "export_w", "reason", "inputs",
             "would_write", "last_write", "next_plan", "ev_demand", "permission", "replan_log"}


class TestPresenter:
    def test_plan_attributes(self) -> None:
        s = SolarStack(soc=100)
        s.signals.sample()
        asyncio.run(s.battery.async_plan("test"))
        b = s.battery
        state, attrs = PlanPresenter.plan(b.last_result, b.last_apply, b.last_write,
                                          b.last_permission, b.replan_log, b.next_plan(s.clock.now()))
        assert state == "export"
        assert PLAN_KEYS <= set(attrs)
        assert attrs["would_write"] and attrs["replan_log"][-1]["reason"] == "test"
        assert attrs["permission"]["reason"] == "no_request"

    def test_empty(self) -> None:
        state, attrs = PlanPresenter.plan(None, None, None, None, [], None)
        assert state is None and attrs == {"next_plan": None}
        assert PlanPresenter.budget(None) == (None, {})

    def test_budget_and_calibration(self) -> None:
        s = SolarStack()
        s.signals.sample()
        asyncio.run(s.battery.async_plan("test"))
        state, attrs = PlanPresenter.budget(s.battery.last_budget)
        assert state == s.battery.last_budget.pv_left_today_kwh and "surplus_tomorrow_kwh" in attrs
        pv, cal = PlanPresenter.calibration(s.repo.memory)
        assert pv == 1.0 and cal["history"] == []
