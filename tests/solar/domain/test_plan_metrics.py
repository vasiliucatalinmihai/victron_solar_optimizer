"""PlanMetricsCalculator: export flooring, holds, goal, balancing flag (hand-computed, spec 1.2)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.solar.domain.models.solar_controls import SolarControls
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.models.system_limits import SystemLimits
from tests.solar.solar_builders import NOON, at, car, evaluate, forecast, snapshot


def metrics(**kw):  # noqa: ANN003, ANN201
    return evaluate(**kw).ctx.metrics


class TestInputsDefaults:
    def test_unknown_values_use_yaml_defaults(self) -> None:
        m = metrics(snap=snapshot(soc=None, pv15=None, pv60=None, house=None, house60=None))  # type: ignore[arg-type]
        assert m.soc == 0.0
        assert m.pv_now_kw == 0.0 and m.pv_hour_kw == 0.0
        assert m.house_now_kw == pytest.approx(0.5) and m.house_hour_kw == pytest.approx(0.5)

    def test_hour_means_fall_back_to_now(self) -> None:
        m = metrics(snap=snapshot(pv15=2000, pv60=None, house=800, house60=None))
        assert m.pv_hour_kw == pytest.approx(2.0) and m.house_hour_kw == pytest.approx(0.8)


class TestHolds:
    def test_hand_computed_holds(self) -> None:
        # soc 80, house 1.0 kW, pv 0.5 kW, no export: deficit = 1.0 - 0.475 = 0.525 kW
        # pct = 0.525 * 0.5 / 16 * 100 = 1.640625 -> hold_min floor5(75.36) = 75, hold_ev int(75.36) = 75
        m = metrics(snap=snapshot(soc=80, pv15=500, pv60=500, house=1000, house60=1000),
                    fc=forecast(remaining=0.0, next_hour=0.0))
        assert m.export_w == 0
        assert (m.hold_min, m.hold_ev, m.hold_grid) == (75, 75, 77)

    def test_real_capacity_changes_the_hold(self) -> None:
        # B18: 10 kWh battery -> pct = 0.525*0.5/10*100 = 2.625 -> int(74.375) = 74
        m = metrics(snap=snapshot(soc=80, pv15=500, pv60=500, house=1000, house60=1000),
                    fc=forecast(remaining=0.0, next_hour=0.0), limits=SystemLimits(10.0, 4000.0))
        assert m.hold_ev == 74 and m.hold_min == 70

    def test_holds_capped_and_floored(self) -> None:
        high = metrics(snap=snapshot(soc=100))
        assert high.hold_grid == 95 and high.hold_ev == 95 and high.hold_min <= 95
        low = metrics(snap=snapshot(soc=21))
        assert (low.hold_min, low.hold_ev, low.hold_grid) == (20, 20, 20)

    def test_hold_min_includes_export_in_deficit(self) -> None:
        # deficit = house + export - pv*0.95; export raises it
        m = metrics(snap=snapshot(soc=90, pv15=4000, pv60=4000, house=500, house60=500),
                    memory=SolarMemory(last_full_charge=NOON - timedelta(days=1)),
                    controls=SolarControls(), fc=forecast(remaining=20, next_hour=4))
        assert m.export_w > 0
        deficit = max(m.house_now_kw + m.export_w / 1000 - m.pv_now_kw * 0.95, 0)
        assert m.hold_min == int(min(max(int(max(90 - (3 + deficit * 0.5 / 16 * 100), 0) / 5) * 5, 20), 95))


class TestExport:
    def test_full_cap_when_share_tiny(self) -> None:
        # battery full (soc 100) -> share 0 -> export = cap = min(4 - 0.5, 3*0.95 - 0.5) = 2.35 -> 2300
        m = metrics(snap=snapshot(soc=100, pv15=3000, house=500))
        assert m.share == 0.0
        assert m.export_cap_kw == pytest.approx(2.35)
        assert m.export_w == 2300

    def test_export_floored_to_100w(self) -> None:
        m = metrics(snap=snapshot(soc=95))
        assert m.export_w % 100 == 0
        assert m.export_w <= m.export_kw * 1000 < m.export_w + 100

    def test_export_cap_limited_by_inverter(self) -> None:
        # B18: inverter 3000 W -> cap min(3.0 - 0.5, 6*0.95 - 0.5) = 2.5
        m = metrics(snap=snapshot(soc=100, pv15=6000, house=500), limits=SystemLimits(16, 3000))
        assert m.export_cap_kw == pytest.approx(2.5) and m.export_w == 2500

    def test_partial_share_formula(self) -> None:
        m = metrics(snap=snapshot(soc=90, pv15=2500, pv60=2500, house=500, house60=500),
                    fc=forecast(remaining=8, next_hour=2))
        # mppt yield 0 vs 4 kWh forecast so far: k_today 0.5 at weight 0.5 -> k 0.75
        assert m.share == 0.49 and m.k == 0.75
        p_ref = (2.5 + 2.0 * 0.75) / 2
        assert m.p_ref_kw == pytest.approx(p_ref)
        expected = max(min((1 - m.share) * (p_ref - 0.5 / 0.95) * 0.95, m.export_cap_kw), 0)
        assert m.export_kw == pytest.approx(expected)
        assert m.export_w == 700                                     # 0.714 kW floored


class TestGoalAndBalancing:
    def test_goal_100_without_car(self) -> None:
        assert metrics().battery_goal_pct == 100.0

    def test_goal_ev_reserve_when_car_wants_solar(self) -> None:
        m = metrics(ev=car(wants_solar=True), controls=SolarControls(ev_day_reserve_pct=60))
        assert m.ev_solar and m.battery_goal_pct == 60.0

    def test_balancing_due_forces_goal_100(self) -> None:
        mem = SolarMemory(last_full_charge=NOON - timedelta(days=5))
        m = metrics(ev=car(wants_solar=True), memory=mem)
        assert m.days_since_full == 5 and m.balancing_due and m.battery_goal_pct == 100.0

    def test_unknown_last_full_never_balances(self) -> None:
        """B22: no last full charge recorded -> no forced balancing."""
        m = metrics(memory=SolarMemory(last_full_charge=None))
        assert m.days_since_full is None and not m.balancing_due

    def test_days_since_full_uses_local_calendar_days(self) -> None:
        mem = SolarMemory(last_full_charge=at(23, 50, day_offset=-1))
        assert metrics(snap=snapshot(now=at(0, 10)), memory=mem).days_since_full == 1


class TestSurplus:
    def test_surplus_left_subtracts_house_until_sunset(self) -> None:
        m = metrics(snap=snapshot(house60=950))
        assert m.surplus_left_kwh == pytest.approx(m.pv_left_kwh - 1.0 * 4.0)
