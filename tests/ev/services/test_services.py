"""EvStateReader, ChargerService, CarService, budget providers, memory repository, weather parse."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from custom_components.victron_solar_optimizer.ev.budget.bus_budget_provider import BusBudgetProvider
from custom_components.victron_solar_optimizer.ev.budget.meter_budget_provider import MeterBudgetProvider
from custom_components.victron_solar_optimizer.ev.domain.models.charger_command import ChargerCommand as C
from custom_components.victron_solar_optimizer.ev.domain.models.charger_status import ChargerStatus
from custom_components.victron_solar_optimizer.ev.domain.models.ev_memory import EvMemory
from custom_components.victron_solar_optimizer.ev.services.charger_service import ChargerService
from custom_components.victron_solar_optimizer.ev.services.ev_memory_repository import EvMemoryRepository
from custom_components.victron_solar_optimizer.ev.services.ev_settings import EvSettings
from custom_components.victron_solar_optimizer.ev.services.weather_reader import WeatherReader
from custom_components.victron_solar_optimizer.shared.bus.message_bus import MessageBus
from custom_components.victron_solar_optimizer.shared.contracts.permission_reason import PermissionReason
from custom_components.victron_solar_optimizer.shared.services.storage_section import StorageSection
from tests.ev.ev_fakes import SETTINGS, EvSystem
from tests.fakes.builders import TZ, budget, permission
from tests.fakes.fake_hass import FakeHass
from tests.fakes.fake_store import FakeStore

NOW = datetime(2026, 6, 15, 12, 0, tzinfo=TZ)
S = SETTINGS


class TestEvSettings:
    def test_from_getter(self) -> None:
        raw = {"charger_power_entity": "sensor.p", "charger_phases": "3", "charger_on_ac_out": False,
               "car_capacity_kwh": 50, "car_soc_entity": "", "weather_entity": "weather.home"}
        s = EvSettings.from_getter(raw.get)
        assert (s.charger_power, s.phases, s.on_ac_out, s.capacity_kwh) == ("sensor.p", 3, False, 50.0)
        assert s.car_soc is None and s.kwh_per_pct == 0.5 and s.weather_entity == "weather.home"
        assert EvSettings.from_getter({}.get).capacity_kwh == 36.0


class TestEvStateReader:
    def test_snapshot(self) -> None:
        ev = EvSystem(NOW)
        ev.car_plugged(soc=61, status="charging", switch="on", limit=16)
        ev.set(S.charger_power, 3.6, {"unit_of_measurement": "kW"})
        ev.set(S.charger_voltage, 0)
        ev.flow(pv=3000, grid=-200, bat=500, cons=4000)
        snap = ev.reader.snapshot(NOW)
        assert snap.status is ChargerStatus.CHARGING and snap.power_w == 3600
        assert snap.volts == 230.0 and snap.switch_on and snap.limit_a == 16
        assert (snap.limit_min_a, snap.limit_max_a) == (6, 32)
        assert snap.car_soc_raw == 61 and snap.plugged_in and snap.home and snap.connected
        assert snap.flow.grid_w == -200 and snap.sun_up and snap.autostart_on is False
        assert ev.reader.car_name() == "2019 MX-30"

    def test_missing_entities_and_attr_range(self) -> None:
        ev = EvSystem(NOW)
        snap = ev.reader.snapshot(NOW)
        assert snap.limit_a is None and not snap.switch_on and snap.status is ChargerStatus.UNKNOWN
        assert snap.home is None and not snap.connected     # tracker missing: unknown, but no plug
        ev.set(S.car_tracker, "unavailable")
        ev.set(S.charger_status, "charging")
        assert ev.reader.snapshot(NOW).connected             # car cloud outage must not stop a charge
        ev.set(S.car_tracker, "not_home")
        assert not ev.reader.snapshot(NOW).connected
        ev.set(S.charger_max_current, "unavailable", {"min": 8, "max": 16})
        assert ev.reader.limit_range() == (8, 16, 1.0)
        no_car = EvSystem(NOW, settings=EvSettings(charger_status="sensor.s"))
        assert no_car.reader.snapshot(NOW).home is None and no_car.reader.car_name() == "Car"


class TestChargerService:
    def test_dry_run_never_calls(self) -> None:
        hass = FakeHass()
        svc = ChargerService(hass, S)
        res = asyncio.run(svc.async_apply([C.set_current(10), C.switch(True), C.autostart(True)], True, NOW))
        assert hass.services.calls == [] and res.would_write == ["set_current=10", "switch=on", "autostart=on"]
        assert svc.guard.attempts == 0

    def test_writes_and_errors(self) -> None:
        hass = FakeHass()
        slept: list[float] = []

        async def sleep(s: float) -> None:
            slept.append(s)

        async def failing(domain: str, service: str, data: dict | None = None, **_: object) -> None:
            if service == "turn_on":
                raise RuntimeError("wallbox timeout")
            hass.services.calls.append((domain, service, dict(data or {})))

        hass.services.async_call = failing  # type: ignore[method-assign]
        svc = ChargerService(hass, S, sleep=sleep)
        res = asyncio.run(svc.async_apply([C.set_current(10), C.switch(True)], False, NOW))
        assert res.written == ["set_current=10"] and "wallbox timeout" in res.errors[0]
        assert slept == [2.0] and svc.guard.attempts == 1

    def test_unconfigured_entity_skipped(self) -> None:
        svc = ChargerService(FakeHass(), EvSettings())
        res = asyncio.run(svc.async_apply([C.autostart(True)], False, NOW))
        assert res.skipped and not res.written


class TestCarService:
    def test_rate_limit_uses_button_state(self) -> None:
        ev = EvSystem(NOW)
        ev.set(S.car_refresh, (NOW - timedelta(minutes=10)).isoformat())
        assert not ev.car_service.can_refresh(NOW)
        assert asyncio.run(ev.car_service.async_refresh(NOW, force=True))
        ev.set(S.car_refresh, (NOW - timedelta(minutes=16)).isoformat())
        assert not ev.car_service.can_refresh(NOW + timedelta(minutes=1))   # our own press counts
        assert ev.car_service.can_refresh(NOW + timedelta(minutes=16))


class TestBudgetProviders:
    def test_meter(self) -> None:
        ev = EvSystem(NOW)
        ev.flow(soc=77)
        view = MeterBudgetProvider(ev.power_flow).current(NOW)
        assert view.source == "meter" and view.budget.battery_share == 1.0 and view.budget.house_soc_pct == 77
        assert not view.permission.allowed and view.permission.reason is PermissionReason.SOLAR_DISABLED

    def test_bus_fresh_stale_and_permission(self) -> None:
        ev = EvSystem(NOW)
        bus = MessageBus()
        p = BusBudgetProvider(bus, MeterBudgetProvider(ev.power_flow))
        assert p.current(NOW).source == "meter (no solar budget)"
        bus.publish(budget(published_at=NOW, battery_share=0.3))
        bus.publish(permission(published_at=NOW, allowed=True, max_discharge_w=2000.0))
        view = p.current(NOW)
        assert (view.source, view.battery_share, view.battery_allowed_w) == ("solar", 0.3, 2000.0)
        late = NOW + timedelta(minutes=31)
        view = p.current(late)
        assert view.source == "meter (solar budget stale)" and not view.permission.allowed


class TestRepositoryAndWeather:
    def test_repository_round_trip(self) -> None:
        store = FakeStore()
        repo = EvMemoryRepository(StorageSection(store, "ev_memory"))

        async def scenario() -> EvMemory:
            await repo.async_load()
            repo.memory.amps_low = 16.1
            repo.save()
            await repo.async_flush()
            again = EvMemoryRepository(StorageSection(store, "ev_memory"))
            return await again.async_load()

        assert asyncio.run(scenario()).amps_low == 16.1

    def test_weather_parse(self) -> None:
        resp = {"weather.home": {"forecast": [
            {"datetime": "2026-11-29T22:00:00+00:00", "condition": "sunny"},
            {"datetime": "bad", "condition": "rainy"},
            {"datetime": "2026-11-30T22:00:00+00:00", "condition": "rainy"}]}}
        days = WeatherReader.parse(resp, "weather.home", TZ)
        assert [(d.day.isoformat(), d.condition) for d in days] == [("2026-11-30", "sunny"),
                                                                    ("2026-12-01", "rainy")]
        assert WeatherReader.parse(None, "weather.home", TZ) == []
