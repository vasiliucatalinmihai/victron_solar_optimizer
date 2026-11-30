"""BudgetPublisher: absent fallback, shadow rule, budget fields, publish order."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.shared.bus.message_bus import MessageBus
from custom_components.victron_solar_optimizer.shared.contracts.battery_permission import BatteryPermission
from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest
from custom_components.victron_solar_optimizer.shared.contracts.energy_budget import EnergyBudget
from custom_components.victron_solar_optimizer.solar.controllers.budget_publisher import BudgetPublisher
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING
from tests.fakes.fake_bus_recorder import FakeBusRecorder
from tests.solar.solar_builders import NOON, at, car, evaluate, snapshot


def pub() -> tuple[MessageBus, BudgetPublisher]:
    bus = MessageBus()
    return bus, BudgetPublisher(bus, DEFAULT_TUNING)


class TestDemand:
    def test_absent_when_missing_or_stale(self) -> None:
        bus, p = pub()
        assert p.latest_demand(NOON, True).reason == "absent"
        bus.publish(car(published_at=NOON - timedelta(minutes=4), battery_request=BatteryRequest.PROTECT))
        d = p.latest_demand(NOON, True)
        assert d.battery_request is BatteryRequest.NONE and not d.connected

    def test_shadow_rule(self) -> None:
        bus, p = pub()
        bus.publish(car(dry_run=True, wants_solar=True, battery_request=BatteryRequest.PROTECT,
                        power_w=3000.0))
        live = p.latest_demand(NOON, solar_dry_run=False)
        assert not live.wants_solar and live.battery_request is BatteryRequest.NONE
        assert live.power_w == 3000.0 and live.connected                 # measured fields kept
        shadow = p.latest_demand(NOON, solar_dry_run=True)
        assert shadow.wants_solar and shadow.battery_request is BatteryRequest.PROTECT

    def test_live_demand_used_as_is(self) -> None:
        bus, p = pub()
        bus.publish(car(wants_solar=True))
        assert p.latest_demand(NOON, False).wants_solar


class TestBudget:
    def test_budget_fields(self) -> None:
        _, p = pub()
        r = evaluate(snap=snapshot(soc=50, house60=950))
        b = p.build_budget(r, NOON)
        m = r.ctx.metrics
        assert b.plan_mode == r.plan.mode.value and b.battery_share == m.share
        assert b.valid_until == NOON + EnergyBudget.VALIDITY and b.house_soc_pct == 50
        assert b.ev_day_battery_goal_pct == 60
        need = (60 - 50) / 100 * 16
        assert b.surplus_left_today_kwh == pytest.approx(max(m.pv_left_kwh - 1.0 * 4 - need, 0), abs=0.01)
        # tomorrow: 15 kWh x scale 1 - 10 * 8/24 - (60 - 30) % * 16 (sun up: 30 % assumed at sunrise)
        assert b.pv_tomorrow_kwh == 15.0 and b.consumption_tomorrow_kwh == 10.0
        assert b.surplus_tomorrow_kwh == pytest.approx(15 - 10 * 8 / 24 - 4.8, abs=0.01)

    def test_balancing_day_goal_100(self) -> None:
        _, p = pub()
        r = evaluate(memory=SolarMemory(last_full_charge=NOON - timedelta(days=5)))
        assert p.build_budget(r, NOON).ev_day_battery_goal_pct == 100

    def test_night_budget_share_and_surplus(self) -> None:
        """B5: share is published at night too (1.0 with room, nothing left today)."""
        _, p = pub()
        r = evaluate(snap=snapshot(now=at(20), soc=50, pv15=0, pv60=0))
        b = p.build_budget(r, at(20))
        assert b.battery_share == 1.0 and b.surplus_left_today_kwh == 0.0

    def test_planned_export_only_for_export_and_ev_solar(self) -> None:
        _, p = pub()
        assert p.build_budget(evaluate(snap=snapshot(soc=100)), NOON).planned_export_w == 2300
        assert p.build_budget(evaluate(snap=snapshot(soc=100), ev=car(wants_solar=True)),
                              NOON).planned_export_w == 2300
        assert p.build_budget(evaluate(snap=snapshot(soc=30, pv15=500)), NOON).planned_export_w == 0

    def test_publish_budget_then_permission(self) -> None:
        bus, p = pub()
        rec = FakeBusRecorder(bus, EnergyBudget, BatteryPermission)
        budget, perm = p.publish(evaluate(), NOON)
        assert [type(m) for m in rec.messages_seen] == [EnergyBudget, BatteryPermission]
        assert p.last_budget == budget and p.last_permission == perm
