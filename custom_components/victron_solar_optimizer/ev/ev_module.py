"""Car charging module; works with or without the solar module (sub-composition root of ev/)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from collections.abc import Mapping
from typing import Any

from homeassistant.const import Platform
from homeassistant.helpers.entity import Entity
from homeassistant.util import dt as dt_util

from ..shared.migration.legacy_helper_importer import LegacyHelperImporter
from ..shared.migration.legacy_mirror import LegacyMirror
from ..shared.module import OptimizerModule
from ..shared.module_context import ModuleContext
from ..shared.services.control_registry import ControlRegistry
from .budget.bus_budget_provider import BusBudgetProvider
from .budget.meter_budget_provider import MeterBudgetProvider
from .controllers.car_controller import CarController
from .controllers.demand_publisher import DemandPublisher
from .controllers.ev_controller import EvController
from .controllers.ev_controls_reader import EvControlsReader
from .controllers.notification_controller import NotificationController
from .controllers.scheduler import Unsub
from .controllers.session_controller import SessionController
from .controllers.status_reporter import StatusReporter
from .domain.notifications.notification_texts import NotificationTexts
from .domain.planning.evening_advisor import EveningAdvisor
from .domain.policies.policy_factory import PolicyFactory
from .domain.rules.start_retry_guard import StartRetryGuard
from .entities.car_refresh_button import CarRefreshButton
from .entities.car_soc_estimate_sensor import CarSocEstimateSensor
from .entities.change_interval_number import ChangeIntervalNumber
from .entities.charge_mode_select import ChargeModeSelect
from .entities.ev_dry_run_switch import EvDryRunSwitch
from .entities.ev_specs import EvSpecs
from .entities.grid_charge_tonight_switch import GridChargeTonightSwitch
from .entities.grid_target_soc_number import GridTargetSocNumber
from .entities.learned_current_sensor import LearnedCurrentSensor
from .entities.max_amps_number import MaxAmpsNumber
from .entities.min_soc_number import MinSocNumber
from .entities.schedule_ready_at_datetime import ScheduleReadyAtDateTime
from .entities.schedule_sensor import ScheduleSensor
from .entities.schedule_target_soc_number import ScheduleTargetSocNumber
from .entities.session_sensor import SessionSensor
from .entities.status_sensor import EvStatusSensor
from .entities.target_soc_number import TargetSocNumber
from .entities.trip_departure_datetime import TripDepartureDateTime
from .entities.trip_mode_switch import TripModeSwitch
from .entities.trip_sensor import TripSensor
from .entities.usage_sensor import UsageSensor
from .ev_tuning import DEFAULT_TUNING
from .migration.ev_legacy_import import EvLegacyImport
from .services.car_service import CarService
from .services.charger_service import ChargerService
from .services.dry_run_notifier import DryRunNotifier
from .services.ev_memory_repository import EvMemoryRepository
from .services.ev_settings import EvSettings
from .services.ev_state_reader import EvStateReader
from .services.ha_scheduler import HaScheduler
from .services.weather_reader import WeatherReader

_LOGGER = logging.getLogger(__name__)


class EvModule(OptimizerModule):
    """Car charging module; works with or without the solar module.

    ``__init__`` composes the module (registry, repository, services, controllers, entities).
    ``async_start`` loads memory and runs the one-time legacy import. The first real tick happens
    only after HA has started and every control was restored (then the imported control values
    are seeded where no restore state existed); until then dry run reads ON. With the Solar
    module disabled the bus has no EnergyBudget and the meter budget is used (EV-only mode).
    """

    name = "ev"

    DRY_RUN = EvSpecs.DRY_RUN
    MEMORY_SECTION = "ev_memory"
    DEVICE_NAME = "EV charger"

    def __init__(self, context: ModuleContext) -> None:
        super().__init__(context)
        t = DEFAULT_TUNING
        hass = context.hass
        self._tuning = t
        self._registry = ControlRegistry()
        self._device = context.module_device_info(self.name, self.DEVICE_NAME,
                                                  "Car charging (charger + car)")
        self._controls = EvControlsReader(self._registry)
        self._settings = EvSettings.from_getter(context.settings.get)
        self._repo = EvMemoryRepository(context.storage.section(self.MEMORY_SECTION))
        self._reader = EvStateReader(hass, self._settings, context.power_flow, context.clock, t)
        self._scheduler = HaScheduler(hass)
        self._budget = BusBudgetProvider(context.bus, MeterBudgetProvider(context.power_flow))
        self._charger = ChargerService(hass, self._settings, StartRetryGuard(t), t)
        self._car_service = CarService(hass, self._reader, self._settings, t)
        self._sessions = SessionController(self._repo, t)
        self._demand = DemandPublisher(context.bus, self._settings, t)
        self._car = CarController(self._repo, self._car_service, self._settings.capacity_kwh,
                                  lambda: self._controls.read().mode, t,
                                  dry_run_fn=lambda: self._controls.read().dry_run)
        self._notifier = DryRunNotifier(context.notify.async_send,
                                        lambda: self._controls.read().dry_run)
        self._texts = NotificationTexts("Car", self._settings.kwh_per_pct)
        weather = WeatherReader(hass, self._settings.weather_entity, dt_util.get_default_time_zone())
        self._notifications = NotificationController(
            send=self._notifier.async_send, controls=self._controls,
            advisor=EveningAdvisor(self._texts, t), texts=self._texts,
            weather=weather.async_daily if self._settings.weather_entity else None,
            daily_use_fn=self._car.daily_use, tuning=t)
        e, d = context.entry_id, self._device
        self._sensors = {
            "ev_status": EvStatusSensor(e, d),
            "ev_session": SessionSensor(e, d),
            "ev_trip": TripSensor(e, d),
            "ev_schedule": ScheduleSensor(e, d),
            "car_soc_estimate": CarSocEstimateSensor(e, d),
            "ev_usage": UsageSensor(e, d),
            "car_learned_current": LearnedCurrentSensor(e, d),
        }
        self._reporter = StatusReporter(self._sensors,
                                        suppressed_fn=lambda: self._notifier.last_suppressed)
        self._controller = EvController(
            reader=self._reader, budget=self._budget, policies=PolicyFactory(t), charger=self._charger,
            sessions=self._sessions, demand=self._demand, car=self._car,
            notifications=self._notifications, controls=self._controls, repo=self._repo,
            scheduler=self._scheduler, reporter=self._reporter, clock=context.clock,
            inverter_max_w=context.capabilities.inverter_max_w, tuning=t)
        self._seeds: dict[str, Any] = {}
        self._unsubs: list[Unsub] = []
        self._plug_sun_timer: Unsub | None = None
        self._restored_summary: str | None = None
        self._mirror = LegacyMirror(
            LegacyHelperImporter(self._reader, dt_util.get_default_time_zone()),
            EvLegacyImport.MIRROR_HELPERS, self._mirror_seeds, self._registry,
            lambda: bool(self._registry.get(self.DRY_RUN.key)), self.name)

    # --- lifecycle -----------------------------------------------------------------------------
    async def async_start(self) -> None:
        memory = await self._repo.async_load()
        if not memory.migrated:
            importer = LegacyHelperImporter(self._reader, dt_util.get_default_time_zone())
            values = importer.read(EvLegacyImport.HELPERS)
            EvLegacyImport.apply(memory, values, self._reader.last_changed(EvLegacyImport.CAR_SOC))
            self._seeds = EvLegacyImport.control_seeds(importer.read(EvLegacyImport.CONTROL_HELPERS))
            self._repo.save()
        self._sessions.restore()
        self._restored_summary = memory.timers.get("summary_sent_for")
        self._car_service.restore(memory.last_refresh_at)
        self._texts.car = self._reader.car_name()
        self._unsubs.append(self._scheduler.at_started(self._on_started))
        _LOGGER.info("%s module started (dry run until restored: %s)", self.name,
                     self._registry.get(self.DRY_RUN.key))

    def _on_started(self) -> None:
        self._scheduler.spawn(self._async_activate())

    async def _async_activate(self) -> None:
        await self._registry.async_wait_restored()
        EvLegacyImport.seed(self._registry, self._seeds)
        self._seeds = {}
        dry_run = bool(self._registry.get(self.DRY_RUN.key))
        self._notifications.restore(self._restored_summary, dry_run=dry_run)
        self._mirror.sync()
        self._unsubs.append(self._scheduler.on_change(self._mirror.entity_ids,
                                                      lambda *_: self._mirror.sync()))
        self._unsubs.append(self._registry.listen(self._on_control_changed))
        self._start_schedules()
        self._controller.activate()
        _LOGGER.info("%s module active (dry run: %s, mode: %s)", self.name,
                     self._registry.get(self.DRY_RUN.key), self._controls.read().mode)

    def _start_schedules(self) -> None:
        s, t, st = self._scheduler, self._tuning, self._settings
        n, car = self._notifications, self._car
        self._unsubs.append(s.daily(t.usage_rollover, car.rollover))
        self._unsubs.append(s.daily(t.morning_time, lambda now: s.spawn(n.async_plug_sun(now))))
        self._unsubs.append(s.daily(t.evening_time, lambda now: s.spawn(n.async_evening(now))))
        self._unsubs.append(s.daily(t.reset_time, n.reset_grid_tonight))
        if st.charger_status:
            self._unsubs.append(s.on_change([st.charger_status], self._on_charger_status))
        if st.car_tracker:
            self._unsubs.append(s.on_change([st.car_tracker], self._on_tracker))

    def _on_charger_status(self, _entity: str, old: str | None, new: str | None) -> None:
        if old != new:
            self._scheduler.spawn(self._car.async_maybe_refresh(self._context.clock.now()))

    def _on_tracker(self, _entity: str, old: str | None, new: str | None) -> None:
        if new != "home" or old == "home":
            return
        now = self._context.clock.now()
        self._car.on_arrived_home(self._scheduler, now, lambda: self._reader.home() is not False)

        def _plug_sun(at: datetime) -> None:
            self._plug_sun_timer = None
            self._scheduler.spawn(self._notifications.async_plug_sun(at))

        self._cancel_plug_sun()
        # after the early tick refreshed the context
        self._plug_sun_timer = self._scheduler.later(timedelta(seconds=10), _plug_sun)

    def _cancel_plug_sun(self) -> None:
        if self._plug_sun_timer is not None:
            self._plug_sun_timer()
            self._plug_sun_timer = None

    def _mirror_seeds(self, values: Mapping[str, Any]) -> dict[str, Any]:
        return EvLegacyImport.mirror_seeds(values, self._registry.get(EvSpecs.CHARGE_MODE.key))

    def _on_control_changed(self, key: str, value: Any) -> None:
        if key == self.DRY_RUN.key and value is False:
            forgotten = self._notifications.forget_dry_run()
            if forgotten:
                _LOGGER.info("EV dry run off: dry-run-only %s will be sent for real", forgotten)
        elif key == self.DRY_RUN.key and value is True:
            self._mirror.sync()

    async def _async_refresh_pressed(self) -> None:
        await self._car.async_force_refresh(self._context.clock.now())

    async def async_stop(self) -> None:
        self._controller.stop()
        self._car.stop()
        self._cancel_plug_sun()
        while self._unsubs:
            try:
                self._unsubs.pop()()
            except Exception:  # noqa: BLE001 - an already fired timer may refuse to cancel
                _LOGGER.debug("EV unsubscribe failed", exc_info=True)
        self._repo.save()
        await self._repo.async_flush()
        _LOGGER.info("%s module stopped", self.name)

    # --- entities ------------------------------------------------------------------------------
    def platforms(self) -> set[Platform]:
        return {Platform.SELECT, Platform.NUMBER, Platform.SWITCH, Platform.DATETIME,
                Platform.SENSOR, Platform.BUTTON}

    def entities(self, platform: Platform) -> list[Entity]:
        e, d, r = self._context.entry_id, self._device, self._registry
        if platform is Platform.SELECT:
            return [ChargeModeSelect(e, d, r)]
        if platform is Platform.NUMBER:
            lo, hi, _ = self._reader.limit_range()
            return [TargetSocNumber(e, d, r), MinSocNumber(e, d, r), MaxAmpsNumber(e, d, r, lo, hi),
                    GridTargetSocNumber(e, d, r), ChangeIntervalNumber(e, d, r),
                    ScheduleTargetSocNumber(e, d, r)]
        if platform is Platform.SWITCH:
            return [EvDryRunSwitch(e, d, r), TripModeSwitch(e, d, r), GridChargeTonightSwitch(e, d, r)]
        if platform is Platform.DATETIME:
            return [TripDepartureDateTime(e, d, r), ScheduleReadyAtDateTime(e, d, r)]
        if platform is Platform.SENSOR:
            return list(self._sensors.values())
        if platform is Platform.BUTTON:
            return [CarRefreshButton(e, d, self._async_refresh_pressed)]
        return []
