"""SolarStateReader, VictronService (dry run never writes) and VrmEntityResolver with FakeHass."""

from __future__ import annotations

import asyncio
from datetime import time, timedelta

import pytest

from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from custom_components.victron_solar_optimizer.shared.victron.power_flow_reader import PowerFlowReader
from custom_components.victron_solar_optimizer.solar.domain.models.battery_plan import BatteryPlan
from custom_components.victron_solar_optimizer.solar.domain.models.plan_mode import PlanMode
from custom_components.victron_solar_optimizer.solar.domain.models.signal_means import SignalMeans
from custom_components.victron_solar_optimizer.solar.services.solar_state_reader import SolarStateReader
from custom_components.victron_solar_optimizer.solar.services.victron_service import VictronService
from custom_components.victron_solar_optimizer.solar.services.vrm_entity_resolver import VrmEntityResolver
from tests.fakes.fake_clock import FakeClock
from tests.fakes.fake_hass import FakeHass
from tests.solar.replay.solar_replay_harness import CERBO, MPPT
from tests.solar.solar_builders import at

SETPOINT = "number.gx_device_ac_power_setpoint_2"
MIN_SOC = "number.gx_device_ess_min_soc_limit_2"


def plan(setpoint: int, min_soc: int) -> BatteryPlan:
    return BatteryPlan(PlanMode.EXPORT, setpoint, min_soc, 100.0, 0.5, max(-setpoint, 0), "test")


def make_hass() -> FakeHass:
    hass = FakeHass()
    hass.states.set("sensor.gx_device_dc_battery_charge_2", "62", at=at(9))
    hass.states.set("sensor.gx_device_pv_power_2", "2.5", {"unit_of_measurement": "kW"})
    hass.states.set("sensor.gx_device_consumption_power_l1_2", "700", {"unit_of_measurement": "W"})
    hass.states.set(f"{MPPT[0]}_yield_today_2", "3.0", {"unit_of_measurement": "kWh"})
    hass.states.set(f"{MPPT[1]}_yield_today_2", "2500", {"unit_of_measurement": "Wh"})
    hass.states.set(f"{MPPT[0]}_yield_yesterday_2", "4.0", at=at(21, 20, day_offset=-1))
    hass.states.set(f"{MPPT[1]}_yield_yesterday_2", "3.5", at=at(21, 21, day_offset=-1))
    hass.states.set(SETPOINT, "30")
    hass.states.set(MIN_SOC, "20")
    return hass


def reader(hass: FakeHass, now=None) -> SolarStateReader:  # noqa: ANN001
    clock = FakeClock(now or at(12), sunrise=time(7, 46), sunset=time(16, 44))
    return SolarStateReader(hass, PowerFlowReader(StateReader(hass), CERBO), clock)  # type: ignore[arg-type]


class TestSolarStateReader:
    def test_snapshot(self) -> None:
        r = reader(make_hass())
        snap = r.snapshot(SignalMeans(2000, 1800, 600, 650), at(12))
        assert snap.soc_pct == 62 and snap.flow.pv_w == 2500
        assert snap.mppt_yield_today_kwh == pytest.approx(5.5)
        assert snap.sun_up and snap.sun.start == at(7, 46)
        assert (snap.pv_mean15_w, snap.house_no_ev_mean60_w) == (2000, 650)

    def test_sun_window_is_tomorrows_after_sunset(self) -> None:
        r = reader(make_hass())
        assert r.sun_window(at(17)).start == at(7, 46, day_offset=1)
        assert r.sun_window(at(6)).start == at(7, 46)

    def test_mppt_pairs_and_soc_changed(self) -> None:
        r = reader(make_hass())
        y = r.mppt_yields()
        assert [m.today_kwh for m in y] == [3.0, 2.5]
        assert [m.yesterday_kwh for m in y] == [4.0, 3.5]
        assert y[0].yesterday_changed_at == at(21, 20, day_offset=-1)
        assert r.soc_last_changed() == at(9)
        assert r.consumption_w() == 700 and r.pv_power_w() == 2500


class TestVictronService:
    def test_dry_run_never_calls_services(self) -> None:
        hass = make_hass()
        svc = VictronService(hass, CERBO, StateReader(hass))  # type: ignore[arg-type]
        res = asyncio.run(svc.async_apply(plan(-1200, 75), True, at(12)))
        assert hass.services.calls == []
        assert res.dry_run and res.would_write == {SETPOINT: -1200.0, MIN_SOC: 75.0}
        assert res.written == {}

    def test_live_writes_only_differences_setpoint_first(self) -> None:
        hass = make_hass()
        svc = VictronService(hass, CERBO, StateReader(hass))  # type: ignore[arg-type]
        res = asyncio.run(svc.async_apply(plan(-1200, 75), False, at(12)))
        assert hass.services.calls == [
            ("number", "set_value", {"entity_id": SETPOINT, "value": -1200.0}),
            ("number", "set_value", {"entity_id": MIN_SOC, "value": 75.0}),
        ]
        assert res.written == res.would_write
        hass.services.calls.clear()
        hass.states.set(SETPOINT, "-1200")
        asyncio.run(svc.async_apply(plan(-1200, 80), False, at(12)))
        assert hass.services.calls == [("number", "set_value", {"entity_id": MIN_SOC, "value": 80.0})]

    def test_no_change_no_write(self) -> None:
        hass = make_hass()
        svc = VictronService(hass, CERBO, StateReader(hass))  # type: ignore[arg-type]
        res = asyncio.run(svc.async_apply(plan(30, 20), False, at(12)))
        assert hass.services.calls == [] and not res.changed

    def test_write_error_reported(self) -> None:
        hass = make_hass()

        async def boom(*_a, **_k) -> None:  # noqa: ANN002, ANN003
            raise RuntimeError("cerbo offline")

        hass.services.async_call = boom  # type: ignore[method-assign]
        svc = VictronService(hass, CERBO, StateReader(hass))  # type: ignore[arg-type]
        res = asyncio.run(svc.async_apply(plan(-500, 70), False, at(12)))
        assert set(res.errors) == {SETPOINT, MIN_SOC} and res.written == {}
        assert res.as_dict()["errors"][SETPOINT] == "cerbo offline"


class TestVrmEntityResolver:
    def test_longest_suffix_wins(self) -> None:
        ids = [f"sensor.victron_remote_monitoring_estimated_energy_{s}" for s in (
            "production_today", "production_today_remaining", "production_next_hour",
            "production_tomorrow", "consumption_today", "consumption_tomorrow")]
        found = VrmEntityResolver().resolve([(e, None) for e in reversed(ids)] + [("weather.home", None)])
        assert found["pv_today_kwh"].endswith("production_today")
        assert found["pv_remaining_kwh"].endswith("today_remaining")
        assert len(found) == 6

    def test_unique_id_match(self) -> None:
        found = VrmEntityResolver().resolve([("sensor.renamed", "abc_estimated_energy_production_tomorrow")])
        assert found == {"pv_tomorrow_kwh": "sensor.renamed"}


def test_snapshot_timedelta_sanity() -> None:
    assert reader(make_hass()).sun_window(at(12)).duration == timedelta(hours=8, minutes=58)
