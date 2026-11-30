"""NotificationController (spec 2.3) and CarController (spec 2.2 refresh / rollover) on fakes."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from custom_components.victron_solar_optimizer.ev.domain.models.daily_weather import DailyWeather
from custom_components.victron_solar_optimizer.shared.models.send_result import SendResult
from tests.ev.ev_fakes import SETTINGS, EvSystem
from tests.fakes.builders import TZ, budget

S = SETTINGS
DAY = datetime(2026, 6, 15, 11, 0, tzinfo=TZ)


def system(now: datetime = DAY, mode: str = "auto", **plug) -> EvSystem:  # noqa: ANN003
    ev = EvSystem(now)
    ev.car_plugged(**plug)
    ev.flow()
    ev.registry.set("charge_mode", mode)
    ev.registry.set("ev_dry_run", True)
    ev.controller.activate()
    ev.scheduler.drop_tasks()
    ev.scheduler.timers.clear()
    return ev


def tags(ev: EvSystem) -> list[str]:
    return [n.tag for n in ev.notify.sent]


class TestPlugged:
    def test_plugged_after_one_minute_once(self) -> None:
        ev = system()
        ev.bus.publish(budget(published_at=DAY, surplus_left_today_kwh=7.2))
        ev.tick()
        assert tags(ev) == []
        ev.clock.advance(timedelta(minutes=1))
        ev.tick()
        assert tags(ev) == ["ev_plugged"]
        assert ev.notify.sent[0].message.startswith("Charging on solar: about 7 kWh")
        assert ev.notify.sent[0].data == {"group": "ev"}
        ev.clock.advance(timedelta(minutes=5))
        ev.tick()
        assert tags(ev) == ["ev_plugged"]

    def test_not_in_now_or_off_or_trip(self) -> None:
        for mode in ("now_grid", "off"):
            ev = system(mode=mode)
            ev.tick()
            ev.clock.advance(timedelta(minutes=2))
            ev.tick()
            assert "ev_plugged" not in tags(ev)


class TestSessionSummary:
    def test_once_per_session_when_target_reached(self) -> None:
        ev = system(mode="now_grid", switch="on", limit=25, soc=79)
        ev.set(S.charger_power, 7200, {"unit_of_measurement": "W"})
        ev.flow(pv=0, grid=7700, bat=0, cons=7700)
        for _ in range(10):                      # 10 x 30 s at 7.2 kW = 0.6 kWh -> soc 79 + 1.67
            ev.tick()
            ev.clock.advance(timedelta(seconds=30))
        assert ev.controller.last.decision.legacy_label == "stop"
        ev.set(S.charger_switch, "off")
        ev.set(S.charger_power, 0, {"unit_of_measurement": "W"})
        ev.tick()
        ev.clock.advance(timedelta(minutes=2))
        ev.tick()
        assert tags(ev).count("ev_session_summary") == 1
        msg = [n for n in ev.notify.sent if n.tag == "ev_session_summary"][0].message
        assert msg == "Car about 80 % · 0.6 kWh · 0 % from solar."
        ev.clock.advance(timedelta(minutes=5))
        ev.tick()
        assert tags(ev).count("ev_session_summary") == 1


class TestFullIdle:
    def test_after_two_hours_above_94(self) -> None:
        ev = system(soc=96)
        ev.tick()
        ev.clock.advance(timedelta(hours=2))
        ev.tick()
        assert tags(ev) == ["ev_full_idle"]
        ev.clock.advance(timedelta(hours=2))
        ev.tick()
        assert tags(ev) == ["ev_full_idle"]


class TestScheduled:
    def test_plug_sun(self) -> None:
        ev = system(status="available")
        ev.set(S.car_plugged, "off")
        ev.bus.publish(budget(published_at=DAY, surplus_left_today_kwh=8.0))
        ev.tick()
        assert asyncio.run(ev.notifications.async_plug_sun(DAY)) is True
        assert tags(ev) == ["ev_plug_sun"]

    def test_plug_sun_needs_budget_and_window(self) -> None:
        ev = system(status="available")
        ev.set(S.car_plugged, "off")
        ev.tick()                                         # meter budget: 0 kWh today
        assert asyncio.run(ev.notifications.async_plug_sun(DAY)) is False

    def test_evening_sets_grid_tonight_through_registry(self) -> None:
        evening = datetime(2026, 6, 15, 20, 0, tzinfo=TZ)
        ev = system(now=evening, soc=30)
        ev.tick()
        ev.weather = [DailyWeather(evening.date() + timedelta(days=i), "rainy") for i in range(7)]
        advice = asyncio.run(ev.notifications.async_evening(evening))
        assert advice is not None and advice.grid_tonight
        assert ev.registry.get("grid_charge_tonight") is True
        assert ev.registry.get("grid_target_soc") == advice.grid_target
        assert tags(ev) == ["ev_evening_plan"]
        ev.notifications.reset_grid_tonight()
        assert ev.registry.get("grid_charge_tonight") is False

    def test_quiet_hours_queue_b15(self) -> None:
        night = datetime(2026, 6, 15, 23, 0, tzinfo=TZ)
        ev = system(now=night)
        result = asyncio.run(ev.notifications._notify("full_idle", "t", "m", night))
        assert result is SendResult.QUEUED and ev.notify.outbox.queued


class TestCarController:
    def test_refresh_rules(self) -> None:
        ev = system(status="available")
        ev.set(S.car_plugged, "off")
        ev.tick()
        assert asyncio.run(ev.car.async_maybe_refresh(DAY)) is True
        assert ev.calls("button") == [("button", "press", {"entity_id": S.car_refresh})]
        assert asyncio.run(ev.car.async_maybe_refresh(DAY + timedelta(minutes=10))) is False  # 15 min
        ev.set(S.car_plugged, "on")
        ev.tick()
        assert asyncio.run(ev.car.async_maybe_refresh(DAY + timedelta(minutes=20))) is False  # plugged

    def test_refresh_skipped_in_off_mode(self) -> None:
        ev = system(mode="off", status="available")
        ev.set(S.car_plugged, "off")
        ev.tick()
        assert asyncio.run(ev.car.async_maybe_refresh(DAY)) is False

    def test_arrival_refresh_after_10_min(self) -> None:
        ev = system(status="available")
        ev.set(S.car_plugged, "off")
        ev.tick()
        ev.car.on_arrived_home(ev.scheduler, DAY, lambda: True)
        assert ev.scheduler.timers[0][0] == timedelta(minutes=10)
        ev.scheduler.fire_timers(DAY + timedelta(minutes=10))
        asyncio.run(ev.scheduler.run_tasks())
        assert ev.calls("button")

    def test_rollover(self) -> None:
        ev = system()
        ev.repo.memory.used_today_pct = 7.04
        ev.car.rollover()
        assert ev.repo.memory.usage_history == [7.0] and ev.repo.memory.used_today_pct == 0.0
