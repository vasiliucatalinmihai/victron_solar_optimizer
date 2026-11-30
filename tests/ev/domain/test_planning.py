"""Headroom (incl. meter fallback and AC-out clamp), trip planner and SoC estimator."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from custom_components.victron_solar_optimizer.ev.domain.planning.headroom_calculator import HeadroomCalculator
from custom_components.victron_solar_optimizer.ev.domain.planning.soc_estimator import SocEstimator
from custom_components.victron_solar_optimizer.ev.domain.planning.trip_planner import TripPlanner
from tests.ev.ev_builders import TZ, budget_view
from tests.fakes.builders import flow


class TestHeadroom:
    h = HeadroomCalculator()

    def test_formula(self) -> None:
        # ev 2000, export 500, battery charging 1000, pv 4000, house 800, share 0.5
        f = flow(pv_w=4000.0, grid_w=-500.0, battery_w=1000.0, consumption_w=2800.0)
        house = self.h.house_w(f, 2000.0, on_ac_out=True)
        assert house == 800.0
        # bat_target = 0.5 * (3800 - 800) = 1500 ; h = 2000 + 500 + 1000 - 1500 = 2000
        assert self.h.headroom_w(f, 2000.0, 0.5, house, None) == 2000.0

    def test_ac_out_clamp_uses_inverter_max(self) -> None:
        f = flow(pv_w=6000.0, grid_w=-3000.0, battery_w=0.0, consumption_w=3500.0)
        v = budget_view(battery_share=0.0)
        # unclamped: 3000 + 3000 = 6000; clamp: 4000 - 100 - 500 (house) = 3400
        assert self.h.for_budget(f, 3000.0, v, on_ac_out=True, inverter_max_w=4000) == 3400.0
        assert self.h.for_budget(f, 3000.0, v, on_ac_out=True, inverter_max_w=5000) == 4400.0
        assert self.h.for_budget(f, 3000.0, v, on_ac_out=True, inverter_max_w=None) == 3400.0  # fallback 4000

    def test_no_clamp_off_ac_out(self) -> None:
        f = flow(pv_w=6000.0, grid_w=-3000.0, battery_w=0.0, consumption_w=500.0)
        v = budget_view(battery_share=0.0)
        assert self.h.house_w(f, 3000.0, on_ac_out=False) == 500.0   # EV not in consumption
        assert self.h.for_budget(f, 3000.0, v, on_ac_out=False, inverter_max_w=4000) == 6000.0

    def test_meter_fallback_share_one(self) -> None:
        f = flow(pv_w=3000.0, grid_w=-1000.0, battery_w=1500.0, consumption_w=350.0)
        meter = budget_view(meter=True)
        assert meter.battery_share == 1.0 and meter.battery_allowed_w == 0.0
        # house 350; bat_target = 2850 - 350 = 2500 ; h = 0 + 1000 + 1500 - 2500 = 0
        assert self.h.for_budget(f, 0.0, meter, True, 4000) == 0.0
        assert self.h.for_budget(f, 0.0, budget_view(battery_share=0.0), True, 4000) == 2500.0

    def test_battery_discharge_reduces_headroom(self) -> None:
        f = flow(pv_w=0.0, grid_w=0.0, battery_w=-1500.0, consumption_w=2000.0)
        assert self.h.for_budget(f, 1500.0, budget_view(meter=True), True, 4000) == 0.0

    def test_missing_values(self) -> None:
        f = flow(pv_w=None, grid_w=None, battery_w=None, consumption_w=None)
        assert self.h.house_w(f, 1000.0, True) == 500.0
        assert self.h.headroom_w(f, 1000.0, 1.0, 500.0, 4000.0) == 1000.0
        assert self.h.headroom_w(f, 0.0, 1.0, 500.0, 4000.0) == 0.0


class TestTripPlanner:
    p = TripPlanner()
    DEP = datetime(2026, 11, 30, 10, 30, tzinfo=TZ)

    def test_yaml_formula(self) -> None:
        plan = self.p.plan(60.0, self.DEP, 16.1, 12.9, 25, 230.0, 1, 36.0)
        lo, hi = 20 * 0.36, 20 * 0.36
        hours = lo / (16.1 * 0.23) + hi / (12.9 * 0.23)
        assert plan.low_kwh == pytest.approx(lo) and plan.high_kwh == pytest.approx(hi)
        assert plan.hours == pytest.approx(hours)
        assert plan.start_at == self.DEP - timedelta(hours=hours) - timedelta(hours=1)
        assert plan.finish_at == self.DEP - timedelta(hours=1)
        assert plan.is_due(plan.start_at) and not plan.is_due(plan.start_at - timedelta(seconds=1))

    def test_defaults_and_caps(self) -> None:
        plan = self.p.plan(85.0, self.DEP, None, None, 20, 230.0, 1, 36.0)
        assert plan.low_kwh == 0 and (plan.amps_low, plan.amps_high) == (20, 12.0)
        capped = self.p.plan(50.0, self.DEP, 30.0, 30.0, 16, 230.0, 1, 36.0)
        assert (capped.amps_low, capped.amps_high) == (16, 16)

    def test_voltage_zero_uses_230_b16(self) -> None:
        zero = self.p.plan(60.0, self.DEP, 16.0, 12.0, 25, 0.0, 1, 36.0)
        normal = self.p.plan(60.0, self.DEP, 16.0, 12.0, 25, 230.0, 1, 36.0)
        assert zero.start_at == normal.start_at

    def test_capacity_and_phases(self) -> None:
        big = self.p.plan(60.0, self.DEP, 16.0, 16.0, 25, 230.0, 1, 72.0)
        assert big.energy_kwh == pytest.approx(40 * 0.72)
        three = self.p.plan(60.0, self.DEP, 16.0, 16.0, 25, 230.0, 3, 72.0)
        assert three.hours == pytest.approx(big.hours / 3)

    def test_already_full(self) -> None:
        plan = self.p.plan(100.0, self.DEP, 16.0, 12.0, 25, 230.0, 1, 36.0)
        assert plan.hours == 0 and plan.start_at == self.DEP - timedelta(hours=1)


class TestSocEstimator:
    e = SocEstimator()

    def test_estimate(self) -> None:
        assert self.e.estimate(50.0, 3.6, 36.0) == pytest.approx(60.0)
        assert self.e.estimate(95.0, 36.0, 36.0) == 100.0
        assert self.e.estimate(50.0, -1.0, 36.0) == 50.0
        assert self.e.estimate(None, 5.0, 36.0) is None
        assert self.e.estimate(50.0, 3.6, None) == pytest.approx(60.0)   # default 36 kWh

    def test_zero_readings_are_not_real(self) -> None:
        assert not self.e.is_real_reading(0.0)
        assert not self.e.is_real_reading(None)
        assert not self.e.is_real_reading(float("nan"))
        assert self.e.is_real_reading(1.0)
