"""Small model behaviour: mode mapping, status parsing, snapshot voltage, memory round trip."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from custom_components.victron_solar_optimizer.ev.domain.models.charge_action import ChargeAction as A
from custom_components.victron_solar_optimizer.ev.domain.models.charge_decision import ChargeDecision
from custom_components.victron_solar_optimizer.ev.domain.models.charge_mode import ChargeMode as M
from custom_components.victron_solar_optimizer.ev.domain.models.charge_session import ChargeSession
from custom_components.victron_solar_optimizer.ev.domain.models.charger_status import ChargerStatus as S
from custom_components.victron_solar_optimizer.ev.domain.models.decision_kind import DecisionKind as K
from custom_components.victron_solar_optimizer.ev.domain.models.ev_memory import EvMemory
from tests.ev.ev_builders import T0, controls, snapshot


class TestChargeMode:
    @pytest.mark.parametrize(("label", "mode"), [
        ("Auto", M.AUTO), ("Solar only", M.SOLAR_ONLY), ("Now - grid + solar", M.NOW_GRID),
        ("Now - grid + solar + battery", M.NOW_BATTERY), ("Off", M.OFF), ("now_battery", M.NOW_BATTERY)])
    def test_from_legacy(self, label: str, mode: M) -> None:
        assert M.from_legacy(label) is mode

    def test_unknown(self) -> None:
        assert M.from_legacy("Turbo") is None and M.from_legacy(None) is None

    def test_autostart_wish(self) -> None:
        assert [m for m in M if m.wants_autostart] == [M.NOW_GRID, M.NOW_BATTERY, M.OFF]

    def test_values_match_strings_json(self) -> None:
        assert [m.value for m in M] == ["auto", "solar_only", "scheduled", "now_grid", "now_battery", "off"]
        import json
        from pathlib import Path
        strings = json.loads((Path(__file__).parents[3] / "custom_components/victron_solar_optimizer"
                              / "strings.json").read_text())
        assert list(strings["entity"]["select"]["charge_mode"]["state"]) == [m.value for m in M]
        assert [k.value for k in K] == ["off", "unplugged", "full", "grid", "solar", "wait"]


class TestChargerStatus:
    @pytest.mark.parametrize(("raw", "status"), [
        ("charging", S.CHARGING), ("suspended_evse", S.SUSPENDED_EVSE), ("Suspended EV", S.SUSPENDED_EV),
        ("available", S.IDLE), ("preparing", S.IDLE), ("finishing", S.IDLE), ("faulted", S.FAULT),
        ("unavailable", S.UNKNOWN), (None, S.UNKNOWN)])
    def test_from_raw(self, raw: str | None, status: S) -> None:
        assert S.from_raw(raw) is status

    def test_plug_indicator(self) -> None:
        assert {s for s in S if s.indicates_plugged} == {S.CHARGING, S.SUSPENDED_EV, S.SUSPENDED_EVSE}


class TestSnapshot:
    @pytest.mark.parametrize(("raw", "fixed"), [(None, 230.0), (0.0, 230.0), (-1.0, 230.0),
                                                (150.0, 200.0), (236.5, 236.5)])
    def test_voltage(self, raw: float | None, fixed: float) -> None:
        assert snapshot(voltage_v=raw).volts == fixed

    def test_connected_rules(self) -> None:
        assert snapshot(status=S.IDLE, plugged_in=True).connected
        assert snapshot(status=S.CHARGING, plugged_in=None).connected
        assert not snapshot(status=S.IDLE, plugged_in=False).connected
        assert not snapshot(home=False).connected
        assert snapshot(home=None).connected           # no tracker configured

    def test_timers(self) -> None:
        s = snapshot(switch_changed_at=T0 - timedelta(minutes=7), limit_changed_at=None)
        assert s.switch_state_for() == timedelta(minutes=7)
        assert s.limit_age() == timedelta(minutes=99)
        assert snapshot(limit_a=None).amps_now == 0


class TestDecisionLabels:
    @pytest.mark.parametrize(("kind", "action", "solar", "label"), [
        (K.OFF, A.NONE, False, "off"), (K.UNPLUGGED, A.STOP, False, "unplugged"),
        (K.FULL, A.NONE, False, "full"), (K.FULL, A.STOP, False, "stop"),
        (K.GRID, A.START, False, "grid_start"), (K.GRID, A.ADJUST, False, "grid_adjust"),
        (K.SOLAR, A.START, True, "solar_start"), (K.SOLAR, A.ADJUST, True, "solar_adjust"),
        (K.WAIT, A.STOP, True, "stop"), (K.WAIT, A.NONE, True, "wait_sun"), (K.WAIT, A.NONE, False, "wait")])
    def test_legacy_label(self, kind: K, action: A, solar: bool, label: str) -> None:
        d = ChargeDecision(kind, action, None, "", solar_window=solar)
        assert d.legacy_label == label


class TestControls:
    def test_effective_target(self) -> None:
        assert controls().effective_target(T0) == 80
        trip = controls(trip_enabled=True, trip_departure=T0 + timedelta(hours=1))
        assert trip.effective_target(T0) == 100
        assert trip.effective_target(T0 + timedelta(hours=2)) == 80
        assert not controls(trip_enabled=True).trip_active(T0)


class TestMemory:
    def test_round_trip(self) -> None:
        m = EvMemory(amps_low=16.1, amps_high=12.9, usage_history=[1.0, 2.5], used_today_pct=3.2,
                     last_real_soc=61.0, last_real_soc_at=T0, energy_total_kwh=12.5, kwh_at_last_soc=10.0,
                     session=ChargeSession(T0, 3.0, 2.0, 1.0, 0.0, 50.0), energy_today_kwh=1.5,
                     energy_day=date(2026, 6, 15), last_refresh_at=T0, accountant={"a": 1},
                     timers={"x": "y"}, migrated=True)
        back = EvMemory.from_dict(m.to_dict())
        assert back == m
        assert back.kwh_since_soc == 2.5

    def test_tolerant_load(self) -> None:
        m = EvMemory.from_dict({"amps_low": "bad", "usage_history": [1, "x", 2],
                                "session": {"nope": 1}, "energy_day": "never"})
        assert m.amps_low is None and m.usage_history == [1.0, 2.0] and m.session is None
        assert EvMemory.from_dict(None) == EvMemory()

    def test_session_share(self) -> None:
        s = ChargeSession(T0, total_kwh=4.0, solar_kwh=3.0)
        assert s.share_pct(s.solar_kwh) == 75 and ChargeSession(T0).share_pct(0) == 0
