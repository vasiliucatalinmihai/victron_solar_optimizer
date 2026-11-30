"""BatteryController on fakes: dry run, live writes, debounced re-plan, heartbeat, ticks."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from custom_components.victron_solar_optimizer.shared.contracts.battery_permission import BatteryPermission
from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest
from custom_components.victron_solar_optimizer.shared.contracts.energy_budget import EnergyBudget
from custom_components.victron_solar_optimizer.solar.controllers.battery_controller import SolarControlKeys
from custom_components.victron_solar_optimizer.solar.domain.models.ev_battery_policy import EvBatteryPolicy
from custom_components.victron_solar_optimizer.solar.domain.models.plan_mode import PlanMode
from tests.fakes.fake_bus_recorder import FakeBusRecorder
from tests.solar.controllers.solar_stack import MIN_SOC, SETPOINT, SolarStack
from tests.solar.solar_builders import at, car


def plan(stack: SolarStack, reason: str = "test", heartbeat: bool = False):  # noqa: ANN201
    stack.signals.sample()
    return asyncio.run(stack.battery.async_plan(reason, heartbeat=heartbeat))


class TestPlanAndApply:
    def test_dry_run_never_writes_but_reports(self) -> None:
        s = SolarStack(soc=100)
        rec = FakeBusRecorder(s.bus, EnergyBudget, BatteryPermission)
        result = plan(s)
        assert result is not None and result.plan.mode is PlanMode.EXPORT
        assert s.hass.services.calls == []
        assert s.battery.last_apply.would_write == {SETPOINT: -2300.0, MIN_SOC: 95.0}
        assert s.battery.last_write is None
        assert len(rec.messages(EnergyBudget)) == 1 and len(rec.messages(BatteryPermission)) == 1

    def test_live_writes(self) -> None:
        s = SolarStack(soc=100)
        s.live()
        plan(s)
        assert s.writes() == [(SETPOINT, -2300.0), (MIN_SOC, 95.0)]
        assert s.battery.last_write is not None
        assert s.battery.replan_log[-1].mode == "export"

    def test_controls_read_from_registry(self) -> None:
        s = SolarStack()
        s.registry.set(SolarControlKeys.EV_BATTERY_POLICY, "tariff")
        s.registry.set(SolarControlKeys.EV_DAY_RESERVE, 70.0)
        c = s.battery.controls()
        assert c.ev_battery_policy is EvBatteryPolicy.TARIFF and c.ev_day_reserve_pct == 70 and c.dry_run

    def test_listener_called(self) -> None:
        s = SolarStack()
        calls = []
        s.battery.add_listener(lambda: calls.append(1))
        plan(s)
        assert calls == [1]

    def test_failure_is_contained(self) -> None:
        s = SolarStack()
        s.forecast.read = lambda: (_ for _ in ()).throw(RuntimeError("vrm down"))  # type: ignore[method-assign]
        assert asyncio.run(s.battery.async_plan("x")) is None


class TestTriggers:
    def test_demand_change_debounced_replan(self) -> None:
        s = SolarStack()
        s.battery.start()
        plan(s)
        s.bus.publish(car(published_at=at(12), battery_request=BatteryRequest.PROTECT, reason="grid start"))
        s.bus.publish(car(published_at=at(12), battery_request=BatteryRequest.PROTECT, reason="again"))
        assert len(s.scheduler.active("later")) == 1                   # debounced
        assert s.scheduler.fire_later() == 1
        results = asyncio.run(s.scheduler.run_spawned())
        assert results[0].plan.mode is PlanMode.EV_GRID
        assert s.battery.replan_log[-1].reason == "car: grid start"

    def test_same_plan_key_no_replan(self) -> None:
        s = SolarStack()
        s.battery.start()
        plan(s)                                                         # absent demand key
        d = car(published_at=at(12), connected=False, wants_solar=False)
        s.bus.publish(d)
        s.scheduler.fire_later()
        asyncio.run(s.scheduler.run_spawned())
        s.bus.publish(d)                                                # unchanged key
        assert s.scheduler.active("later") == []

    def test_tick_only_while_sun_up(self) -> None:
        s = SolarStack()
        s.battery.start()
        tick = s.scheduler.active("at_minutes")[0]
        assert tick.arg == (0, 15, 30, 45)
        tick.cb(at(12))
        tick.cb(at(20))
        assert len(s.scheduler.spawned) == 1
        s.scheduler.close_spawned()

    def test_heartbeat_publishes_without_applying_same_mode(self) -> None:
        s = SolarStack(now=at(21), soc=70, pv_w=0)
        s.live()
        plan(s)
        assert s.battery.last_plan.mode is PlanMode.NIGHT
        s.hass.services.calls.clear()
        s.hass.states.set(MIN_SOC, "25")                                  # someone changed it
        rec = FakeBusRecorder(s.bus, EnergyBudget)
        s.clock.advance(timedelta(minutes=30))
        s.battery.start()
        s.scheduler.active("every")[0].cb(s.clock.now())               # watch -> heartbeat
        asyncio.run(s.scheduler.run_spawned())
        assert len(rec.messages(EnergyBudget)) == 1
        assert s.writes() == []                                          # night hold untouched

    def test_heartbeat_applies_when_mode_changes(self) -> None:
        s = SolarStack(now=at(21), soc=70, pv_w=0)
        s.live()
        plan(s)
        s.registry.set(SolarControlKeys.EV_BATTERY_POLICY, "hold")
        s.bus.publish(car(published_at=at(21), battery_request=BatteryRequest.PROTECT))
        result = plan(s, heartbeat=True)
        assert result.plan.mode is PlanMode.EV_GRID and s.writes() == [(MIN_SOC, 67.0)]

    def test_stop_cancels(self) -> None:
        s = SolarStack()
        s.battery.start()
        s.battery.request_replan("x")
        s.battery.stop()
        assert all(not j.active for j in s.scheduler.jobs)

    def test_next_plan(self) -> None:
        s = SolarStack()
        assert s.battery.next_plan(at(12, 7)) == at(12, 15)
        assert s.battery.next_plan(at(16, 50)) == at(6, 0, day_offset=1)   # predawn
