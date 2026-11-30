"""Dry run as wired in EvModule: notifications only logged, no automatic car refresh, and cutover
(dry run OFF) does not swallow the first real session summary / full-idle message."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from tests.ev.ev_fakes import SETTINGS, EvSystem
from tests.fakes.builders import TZ

S = SETTINGS
DAY = datetime(2026, 6, 15, 11, 0, tzinfo=TZ)


def system(dry_run: bool = True, mode: str = "auto", **plug) -> EvSystem:  # noqa: ANN003
    ev = EvSystem(DAY, module_dry_run=True)
    ev.car_plugged(**plug)
    ev.flow()
    ev.registry.set("charge_mode", mode)
    ev.registry.set("ev_dry_run", dry_run)
    ev.controller.activate()
    ev.scheduler.drop_tasks()
    ev.scheduler.timers.clear()
    return ev


def tags(ev: EvSystem) -> list[str]:
    return [n.tag for n in ev.notify.sent]


def charge_to_target(ev: EvSystem) -> None:
    """Now-grid session from 79 % until the stop decision, then the charger off for 2 min."""
    ev.set(S.charger_power, 7200, {"unit_of_measurement": "W"})
    ev.flow(pv=0, grid=7700, bat=0, cons=7700)
    for _ in range(10):
        ev.tick()
        ev.clock.advance(timedelta(seconds=30))
    ev.set(S.charger_switch, "off")
    ev.set(S.charger_power, 0, {"unit_of_measurement": "W"})
    ev.tick()
    ev.clock.advance(timedelta(minutes=2))
    ev.tick()


class TestNotificationsInDryRun:
    def test_logged_not_sent_and_visible_on_status(self) -> None:
        ev = system(mode="now_grid", switch="on", limit=25, soc=79)
        charge_to_target(ev)
        assert tags(ev) == []
        suppressed = ev.sinks["ev_status"].attributes["dry_run_notifications"]
        assert any("ev_session_summary" in line for line in suppressed)

    def test_cutover_sends_the_summary_logged_in_dry_run(self) -> None:
        ev = system(mode="now_grid", switch="on", limit=25, soc=79)
        charge_to_target(ev)
        assert ev.repo.memory.timers.get("summary_sent_for")     # marked (dry run)
        assert ev.notifications.forget_dry_run() == ["session_summary"]
        ev.registry.set("ev_dry_run", False)
        ev.clock.advance(timedelta(seconds=30))
        ev.tick()
        assert tags(ev) == ["ev_session_summary"]
        ev.clock.advance(timedelta(minutes=5))
        ev.tick()
        assert tags(ev) == ["ev_session_summary"]                # still once per session

    def test_forget_after_restart_in_dry_run(self) -> None:
        ev = system()
        ev.notifications.restore("2026-06-15T09:00:00+02:00", dry_run=True)
        assert ev.notifications.forget_dry_run() == ["session_summary"]
        assert ev.notifications.summary_sent_for is None

    def test_live_send_is_not_forgotten(self) -> None:
        ev = system(dry_run=False, mode="now_grid", switch="on", limit=25, soc=79)
        charge_to_target(ev)
        assert tags(ev) == ["ev_session_summary"]
        assert ev.notifications.forget_dry_run() == []
        assert ev.notifications.summary_sent_for is not None

    def test_full_idle_resent_after_cutover(self) -> None:
        ev = system(soc=96)
        ev.tick()
        ev.clock.advance(timedelta(hours=2))
        ev.tick()
        assert tags(ev) == []
        assert ev.notifications.forget_dry_run() == ["full_idle"]
        ev.registry.set("ev_dry_run", False)
        ev.clock.advance(timedelta(minutes=1))
        ev.tick()
        assert tags(ev) == ["ev_full_idle"]


class TestCarRefreshInDryRun:
    def test_no_automatic_refresh_in_dry_run(self) -> None:
        ev = system(status="available")
        ev.set(S.car_plugged, "off")
        ev.tick()
        assert asyncio.run(ev.car.async_maybe_refresh(DAY)) is False
        assert ev.calls("button") == []

    def test_flag_read_on_every_call(self) -> None:
        ev = system(status="available")
        ev.set(S.car_plugged, "off")
        ev.tick()
        ev.registry.set("ev_dry_run", False)
        assert asyncio.run(ev.car.async_maybe_refresh(DAY)) is True

    def test_manual_refresh_presses_in_dry_run_and_is_remembered(self) -> None:
        ev = system(status="available")
        assert asyncio.run(ev.car.async_force_refresh(DAY)) is True
        assert ev.calls("button") == [("button", "press", {"entity_id": S.car_refresh})]
        assert ev.repo.memory.last_refresh_at == DAY
