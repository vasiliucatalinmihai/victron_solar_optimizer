"""One test class per PlanRule: when it applies and what it writes (spec 1.2 "Writes per mode")."""

from __future__ import annotations

from datetime import timedelta

from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest
from custom_components.victron_solar_optimizer.solar.domain.models.ev_battery_policy import EvBatteryPolicy
from custom_components.victron_solar_optimizer.solar.domain.models.plan_mode import PlanMode
from custom_components.victron_solar_optimizer.solar.domain.models.solar_controls import SolarControls
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.planning.rules.balancing_rule import BalancingRule
from custom_components.victron_solar_optimizer.solar.domain.planning.rules.ev_free_rule import EvFreeRule
from custom_components.victron_solar_optimizer.solar.domain.planning.rules.ev_grid_rule import EvGridRule
from custom_components.victron_solar_optimizer.solar.domain.planning.rules.ev_solar_rule import EvSolarRule
from custom_components.victron_solar_optimizer.solar.domain.planning.rules.export_rule import ExportRule
from custom_components.victron_solar_optimizer.solar.domain.planning.rules.night_rule import NightRule
from custom_components.victron_solar_optimizer.solar.domain.planning.rules.normal_rule import NormalRule
from tests.solar.solar_builders import NOON, at, car, evaluate, forecast, snapshot


def ctx(**kw):  # noqa: ANN003, ANN201
    return evaluate(**kw).ctx


class TestBalancingRule:
    def test_applies_only_while_grid_charge_active(self) -> None:
        assert not BalancingRule().applies(ctx())
        c = ctx(memory=SolarMemory(balancing_active=True, last_full_charge=NOON - timedelta(days=6)))
        assert BalancingRule().applies(c)
        plan = BalancingRule().build(c)
        assert (plan.mode, plan.setpoint_w, plan.min_soc_pct) == (PlanMode.BALANCING, 3000, 20)
        assert "6 days since full" in plan.reason


class TestEvGridRule:
    def test_hold_at_soc_minus_3(self) -> None:
        c = ctx(snap=snapshot(soc=68.4), ev=car(battery_request=BatteryRequest.PROTECT))
        assert EvGridRule().applies(c)
        plan = EvGridRule().build(c)
        assert (plan.setpoint_w, plan.min_soc_pct) == (30, 65)
        assert plan.reason == "EV charging from the grid: house battery held at 65 %"

    def test_hold_capped_at_95(self) -> None:
        plan = EvGridRule().build(ctx(snap=snapshot(soc=100), ev=car(battery_request=BatteryRequest.PROTECT)))
        assert plan.min_soc_pct == 95

    def test_not_when_tariff_allows(self) -> None:
        c = ctx(snap=snapshot(now=at(20), soc=90, pv15=0, pv60=0),
                ev=car(battery_request=BatteryRequest.PROTECT, published_at=at(20)),
                controls=SolarControls(ev_battery_policy=EvBatteryPolicy.TARIFF),
                fc=forecast(tomorrow=40.0, cons_tomorrow=8.0))
        assert c.permission.allowed
        assert not EvGridRule().applies(c)

    def test_not_without_request(self) -> None:
        assert not EvGridRule().applies(ctx())


class TestEvFreeRule:
    def test_use_request_min_reserve(self) -> None:
        c = ctx(ev=car(battery_request=BatteryRequest.USE, charging=True))
        assert EvFreeRule().applies(c)
        plan = EvFreeRule().build(c)
        assert (plan.mode, plan.setpoint_w, plan.min_soc_pct) == (PlanMode.EV_FREE, 30, 20)

    def test_tariff_allowed_protect_uses_floor(self) -> None:
        c = ctx(snap=snapshot(now=at(20), soc=90, pv15=0, pv60=0),
                ev=car(battery_request=BatteryRequest.PROTECT, published_at=at(20)),
                controls=SolarControls(ev_battery_policy=EvBatteryPolicy.TARIFF),
                fc=forecast(tomorrow=40.0, cons_tomorrow=8.0))
        assert EvFreeRule().applies(c)
        plan = EvFreeRule().build(c)
        assert plan.min_soc_pct == int(c.permission.floor_soc_pct) > 20

    def test_not_for_hold_protect(self) -> None:
        assert not EvFreeRule().applies(ctx(ev=car(battery_request=BatteryRequest.PROTECT)))


class TestNightRule:
    def test_before_sunrise_and_after_sunset(self) -> None:
        for hour in (6, 20):
            c = ctx(snap=snapshot(now=at(hour), pv15=0, pv60=0))
            assert NightRule().applies(c)
            plan = NightRule().build(c)
            assert (plan.mode, plan.setpoint_w, plan.min_soc_pct) == (PlanMode.NIGHT, 30, 20)
            assert plan.reason == "Sun down, normal ESS"                 # B3: text matches the mode

    def test_not_while_sun_up(self) -> None:
        assert not NightRule().applies(ctx())


class TestEvSolarRule:
    def test_no_export_and_hold_ev(self) -> None:
        c = ctx(snap=snapshot(soc=80, pv15=500, pv60=500, house=1000, house60=1000),
                ev=car(wants_solar=True))
        assert EvSolarRule().applies(c)
        plan = EvSolarRule().build(c)
        assert (plan.setpoint_w, plan.min_soc_pct) == (30, 75)          # hold_ev, see metrics test
        assert plan.export_w == 0
        assert "house battery aims for 60 %" in plan.reason

    def test_not_without_wish(self) -> None:
        assert not EvSolarRule().applies(ctx(ev=car(wants_solar=False)))


class TestExportRule:
    def test_export_when_at_least_100w(self) -> None:
        c = ctx(snap=snapshot(soc=100))
        assert ExportRule().applies(c)
        plan = ExportRule().build(c)
        assert (plan.setpoint_w, plan.min_soc_pct, plan.export_w) == (-2300, c.metrics.hold_min, 2300)
        assert plan.reason.startswith("Plan: export 2300 W")

    def test_no_export_below_100w(self) -> None:
        c = ctx(snap=snapshot(soc=20, pv15=600, pv60=600))
        assert c.metrics.export_w < 100
        assert not ExportRule().applies(c)


class TestNormalRule:
    def test_always_applies(self) -> None:
        c = ctx()
        assert NormalRule().applies(c)
        plan = NormalRule().build(c)
        assert (plan.mode, plan.setpoint_w, plan.min_soc_pct, plan.export_w) == (PlanMode.NORMAL, 30, 20, 0)
        assert plan.reason.startswith("Plan: normal ESS (battery share")
