"""House battery and export optimisation module (replaces the YAML Victron optimizer)."""

from __future__ import annotations

import logging
from collections.abc import Callable

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from ..shared.migration.legacy_helper_importer import LegacyHelperImporter
from ..shared.migration.legacy_mirror import LegacyMirror
from ..shared.module import OptimizerModule
from ..shared.module_context import ModuleContext
from ..shared.services.control_registry import ControlRegistry
from .controllers.automation_controller import SolarAutomationController
from .controllers.battery_controller import BatteryController
from .controllers.budget_publisher import BudgetPublisher
from .controllers.ha_scheduler import HaScheduler
from .controllers.plan_presenter import PlanPresenter
from .controllers.signal_controller import SignalController
from .domain.learning.balancing_policy import BalancingPolicy
from .domain.learning.full_charge_detector import FullChargeDetector
from .domain.learning.pv_calibration import PvCalibration
from .domain.models.system_limits import SystemLimits
from .domain.planning.plan_engine import PlanEngine
from .entities.budget_sensor import EnergyBudgetSensor
from .entities.ev_battery_policy_select import EvBatteryPolicySelect
from .entities.ev_day_reserve_number import EvDayReserveNumber
from .entities.forecast_calibration_sensor import ForecastCalibrationSensor
from .entities.last_full_charge_sensor import LastFullChargeSensor
from .entities.plan_sensor import BatteryPlanSensor
from .entities.replan_button import SolarReplanButton
from .entities.solar_dry_run_switch import SolarDryRunSwitch
from .migration.solar_legacy_import import SolarLegacyImport
from .services.forecast_service import ForecastService
from .services.solar_memory_repository import SolarMemoryRepository
from .services.solar_state_reader import SolarStateReader
from .services.victron_service import VictronService
from .solar_tuning import DEFAULT_TUNING

_LOGGER = logging.getLogger(__name__)


