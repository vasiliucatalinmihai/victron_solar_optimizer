"""EvController end to end on fakes: dry run, writes, Plug & Charge, Off, faults, demand, status."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest

from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest
from custom_components.victron_solar_optimizer.shared.contracts.energy_budget import EnergyBudget
from custom_components.victron_solar_optimizer.shared.contracts.ev_demand import EvDemand
from tests.ev.ev_fakes import SETTINGS, EvSystem
from tests.fakes.builders import TZ, budget

NOON = datetime(2026, 6, 15, 12, 0, tzinfo=TZ)
S = SETTINGS


def system(mode: str = "auto", dry: bool = False, **plug) -> EvSystem:  # noqa: ANN003
    ev = EvSystem(NOON)
    ev.car_plugged(**plug)
    ev.flow()
    ev.registry.set("charge_mode", mode)
    ev.registry.set("ev_dry_run", dry)
    ev.controller.activate()
    ev.scheduler.drop_tasks()       # the "start" tick is run explicitly by the tests
    ev.scheduler.timers.clear()
    return ev


class TestLifecycle:
    def test_no_tick_before_activate(self) -> None:
        ev = EvSystem(NOON)
        ev.car_plugged()
        assert ev.tick() is None and ev.hass.services.calls == []

    def test_activate_registers_and_spawns_first_tick(self) -> None:
        ev = EvSystem(NOON)
        ev.controller.activate()
        assert ev.scheduler.intervals[0][0] == timedelta(seconds=30)
        assert set(ev.scheduler.changes[0][0]) == set(S.watched_entities())
        assert len(ev.scheduler.tasks) == 1
        ev.scheduler.drop_tasks()
        ev.controller.stop()
        assert ev.scheduler.intervals == [] and ev.scheduler.changes == []

    def test_early_tick_is_debounced(self) -> None:
        ev = system()
        ev.controller.request_tick("a")
        ev.controller.request_tick("b")
        assert len(ev.scheduler.timers) == 1 and ev.scheduler.timers[0][0] == timedelta(seconds=2)
        ev.scheduler.fire_timers(NOON)
        assert len(ev.scheduler.tasks) == 1
        asyncio.run(ev.scheduler.run_tasks())
        assert ev.demand.last is not None and ev.demand.last.reason == "b"


class TestDryRun:
    def test_dry_run_never_calls_services(self) -> None:
        ev = system(mode="now_grid", dry=True)
        ctx = ev.tick()
        assert ev.hass.services.calls == []
        assert ctx.would_write == ["set_current=25", "switch=on"]
        status = ev.sinks["ev_status"]
        assert status.state == "grid"
        assert status.attributes["reason"] == "DRY RUN - Start grid charge at 25 A - Now mode"
        assert status.attributes["would_write"] == ["set_current=25", "switch=on"]

    def test_dry_run_is_default_until_restored(self) -> None:
        ev = EvSystem(NOON)
        assert ev.controls.read().dry_run is True


class TestWrites:
    def test_grid_start_sets_current_waits_then_switches_on(self) -> None:
        ev = system(mode="now_grid")
        ctx = ev.tick()
        assert ev.calls() == [
            ("number", "set_value", {"entity_id": S.charger_max_current, "value": 25}),
            ("switch", "turn_on", {"entity_id": S.charger_switch}),
        ]
        assert ev.sleeps == [2.0] and ctx.written == ["set_current=25", "switch=on"]

    def test_solar_start_and_rate_limited_adjust(self) -> None:
        ev = system(mode="auto")
        ev.bus.publish(budget(published_at=NOON, battery_share=0.0))   # battery full: all surplus
        ev.flow(pv=4000, grid=-3000, bat=0, cons=500)        # 3000 W export -> headroom 3000
        ev.tick()
        assert ev.calls() == [
            ("number", "set_value", {"entity_id": S.charger_max_current, "value": 13}),
            ("switch", "turn_on", {"entity_id": S.charger_switch}),
        ]
        ev.hass.services.calls.clear()
        # running for 1 min at 13 A, limit changed 1 min ago, more sun -> want more but rate limited
        ev.clock.advance(timedelta(minutes=1))
        ev.set(S.charger_switch, "on")
        ev.set(S.charger_max_current, 13, {"min": 6, "max": 32})
        ev.set(S.charger_power, 3000, {"unit_of_measurement": "W"})
        ev.flow(pv=6000, grid=-700, bat=0, cons=3100)        # ev 3000 + export 700, house 100 (cap 3800)
        ctx = ev.tick()
        assert ctx.decision.target_amps == 16 and ev.calls() == []
        ev.clock.advance(timedelta(minutes=3))              # limit changed 3 min ago: allowed
        ev.tick()
        assert ev.calls() == [("number", "set_value", {"entity_id": S.charger_max_current, "value": 16})]

    def test_unplugged_with_switch_on_switches_off_b12(self) -> None:
        ev = system(mode="auto", status="available", switch="on")
        ev.set(S.car_plugged, "off")
        ev.tick()
        assert ev.calls() == [("switch", "turn_off", {"entity_id": S.charger_switch})]

    def test_bounded_start_retries_and_fault_notification_b11(self) -> None:
        ev = system(mode="now_grid", limit=25)
        for _ in range(5):
            ev.tick()
            ev.clock.advance(timedelta(seconds=30))
        turn_ons = [c for c in ev.calls() if c[1] == "turn_on"]
        assert len(turn_ons) == 3
        assert [n.tag for n in ev.notify.sent] == ["ev_charger_fault"]
        status = ev.sinks["ev_status"].attributes
        assert status["timers"]["start_attempts"] == 3 and status["skipped"]


class TestPlugAndCharge:
    def test_only_on_mode_or_dry_run_change(self) -> None:
        ev = system(mode="auto", soc=85)
        ev.tick()
        assert ev.calls() == []                           # plain ticks never touch P&C
        ev.registry.set("charge_mode", "now_grid")
        ev.scheduler.drop_tasks()
        ev.tick()
        assert ("switch", "turn_on", {"entity_id": S.charger_autostart}) in ev.calls()
        ev.hass.services.calls.clear()
        ev.set(S.charger_autostart, "on")
        ev.tick()
        assert not [c for c in ev.calls() if c[2].get("entity_id") == S.charger_autostart]

    def test_off_mode_resets_current_once_and_is_hands_off(self) -> None:
        ev = system(mode="auto", soc=50, switch="on", limit=10)
        ev.registry.set("charge_mode", "off")
        ev.scheduler.drop_tasks()
        ctx = ev.tick()
        assert ctx.decision.kind.value == "off"
        assert ev.calls() == [
            ("switch", "turn_on", {"entity_id": S.charger_autostart}),
            ("number", "set_value", {"entity_id": S.charger_max_current, "value": 25}),
        ]
        ev.hass.services.calls.clear()
        ev.tick()
        assert ev.calls() == []


class TestDemand:
    def test_protect_when_grid_charging(self) -> None:
        ev = system(mode="now_grid", dry=True)
        ev.tick()
        d = ev.bus.latest(EvDemand)
        assert d is not None and d.battery_request is BatteryRequest.PROTECT and d.dry_run
        assert d.connected and not d.wants_solar and d.max_power_w == 25 * 230

    def test_use_when_charging_in_now_battery(self) -> None:
        ev = system(mode="now_battery", switch="on", limit=25)
        ev.set(S.charger_power, 5000, {"unit_of_measurement": "W"})
        ev.tick()
        assert ev.bus.latest(EvDemand).battery_request is BatteryRequest.USE

    def test_wants_solar(self) -> None:
        ev = system(mode="solar_only", soc=50)
        ev.tick()
        d = ev.bus.latest(EvDemand)
        assert d.wants_solar and d.battery_request is BatteryRequest.NONE
        assert d.energy_needed_kwh == (80 - 50) * 0.36


class TestBudget:
    def test_meter_fallback_without_solar(self) -> None:
        ev = system(mode="auto")
        ctx = ev.tick()
        assert ctx.budget.source == "meter (no solar budget)" and ctx.budget.battery_share == 1.0

    def test_solar_budget_and_stale(self) -> None:
        ev = system(mode="auto")
        ev.bus.publish(budget(published_at=NOON, battery_share=0.25))
        assert ev.tick().budget.source == "solar"
        ev.clock.advance(EnergyBudget.VALIDITY + timedelta(seconds=1))
        assert ev.tick().budget.source == "meter (solar budget stale)"


class TestSessionAndSoc:
    def test_energy_and_soc_estimate(self) -> None:
        ev = system(mode="now_grid", switch="on", limit=25, soc=50)
        ev.set(S.charger_power, 3600, {"unit_of_measurement": "W"})
        ev.flow(pv=0, grid=4100, bat=0, cons=4100)
        ev.tick()
        ev.clock.advance(timedelta(seconds=30))
        ctx = ev.tick()
        assert ev.repo.memory.energy_today_kwh == pytest.approx(0.03)
        assert ctx.soc_est == pytest.approx(50 + 0.03 / 0.36)
        session = ev.sinks["ev_session"]
        assert session.state == 0.03 and session.attributes["grid_pct"] == 100

    def test_zero_soc_reading_ignored(self) -> None:
        ev = system(mode="auto", soc=50)
        ev.tick()
        ev.set(S.car_soc, 0)
        ev.clock.advance(timedelta(seconds=30))
        assert ev.tick().soc_est == 50
        ev.set(S.car_soc, 48)
        ev.clock.advance(timedelta(seconds=30))
        assert ev.tick().soc_est == 48 and ev.repo.memory.used_today_pct == 2.0


class TestScheduledMode:
    def test_plan_reported_and_published(self) -> None:
        from datetime import datetime as _dt
        from datetime import timedelta as _td
        t0 = _dt(2026, 6, 15, 11, 0, tzinfo=TZ)
        ev = EvSystem(t0)
        ev.car_plugged(soc=50)
        ev.flow(pv=0, cons=500)
        ready = t0 + _td(hours=20)
        ev.registry.set("charge_mode", "scheduled")
        ev.registry.set("schedule_ready_at", ready)
        ev.registry.set("schedule_target_soc", 90.0)
        ev.registry.set("ev_dry_run", True)
        ev.controller.activate()
        ev.scheduler.drop_tasks()
        ev.scheduler.timers.clear()
        ctx = ev.tick()
        sink = ev.sinks["ev_schedule"]
        assert sink.state is not None and sink.state < ready
        assert sink.attributes["active"] and sink.attributes["target_soc"] == 90.0
        assert ctx.effective_target == 90.0
        demand = ev.demand.last
        assert demand.deadline == ready and demand.charge_start == sink.state
        assert demand.wants_solar and demand.effective_target_soc_pct == 90.0
