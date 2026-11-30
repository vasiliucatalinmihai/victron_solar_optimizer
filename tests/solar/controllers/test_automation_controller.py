"""SolarAutomationController: full charge (no direct write, B6), sunset balancing, predawn, calibration."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta

import pytest

from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest
from custom_components.victron_solar_optimizer.solar.domain.models.plan_mode import PlanMode
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from tests.solar.controllers.solar_stack import MIN_SOC, SETPOINT, SolarStack
from tests.solar.solar_builders import at, car


class TestFullCharge:
    def test_full_records_clears_balancing_and_replans_without_writing(self) -> None:
        mem = SolarMemory(last_full_charge=at(12, day_offset=-6), balancing_active=True, migrated=True)
        s = SolarStack(now=at(22), soc=99.0, pv_w=0, memory=mem)
        s.live()
        s.set_states(soc=99.0, soc_changed=at(21, 25))
        assert s.automation.check_full(at(22))
        assert s.repo.memory.last_full_charge == at(22) and not s.repo.memory.balancing_active
        assert s.hass.services.calls == []                               # B6: no direct write
        assert len(s.scheduler.active("later")) == 1                     # debounced re-plan

    def test_ev_hold_kept_after_balancing_ends(self) -> None:
        """B6: the re-plan after the full charge keeps the EV grid hold (YAML wrote 30/20)."""
        mem = SolarMemory(last_full_charge=at(12, day_offset=-6), balancing_active=True, migrated=True)
        s = SolarStack(now=at(22), soc=99.0, pv_w=0, memory=mem)
        s.live()
        s.set_states(soc=99.0, soc_changed=at(21, 25))
        s.bus.publish(car(published_at=at(22), battery_request=BatteryRequest.PROTECT))
        s.automation.check_full(at(22))
        s.scheduler.fire_later()
        result = asyncio.run(s.scheduler.run_spawned())[0]
        assert result.plan.mode is PlanMode.EV_GRID and result.plan.min_soc_pct == 95
        assert (MIN_SOC, 95.0) in s.writes()

    def test_not_full(self) -> None:
        s = SolarStack(soc=80)
        assert not s.automation.check_full(at(12))


class TestSunEvents:
    def test_sunset_starts_balancing(self) -> None:
        mem = SolarMemory(last_full_charge=at(12, day_offset=-6), migrated=True)
        s = SolarStack(now=at(16, 1), soc=80, pv_w=0, memory=mem)
        s.live()
        s.signals.sample()
        asyncio.run(s.automation.async_sunset(at(16, 1)))
        assert s.repo.memory.balancing_active
        assert s.battery.last_plan.mode is PlanMode.BALANCING
        assert s.writes() == [(SETPOINT, 3000.0)]                         # min SoC already 20

    def test_sunset_no_balancing_with_unknown_full(self) -> None:
        s = SolarStack(now=at(16, 1), soc=50, pv_w=0, memory=SolarMemory(migrated=True))
        asyncio.run(s.automation.async_sunset(at(16, 1)))
        assert not s.repo.memory.balancing_active and s.battery.last_plan.mode is PlanMode.NIGHT

    def test_sunset_ev_hold_capped(self) -> None:
        """B7: sunset with the car grid-charging -> ev_grid hold with the 95 % cap."""
        s = SolarStack(now=at(16, 1), soc=100, pv_w=0)
        s.bus.publish(car(published_at=at(16, 1), battery_request=BatteryRequest.PROTECT))
        asyncio.run(s.automation.async_sunset(at(16, 1)))
        assert s.battery.last_plan.mode is PlanMode.EV_GRID and s.battery.last_plan.min_soc_pct == 95

    def test_predawn_ends_balancing(self) -> None:
        mem = SolarMemory(last_full_charge=at(12, day_offset=-7), balancing_active=True, migrated=True)
        s = SolarStack(now=at(6), soc=90, pv_w=0, memory=mem)
        asyncio.run(s.automation.async_predawn(at(6)))
        assert not s.repo.memory.balancing_active
        assert s.battery.last_plan.mode is PlanMode.NIGHT
        assert s.battery.replan_log[-1].reason == "predawn: balancing ended"

    def test_schedules(self) -> None:
        s = SolarStack()
        s.automation.start()
        kinds = {j.kind: j.arg for j in s.scheduler.jobs if j.active}
        assert kinds["sunrise"] == timedelta(hours=-2)
        assert str(kinds["daily"]) == "23:55:00"
        s.automation.stop()
        assert all(not j.active for j in s.scheduler.jobs)


class TestCalibration:
    def test_records_day_and_publishes(self) -> None:
        s = SolarStack(now=at(23, 55), soc=50, pv_w=0, house_w=1000)
        # meter running since the evening before, so today is covered from midnight
        for minutes in range(0, 24 * 60 + 5, 5):
            s.signals.meter.add(at(23, 50, day_offset=-1) + timedelta(minutes=minutes), 1000)
        s.bus.publish(car(published_at=at(23, 54), energy_today_kwh=3.0, included_in_house_load=True))
        rec = asyncio.run(s.automation.async_calibrate(at(23, 55)))
        assert rec.day == date(2026, 11, 29)
        assert rec.pv_actual == 5.0 and rec.pv_forecast == 12.0          # MPPT 3 + 2 / VRM today
        assert rec.cons_actual == pytest.approx(23.9 - 3.0, abs=0.1)      # EV energy excluded (X5)
        assert rec.cons_forecast == 10.0
        mem = s.repo.memory
        assert mem.history[-1] == rec and mem.pv_scale == 0.5            # 5/12 = 0.42 clamped
        assert s.publisher.last_budget is not None

    def test_incomplete_meter_records_zero(self) -> None:
        s = SolarStack(now=at(23, 55), soc=50, pv_w=0)
        s.signals.meter.add(at(20), 800)
        rec = asyncio.run(s.automation.async_calibrate(at(23, 55)))
        assert rec.cons_actual == 0.0
        assert s.repo.memory.consumption_scale == 1.0                      # skipped