class SolarModule(OptimizerModule):
    """House battery and export optimisation module (replaces the YAML Victron optimizer).

    Sub-composition root: builds the registry, repository, services, controllers and entities.
    Lifecycle: ``async_start`` loads memory, runs the one-time legacy import, restores the house
    energy meter; the controllers start only after HA has started AND every control is restored
    (dry run is ON until then, the registry default), then the first plan runs.
    """

    name = "solar"

    MEMORY_SECTION = "solar_memory"
    DEVICE_NAME = "Solar optimizer"
    DRY_RUN = SolarDryRunSwitch.SPEC

    def __init__(self, context: ModuleContext) -> None:
        super().__init__(context)
        ctx = context
        self._tuning = DEFAULT_TUNING.with_settings(ctx.settings)
        caps = ctx.capabilities
        self._limits = SystemLimits.from_values(caps.battery_kwh, caps.inverter_max_w,
                                                self._tuning.fallback_battery_kwh,
                                                self._tuning.fallback_inverter_max_w)
        self._registry = ControlRegistry()
        self._repo = SolarMemoryRepository(ctx.storage.section(self.MEMORY_SECTION))
        self._scheduler = HaScheduler(ctx.hass)
        self._publisher = BudgetPublisher(ctx.bus, self._tuning)
        self._reader = SolarStateReader(ctx.hass, ctx.power_flow, ctx.clock)
        self._forecast = ForecastService(ctx.hass, ctx.reader, ctx.settings)
        self._victron = VictronService(ctx.hass, ctx.cerbo, ctx.reader)
        self._signals = SignalController(ctx.clock, self._reader, self._publisher.measured_demand,
                                         self._tuning, on_night_learned=self._on_night_learned)
        self._battery = BatteryController(
            engine=PlanEngine(self._tuning), reader=self._reader, signals=self._signals,
            forecast=self._forecast, victron=self._victron, publisher=self._publisher,
            registry=self._registry, repo=self._repo, limits_fn=lambda: self._limits,
            tariff_fn=ctx.tariff.current, clock=ctx.clock, scheduler=self._scheduler,
            tuning=self._tuning)
        self._automation = SolarAutomationController(
            clock=ctx.clock, reader=self._reader, detector=FullChargeDetector(self._tuning),
            balancing=BalancingPolicy(self._tuning), calibration=PvCalibration(self._tuning),
            repo=self._repo, battery=self._battery, signals=self._signals,
            forecast=self._forecast, publisher=self._publisher, scheduler=self._scheduler,
            tuning=self._tuning)
        # entities (constructors register their control keys with the defaults)
        e, r = ctx.entry_id, self._registry
        d = ctx.module_device_info(self.name, self.DEVICE_NAME, "House battery and export planner")
        self._dry_run = SolarDryRunSwitch(e, d, r)
        self._reserve = EvDayReserveNumber(e, d, r)
        self._policy = EvBatteryPolicySelect(e, d, r)
        self._plan_sensor = BatteryPlanSensor(e, d, BatteryPlanSensor.KEY)
        self._budget_sensor = EnergyBudgetSensor(e, d, EnergyBudgetSensor.KEY)
        self._calibration_sensor = ForecastCalibrationSensor(e, d, ForecastCalibrationSensor.KEY)
        self._full_sensor = LastFullChargeSensor(e, d, LastFullChargeSensor.KEY)
        self._button = SolarReplanButton(e, d, self._async_manual_replan)
        self._reserve_seed: float | None = None
        self._unsubs: list[Callable[[], None]] = []
        self._mirror = LegacyMirror(
            LegacyHelperImporter(ctx.reader, dt_util.get_default_time_zone()),
            SolarLegacyImport.MIRROR_HELPERS,
            lambda values: SolarLegacyImport.mirror_values(values, EvDayReserveNumber.SPEC),
            self._registry, lambda: bool(self._registry.get(self.DRY_RUN.key)), self.name)

    # --- lifecycle -----------------------------------------------------------------------------
    async def async_start(self) -> None:
        memory = await self._repo.async_load()
        if not memory.migrated:
            values = LegacyHelperImporter(self._context.reader, dt_util.get_default_time_zone()) \
                .read(SolarLegacyImport.HELPERS)
            result = SolarLegacyImport().apply(memory, values, self._context.clock.today())
            self._repo.update(result.memory)
            self._reserve_seed = result.ev_day_reserve_seed
        self._signals.restore_meter(dict(self._repo.memory.house_meter))
        self._unsubs.append(self._battery.add_listener(self._refresh_entities))
        self._refresh_entities()
        self._unsubs.append(async_at_started(self._context.hass, self._async_on_started))
        _LOGGER.info("%s module started (battery %.1f kWh, inverter %.0f W; dry run until restored)",
                     self.name, self._limits.battery_kwh, self._limits.inverter_max_w)

    async def _async_on_started(self, _hass: HomeAssistant) -> None:
        await self._registry.async_wait_restored()
        if self._reserve_seed is not None:
            if self._registry.seed_if_unrestored(EvDayReserveNumber.SPEC.key,
                                                 EvDayReserveNumber.SPEC.clamp(self._reserve_seed)):
                _LOGGER.info("Seeded ev_day_battery_reserve = %s from the YAML helper",
                             self._reserve_seed)
            self._reserve_seed = None
        self._mirror.sync()
        self._unsubs.append(self._scheduler.track_states(self._mirror.entity_ids,
                                                         lambda: self._mirror.sync()))
        self._signals.start(self._scheduler)
        self._battery.start()
        self._automation.start()
        self._unsubs.append(self._registry.listen(self._on_control_changed))
        await self._battery.async_plan("start")

    async def async_stop(self) -> None:
        self._automation.stop()
        self._battery.stop()
        self._signals.stop()
        while self._unsubs:
            self._unsubs.pop()()
        self._automation.persist_meter()
        await self._repo.async_flush()
        _LOGGER.info("%s module stopped", self.name)

    # --- platforms ---------------------------------------------------------------------------
    def platforms(self) -> set[Platform]:
        return {Platform.SWITCH, Platform.NUMBER, Platform.SELECT, Platform.SENSOR, Platform.BUTTON}

    def entities(self, platform: Platform) -> list[Entity]:
        match platform:
            case Platform.SWITCH:
                return [self._dry_run]
            case Platform.NUMBER:
                return [self._reserve]
            case Platform.SELECT:
                return [self._policy]
            case Platform.SENSOR:
                return [self._plan_sensor, self._budget_sensor, self._calibration_sensor,
                        self._full_sensor]
            case Platform.BUTTON:
                return [self._button]
        return []

    # --- internals -----------------------------------------------------------------------------
    def _on_control_changed(self, key: str, value: object) -> None:
        if key == self.DRY_RUN.key and value is True:
            self._mirror.sync()  # back to shadow mode: follow the YAML helpers again
        self._battery.request_replan(f"control {key} = {value}")

    def _on_night_learned(self, kw: float) -> None:
        memory = self._repo.memory
        value = self._signals.night_learner.blend(memory.night_house_kw, kw)
        self._repo.update(memory.with_changes(night_house_kw=value))
        _LOGGER.info("Overnight house load measured %.2f kW -> learned %.2f kW", kw, value)

    async def _async_manual_replan(self) -> None:
        await self._battery.async_plan("manual re-plan")

    def _refresh_entities(self) -> None:
        b = self._battery
        now = self._context.clock.now()
        state, attrs = PlanPresenter.plan(b.last_result, b.last_apply, b.last_write,
                                          b.last_permission, b.replan_log, b.next_plan(now))
        self._plan_sensor.update_status(state, attrs)
        budget_state, budget_attrs = PlanPresenter.budget(b.last_budget)
        self._budget_sensor.update_status(budget_state, budget_attrs)
        memory = self._repo.memory
        cal_state, cal_attrs = PlanPresenter.calibration(memory)
        self._calibration_sensor.update_status(cal_state, cal_attrs)
        self._full_sensor.update_status(memory.last_full_charge, {
            "days_since_full": BalancingPolicy.days_since_full(now, memory.last_full_charge),
            "balancing_active": memory.balancing_active,
        })

