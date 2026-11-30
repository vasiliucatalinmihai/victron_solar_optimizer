"""DemandPublisher: every EvDemand field from snapshot, controls and decision."""

from __future__ import annotations

from datetime import timedelta

from custom_components.victron_solar_optimizer.ev.controllers.demand_publisher import DemandPublisher
from custom_components.victron_solar_optimizer.ev.domain.models.charge_action import ChargeAction as A
from custom_components.victron_solar_optimizer.ev.domain.models.charge_decision import ChargeDecision
from custom_components.victron_solar_optimizer.ev.domain.models.charge_mode import ChargeMode as M
from custom_components.victron_solar_optimizer.ev.domain.models.decision_kind import DecisionKind as K
from custom_components.victron_solar_optimizer.shared.bus.message_bus import MessageBus
from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest as R
from custom_components.victron_solar_optimizer.shared.contracts.ev_demand import EvDemand
from tests.ev.ev_builders import T0, controls, snapshot, trip
from tests.ev.ev_fakes import SETTINGS

GRID = ChargeDecision(K.GRID, A.START, 25, "x", want_grid_hold=True)
WAIT = ChargeDecision(K.WAIT, A.NONE, None, "x")


def build(mode: M, decision: ChargeDecision = WAIT, power: float = 0.0, soc: float | None = 50.0,
          **ctl) -> EvDemand:  # noqa: ANN003
    pub = DemandPublisher(MessageBus(), SETTINGS)
    return pub.build(T0, snapshot(power_w=power), controls(mode=mode, **ctl), decision, soc, None, 1.25)


class TestBatteryRequest:
    def test_protect_when_grid_and_not_now_battery(self) -> None:
        assert build(M.NOW_GRID, GRID).battery_request is R.PROTECT
        assert build(M.AUTO, GRID).battery_request is R.PROTECT

    def test_use_when_charging_in_now_battery_or_off(self) -> None:
        assert build(M.NOW_BATTERY, GRID, power=301).battery_request is R.USE
        assert build(M.OFF, WAIT, power=301).battery_request is R.USE
        assert build(M.OFF, WAIT, power=300).battery_request is R.NONE
        assert build(M.NOW_BATTERY, GRID, power=0).battery_request is R.NONE


class TestFields:
    def test_wants_solar(self) -> None:
        assert build(M.AUTO).wants_solar and build(M.SOLAR_ONLY).wants_solar
        assert not build(M.NOW_GRID).wants_solar
        assert not build(M.AUTO, soc=80.0).wants_solar
        trip_on = dict(trip_enabled=True, trip_departure=T0 + timedelta(hours=3))
        d = build(M.AUTO, soc=85.0, **trip_on)
        assert d.wants_solar and d.effective_target_soc_pct == 100          # B2 fix (EV side)
        assert build(M.AUTO, soc=None).wants_solar

    def test_measured_fields(self) -> None:
        d = build(M.AUTO, power=1234.0)
        assert (d.power_w, d.charging, d.connected, d.included_in_house_load) == (1234.0, True, True, True)
        assert d.energy_today_kwh == 1.25 and d.dry_run is False
        assert d.energy_needed_kwh == (80 - 50) * 0.36
        assert d.max_power_w == 25 * 230

    def test_trip_times_and_publish(self) -> None:
        bus = MessageBus()
        pub = DemandPublisher(bus, SETTINGS)
        dep = T0 + timedelta(hours=8)
        plan = trip(dep, T0 + timedelta(hours=4))
        d = pub.build(T0, snapshot(), controls(trip_enabled=True, trip_departure=dep), WAIT, 50.0, plan,
                      0.0, "session started")
        assert (d.charge_start, d.deadline, d.reason) == (plan.start_at, dep, "session started")
        pub.publish(d)
        assert bus.latest(EvDemand) is d and pub.last is d
