"""EV test fakes: scheduler, a wired EV system on FakeHass (entity ids of this installation)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from datetime import datetime, time, timedelta
from typing import Any

from custom_components.victron_solar_optimizer.ev.budget.bus_budget_provider import BusBudgetProvider
from custom_components.victron_solar_optimizer.ev.budget.meter_budget_provider import MeterBudgetProvider
from custom_components.victron_solar_optimizer.ev.controllers.car_controller import CarController
from custom_components.victron_solar_optimizer.ev.controllers.demand_publisher import DemandPublisher
from custom_components.victron_solar_optimizer.ev.controllers.ev_controller import EvController
from custom_components.victron_solar_optimizer.ev.controllers.ev_controls_reader import EvControlsReader
from custom_components.victron_solar_optimizer.ev.controllers.notification_controller import (
    NotificationController,
)
from custom_components.victron_solar_optimizer.ev.controllers.scheduler import (
    ChangeCallback,
    Scheduler,
    TimeCallback,
    Unsub,
)
from custom_components.victron_solar_optimizer.ev.controllers.session_controller import SessionController
from custom_components.victron_solar_optimizer.ev.controllers.status_reporter import StatusReporter
from custom_components.victron_solar_optimizer.ev.domain.notifications.notification_texts import (
    NotificationTexts,
)
from custom_components.victron_solar_optimizer.ev.domain.planning.evening_advisor import EveningAdvisor
from custom_components.victron_solar_optimizer.ev.domain.policies.policy_factory import PolicyFactory
from custom_components.victron_solar_optimizer.ev.services.car_service import CarService
from custom_components.victron_solar_optimizer.ev.services.charger_service import ChargerService
from custom_components.victron_solar_optimizer.ev.services.ev_memory_repository import EvMemoryRepository
from custom_components.victron_solar_optimizer.ev.services.dry_run_notifier import DryRunNotifier
from custom_components.victron_solar_optimizer.ev.services.ev_settings import EvSettings
from custom_components.victron_solar_optimizer.ev.services.ev_state_reader import EvStateReader
from custom_components.victron_solar_optimizer.shared.bus.message_bus import MessageBus
from custom_components.victron_solar_optimizer.shared.models.notification import Notification
from custom_components.victron_solar_optimizer.shared.models.notification_outbox import NotificationOutbox
from custom_components.victron_solar_optimizer.shared.models.quiet_hours import QuietHours
from custom_components.victron_solar_optimizer.shared.models.send_result import SendResult
from custom_components.victron_solar_optimizer.shared.services.control_registry import ControlRegistry
from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from custom_components.victron_solar_optimizer.shared.services.storage_section import StorageSection
from custom_components.victron_solar_optimizer.shared.victron.cerbo_entity_map import CerboEntityMap
from custom_components.victron_solar_optimizer.shared.victron.cerbo_entity_role import CerboEntityRole as R
from custom_components.victron_solar_optimizer.shared.victron.power_flow_reader import PowerFlowReader
from tests.fakes.fake_clock import FakeClock
from tests.fakes.fake_hass import FakeHass
from tests.fakes.fake_store import FakeStore

DUO = "yard_duosida_mode3_32a"
MX = "yard_2019_mx_30"

SETTINGS = EvSettings(
    charger_power=f"sensor.{DUO}_power", charger_current=f"sensor.{DUO}_current",
    charger_voltage=f"sensor.{DUO}_voltage", charger_status=f"sensor.{DUO}_status",
    charger_switch=f"switch.{DUO}_charging", charger_max_current=f"number.{DUO}_max_current",
    charger_autostart=f"switch.{DUO}_plug_and_charge", phases=1, on_ac_out=True,
    car_soc=f"sensor.{MX}_charge_level", car_plugged=f"binary_sensor.{MX}_plugged_in",
    car_tracker=f"device_tracker.{MX}_device_tracker", car_refresh=f"button.{MX}_refresh_status",
    capacity_kwh=36.0, weather_entity="weather.home",
)

CERBO = CerboEntityMap(portal_id="gx", entities={
    R.GRID_POWER_L1: ("sensor.gx_device_grid_power_l1_2",),
    R.CONSUMPTION_L1: ("sensor.gx_device_consumption_power_l1_2",),
    R.PV_POWER: ("sensor.gx_device_pv_power_2",),
    R.BATTERY_SOC: ("sensor.gx_device_dc_battery_charge_2",),
    R.BATTERY_POWER: ("sensor.gx_device_dc_battery_power_2",),
})


class FakeScheduler(Scheduler):
    """Records registrations; ``fire_*`` helpers trigger them; spawned coroutines are collected."""

    def __init__(self) -> None:
        self.intervals: list[tuple[timedelta, TimeCallback]] = []
        self.dailies: list[tuple[time, TimeCallback]] = []
        self.changes: list[tuple[list[str], ChangeCallback]] = []
        self.timers: list[tuple[timedelta, TimeCallback]] = []
        self.tasks: list[Coroutine[Any, Any, Any]] = []
        self.started: list[Callable[[], None]] = []

    def _unsub(self, lst: list, item: Any) -> Unsub:
        def unsub() -> None:
            if item in lst:
                lst.remove(item)
        return unsub

    def every(self, interval: timedelta, cb: TimeCallback) -> Unsub:
        item = (interval, cb)
        self.intervals.append(item)
        return self._unsub(self.intervals, item)

    def daily(self, at: time, cb: TimeCallback) -> Unsub:
        item = (at, cb)
        self.dailies.append(item)
        return self._unsub(self.dailies, item)

    def on_change(self, entity_ids: list[str], cb: ChangeCallback) -> Unsub:
        item = (entity_ids, cb)
        self.changes.append(item)
        return self._unsub(self.changes, item)

    def later(self, delay: timedelta, cb: TimeCallback) -> Unsub:
        item = (delay, cb)
        self.timers.append(item)
        return self._unsub(self.timers, item)

    def spawn(self, coro: Coroutine[Any, Any, Any]) -> None:
        self.tasks.append(coro)

    def at_started(self, cb: Callable[[], None]) -> Unsub:
        self.started.append(cb)
        return lambda: None

    async def run_tasks(self) -> None:
        while self.tasks:
            await self.tasks.pop(0)

    def fire_timers(self, now: datetime) -> None:
        timers, self.timers = self.timers, []
        for _, cb in timers:
            cb(now)

    def drop_tasks(self) -> None:
        for coro in self.tasks:
            coro.close()
        self.tasks.clear()


class RecordingNotify:
    """Stand-in for NotifyService.async_send using the real outbox (quiet hours queue)."""

    def __init__(self) -> None:
        self.outbox = NotificationOutbox(QuietHours())
        self.sent: list[Notification] = []

    async def async_send(self, n: Notification, now: datetime) -> SendResult:
        result = self.outbox.decide(n, now)
        if result is SendResult.SENT:
            self.sent.append(n)
            self.outbox.mark_sent(n, now)
        return result


class SinkRecorder:
    def __init__(self) -> None:
        self.state: Any = None
        self.attributes: dict[str, Any] = {}

    def update_status(self, state: Any, attributes: Any = None) -> None:
        self.state, self.attributes = state, dict(attributes or {})


class EvSystem:
    """The EV module's internals wired on FakeHass / FakeClock / FakeScheduler (like EvModule)."""

    def __init__(self, now: datetime, settings: EvSettings = SETTINGS, bus: MessageBus | None = None,
                 inverter_max_w: float | None = 4000.0, module_dry_run: bool = False) -> None:
        """``module_dry_run``: wire dry run like EvModule (DryRunNotifier, no automatic car
        refresh in dry run). Off by default so the other tests see every notification."""
        self.hass = FakeHass()
        self.clock = FakeClock(now)
        self.bus = bus or MessageBus()
        self.scheduler = FakeScheduler()
        self.registry = ControlRegistry()
        self.controls = EvControlsReader(self.registry)
        for key in self.registry.keys():
            self.registry.mark_restored(key)
        self.store = FakeStore()
        self.repo = EvMemoryRepository(StorageSection(self.store, "ev_memory"))
        self.power_flow = PowerFlowReader(StateReader(self.hass), CERBO)
        self.reader = EvStateReader(self.hass, settings, self.power_flow, self.clock)
        self.sleeps: list[float] = []

        async def sleep(s: float) -> None:
            self.sleeps.append(s)

        self.charger = ChargerService(self.hass, settings, sleep=sleep)
        self.car_service = CarService(self.hass, self.reader, settings)
        self.sessions = SessionController(self.repo)
        self.demand = DemandPublisher(self.bus, settings)
        dry = (lambda: self.controls.read().dry_run) if module_dry_run else (lambda: False)
        self.car = CarController(self.repo, self.car_service, settings.capacity_kwh,
                                 lambda: self.controls.read().mode, dry_run_fn=dry)
        self.notify = RecordingNotify()
        self.notifier = DryRunNotifier(self.notify.async_send, dry)
        self.texts = NotificationTexts("MX-30", settings.kwh_per_pct)
        self.weather: list | None = None

        async def weather() -> list | None:
            return self.weather

        self.notifications = NotificationController(
            self.notifier.async_send, self.controls, EveningAdvisor(self.texts), self.texts, weather,
            self.car.daily_use)
        self.sinks = {k: SinkRecorder() for k in ("ev_status", "ev_session", "ev_trip", "ev_schedule",
                                                   "car_soc_estimate", "ev_usage", "car_learned_current")}
        self.reporter = StatusReporter(self.sinks, suppressed_fn=lambda: self.notifier.last_suppressed)
        self.budget = BusBudgetProvider(self.bus, MeterBudgetProvider(self.power_flow))
        self.controller = EvController(
            reader=self.reader, budget=self.budget, policies=PolicyFactory(), charger=self.charger,
            sessions=self.sessions, demand=self.demand, car=self.car, notifications=self.notifications,
            controls=self.controls, repo=self.repo, scheduler=self.scheduler, reporter=self.reporter,
            clock=self.clock, inverter_max_w=inverter_max_w)

    # --- state helpers -------------------------------------------------------------------------
    def set(self, entity_id: str, state: object, attrs: dict | None = None,
            changed: datetime | None = None) -> None:
        self.hass.states.set(entity_id, state, attrs, at=changed or self.clock.now())

    def car_plugged(self, soc: float = 50, status: str = "suspended_ev", switch: str = "off",
                    limit: float = 10, changed: datetime | None = None) -> None:
        old = changed or self.clock.now() - timedelta(hours=1)
        self.set(SETTINGS.charger_status, status, changed=old)
        self.set(SETTINGS.charger_switch, switch, changed=old)
        self.set(SETTINGS.charger_max_current, limit, {"min": 6, "max": 32, "step": 1}, changed=old)
        self.set(SETTINGS.charger_autostart, "off", changed=old)
        self.set(SETTINGS.charger_power, 0, {"unit_of_measurement": "W"})
        self.set(SETTINGS.charger_current, 0)
        self.set(SETTINGS.charger_voltage, 230)
        self.set(SETTINGS.car_soc, soc, {"friendly_name": "2019 MX-30 Charge level"}, changed=old)
        self.set(SETTINGS.car_plugged, "on")
        self.set(SETTINGS.car_tracker, "home")
        self.set(SETTINGS.car_refresh, (old - timedelta(hours=1)).isoformat())

    def flow(self, pv: float = 4000, grid: float = 0, bat: float = 0, cons: float = 500,
             soc: float = 60) -> None:
        for eid, v in (("sensor.gx_device_pv_power_2", pv), ("sensor.gx_device_grid_power_l1_2", grid),
                       ("sensor.gx_device_dc_battery_power_2", bat),
                       ("sensor.gx_device_consumption_power_l1_2", cons),
                       ("sensor.gx_device_dc_battery_charge_2", soc)):
            self.set(eid, v, {"unit_of_measurement": "W"} if eid.endswith("power_2") else None)

    def tick(self, reason: str = "tick"):  # noqa: ANN201
        return asyncio.run(self.controller.async_tick(reason))

    def calls(self, domain: str | None = None) -> list[tuple[str, str, dict]]:
        return [c for c in self.hass.services.calls if domain is None or c[0] == domain]
