"""Every branch of the spec 2.1 decision tree, for every mode."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from custom_components.victron_solar_optimizer.ev.domain.models.charge_action import ChargeAction as A
from custom_components.victron_solar_optimizer.ev.domain.models.charge_mode import ChargeMode as M
from custom_components.victron_solar_optimizer.ev.domain.models.charger_status import ChargerStatus
from custom_components.victron_solar_optimizer.ev.domain.models.decision_kind import DecisionKind as K
from custom_components.victron_solar_optimizer.ev.domain.policies.auto_policy import AutoPolicy
from custom_components.victron_solar_optimizer.ev.domain.policies.now_battery_policy import NowBatteryPolicy
from custom_components.victron_solar_optimizer.ev.domain.policies.now_grid_policy import NowGridPolicy
from custom_components.victron_solar_optimizer.ev.domain.policies.off_policy import OffPolicy
from custom_components.victron_solar_optimizer.ev.domain.policies.policy_factory import PolicyFactory
from custom_components.victron_solar_optimizer.ev.domain.policies.solar_only_policy import SolarOnlyPolicy
from tests.ev.ev_builders import T0, TZ, controls, policy_input, snapshot, trip

F = PolicyFactory()


def decide(mode: M, **kw):  # noqa: ANN201
    ctl = kw.pop("ctl", None) or controls(mode=mode)
    return F.for_mode(mode).decide(policy_input(ctl=ctl, **kw))


class TestFactory:
    @pytest.mark.parametrize(("mode", "cls"), [(M.AUTO, AutoPolicy), (M.SOLAR_ONLY, SolarOnlyPolicy),
                                               (M.NOW_GRID, NowGridPolicy), (M.NOW_BATTERY, NowBatteryPolicy),
                                               (M.OFF, OffPolicy)])
    def test_for_mode(self, mode: M, cls: type) -> None:
        assert isinstance(F.for_mode(mode), cls)
        assert F.for_mode(mode.value).mode is mode  # type: ignore[arg-type]


class TestCommonBranches:
    @pytest.mark.parametrize("mode", list(M))
    def test_off_mode_always_off(self, mode: M) -> None:
        d = decide(M.OFF, snap=snapshot(switch_on=True, home=False))
        assert (d.kind, d.action, d.legacy_label) == (K.OFF, A.NONE, "off")
        assert d.reason.startswith("Off - HA leaves the charger alone")

    @pytest.mark.parametrize("mode", [M.AUTO, M.SOLAR_ONLY, M.NOW_GRID, M.NOW_BATTERY])
    def test_unplugged(self, mode: M) -> None:
        d = decide(mode, snap=snapshot(status=ChargerStatus.IDLE, plugged_in=False))
        assert (d.kind, d.action, d.reason) == (K.UNPLUGGED, A.NONE, "Car not plugged in")

    @pytest.mark.parametrize("mode", [M.AUTO, M.NOW_GRID])
    def test_unplugged_with_switch_on_switches_off_b12(self, mode: M) -> None:
        d = decide(mode, snap=snapshot(status=ChargerStatus.IDLE, plugged_in=False, switch_on=True))
        assert (d.kind, d.action, d.switch_on, d.legacy_label) == (K.UNPLUGGED, A.STOP, False, "unplugged")

    def test_not_home_is_unplugged(self) -> None:
        d = decide(M.NOW_GRID, snap=snapshot(home=False))
        assert d.kind is K.UNPLUGGED

    def test_charger_status_alone_counts_as_plugged(self) -> None:
        d = decide(M.NOW_GRID, snap=snapshot(plugged_in=False, status=ChargerStatus.CHARGING))
        assert d.kind is K.GRID

    @pytest.mark.parametrize("mode", [M.AUTO, M.SOLAR_ONLY, M.NOW_GRID, M.NOW_BATTERY])
    def test_full(self, mode: M) -> None:
        d = decide(mode, soc=80.0)
        assert (d.kind, d.action, d.reason, d.legacy_label) == (K.FULL, A.NONE, "At target 80 %", "full")

    def test_full_running_stops(self) -> None:
        d = decide(M.NOW_GRID, soc=81.0, snap=snapshot(switch_on=True))
        assert (d.kind, d.action, d.legacy_label) == (K.FULL, A.STOP, "stop")
        assert d.reason == "Stop - target 80 % reached"

    def test_trip_raises_target_to_100(self) -> None:
        ctl = controls(mode=M.NOW_GRID, trip_enabled=True, trip_departure=T0 + timedelta(hours=5))
        assert decide(M.NOW_GRID, ctl=ctl, soc=90.0).kind is K.GRID
        expired = controls(mode=M.NOW_GRID, trip_enabled=True, trip_departure=T0 - timedelta(hours=1))
        assert decide(M.NOW_GRID, ctl=expired, soc=90.0).kind is K.FULL

    def test_unknown_soc_counts_as_zero(self) -> None:
        assert decide(M.NOW_GRID, soc=None).kind is K.GRID


class TestNowModes:
    def test_now_grid_start_then_adjust(self) -> None:
        d = decide(M.NOW_GRID)
        assert (d.kind, d.action, d.target_amps, d.want_grid_hold) == (K.GRID, A.START, 25, True)
        assert d.reason == "Start grid charge at 25 A - Now mode"
        d = decide(M.NOW_GRID, snap=snapshot(switch_on=True))
        assert (d.action, d.reason, d.legacy_label) == (A.ADJUST, "Grid charging 25 A - Now mode", "grid_adjust")

    def test_now_battery_no_hold(self) -> None:
        d = decide(M.NOW_BATTERY)
        assert (d.kind, d.want_grid_hold) == (K.GRID, False)
        assert d.reason == "Start grid charge at 25 A - Now mode, house battery may help"

    def test_max_amps_clamped_to_charger_range(self) -> None:
        d = decide(M.NOW_GRID, ctl=controls(mode=M.NOW_GRID, max_amps=40), snap=snapshot(limit_max_a=16))
        assert d.target_amps == 16

    def test_now_at_night_without_sun(self) -> None:
        d = decide(M.NOW_GRID, snap=snapshot(sun_up=False))
        assert d.kind is K.GRID


class TestSolar:
    @pytest.mark.parametrize("mode", [M.AUTO, M.SOLAR_ONLY])
    def test_start_needs_head5_and_off_time(self, mode: M) -> None:
        d = decide(mode, head5=1600.0, head=500.0)
        assert (d.kind, d.action, d.target_amps) == (K.SOLAR, A.START, 6)
        assert d.reason == "Start solar charge at 6 A"
        assert decide(mode, head5=1599.0).legacy_label == "wait_sun"
        short_off = snapshot(switch_changed_at=T0 - timedelta(minutes=4))
        d = decide(mode, head5=3000.0, snap=short_off)
        assert (d.kind, d.reason) == (K.WAIT, "Waiting for solar surplus")

    def test_start_amps_from_head5(self) -> None:
        assert decide(M.AUTO, head5=3500.0).target_amps == 15        # int(3500/230)
        assert decide(M.AUTO, head5=9000.0).target_amps == 25        # max_amps

    def test_adjust_uses_instantaneous_headroom(self) -> None:
        running = snapshot(switch_on=True, limit_a=10)
        d = decide(M.AUTO, snap=running, head5=2000.0, head=4000.0)
        assert (d.kind, d.action, d.target_amps, d.reason) == (K.SOLAR, A.ADJUST, 13, "Solar charging 13 A")
        assert decide(M.AUTO, snap=running, head5=2000.0, head=2530.0).target_amps == 10  # 11: deadband
        assert decide(M.AUTO, snap=running, head5=2000.0, head=2760.0).target_amps == 12  # +2 A
        assert decide(M.AUTO, snap=running, head5=2000.0, head=2070.0).target_amps == 10  # 9: deadband
        assert decide(M.AUTO, snap=running, head5=2000.0, head=1840.0).target_amps == 8   # drop straight

    def test_stop_needs_low_head5_and_run_time(self) -> None:
        running = snapshot(switch_on=True, switch_changed_at=T0 - timedelta(minutes=10))
        d = decide(M.SOLAR_ONLY, snap=running, head5=1099.0, head=0.0)
        assert (d.kind, d.action, d.reason, d.legacy_label) == (K.WAIT, A.STOP, "Stop - not enough sun", "stop")
        young = snapshot(switch_on=True, switch_changed_at=T0 - timedelta(minutes=9))
        d = decide(M.SOLAR_ONLY, snap=young, head5=0.0, head=0.0)
        assert (d.kind, d.action, d.target_amps) == (K.SOLAR, A.ADJUST, 6)

    @pytest.mark.parametrize("mode", [M.AUTO, M.SOLAR_ONLY])
    def test_no_sun_waits(self, mode: M) -> None:
        d = decide(mode, snap=snapshot(sun_up=False), head5=5000.0)
        assert (d.kind, d.action, d.reason, d.legacy_label) == (
            K.WAIT, A.NONE, "Waiting - no sun, no grid charge planned", "wait")

    def test_no_sun_running_stops(self) -> None:
        d = decide(M.AUTO, snap=snapshot(sun_up=False, switch_on=True))
        assert (d.action, d.reason) == (A.STOP, "Stop - no sun, no grid charge planned")

    def test_three_phase_amps(self) -> None:
        d = decide(M.AUTO, snap=snapshot(phases=3), head5=6900.0)
        assert d.target_amps == 10


class TestGridReasons:
    DEP = datetime(2026, 6, 16, 10, 30, tzinfo=TZ)

    @pytest.mark.parametrize("mode", [M.AUTO, M.SOLAR_ONLY])
    def test_trip_due_grid_charges_in_auto_and_solar_only(self, mode: M) -> None:
        ctl = controls(mode=mode, trip_enabled=True, trip_departure=self.DEP)
        due = trip(self.DEP, T0 - timedelta(minutes=1))
        d = decide(mode, ctl=ctl, trip_plan=due, snap=snapshot(sun_up=False))
        assert (d.kind, d.action, d.want_grid_hold) == (K.GRID, A.START, True)
        assert d.reason == "Start grid charge at 25 A - trip at 10:30"
        not_yet = trip(self.DEP, T0 + timedelta(minutes=1))
        assert decide(mode, ctl=ctl, trip_plan=not_yet, snap=snapshot(sun_up=False)).kind is K.WAIT

    def test_auto_night_top_up(self) -> None:
        night = datetime(2026, 6, 15, 22, 0, tzinfo=TZ)
        ctl = controls(grid_charge_tonight=True, grid_target_soc=60)
        snap = snapshot(now=night, sun_up=False)
        d = decide(M.AUTO, ctl=ctl, snap=snap, soc=50.0)
        assert d.reason == "Start grid charge at 25 A - night top-up to 60 %"
        assert decide(M.AUTO, ctl=ctl, snap=snap, soc=60.0).kind is K.WAIT        # reached grid target
        early = snapshot(now=datetime(2026, 6, 15, 6, 59, tzinfo=TZ), sun_up=False)
        assert decide(M.AUTO, ctl=ctl, snap=early).kind is K.GRID
        morning = snapshot(now=datetime(2026, 6, 15, 7, 0, tzinfo=TZ), sun_up=False)
        assert decide(M.AUTO, ctl=ctl, snap=morning).kind is K.WAIT
        off = controls(grid_charge_tonight=False, grid_target_soc=60)
        assert decide(M.AUTO, ctl=off, snap=snap).kind is K.WAIT

    def test_solar_only_ignores_night_top_up(self) -> None:
        night = snapshot(now=datetime(2026, 6, 15, 22, 0, tzinfo=TZ), sun_up=False)
        ctl = controls(mode=M.SOLAR_ONLY, grid_charge_tonight=True, grid_target_soc=60)
        assert decide(M.SOLAR_ONLY, ctl=ctl, snap=night).kind is K.WAIT

    def test_grid_wins_over_solar(self) -> None:
        ctl = controls(trip_enabled=True, trip_departure=self.DEP)
        d = decide(M.AUTO, ctl=ctl, trip_plan=trip(self.DEP, T0), head5=5000.0)
        assert d.kind is K.GRID and d.solar_window
