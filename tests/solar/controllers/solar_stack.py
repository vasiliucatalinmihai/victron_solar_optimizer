"""A Solar controller stack on fakes: FakeHass + FakeClock + FakeScheduler + real bus and services."""

from __future__ import annotations

from datetime import datetime, time
from typing import Any

from custom_components.victron_solar_optimizer.shared.bus.message_bus import MessageBus
from custom_components.victron_solar_optimizer.shared.models.tariff import Tariff
from custom_components.victron_solar_optimizer.shared.services.control_registry import ControlRegistry
from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from custom_components.victron_solar_optimizer.shared.services.storage_section import StorageSection
from custom_components.victron_solar_optimizer.shared.victron.power_flow_reader import PowerFlowReader
from custom_components.victron_solar_optimizer.solar.controllers.automation_controller import SolarAutomationController
from custom_components.victron_solar_optimizer.solar.controllers.battery_controller import (
    BatteryController,
    SolarControlKeys,
)
from custom_components.victron_solar_optimizer.solar.controllers.budget_publisher import BudgetPublisher
from custom_components.victron_solar_optimizer.solar.controllers.signal_controller import SignalController
from custom_components.victron_solar_optimizer.solar.domain.learning.balancing_policy import BalancingPolicy
from custom_components.victron_solar_optimizer.solar.domain.learning.full_charge_detector import FullChargeDetector
from custom_components.victron_solar_optimizer.solar.domain.learning.pv_calibration import PvCalibration
from custom_components.victron_solar_optimizer.solar.domain.models.solar_forecast import SolarForecast
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.models.system_limits import SystemLimits
from custom_components.victron_solar_optimizer.solar.domain.planning.plan_engine import PlanEngine
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING
from custom_components.victron_solar_optimizer.solar.services.solar_memory_repository import SolarMemoryRepository
from custom_components.victron_solar_optimizer.solar.services.solar_state_reader import SolarStateReader
from custom_components.victron_solar_optimizer.solar.services.victron_service import VictronService
from tests.fakes.fake_clock import FakeClock
from tests.fakes.fake_hass import FakeHass
from tests.fakes.fake_store import FakeStore
from tests.solar.replay.solar_replay_harness import CERBO, MPPT
from tests.solar.solar_builders import FakeScheduler, at

SOC = "sensor.gx_device_dc_battery_charge_2"
PV = "sensor.gx_device_pv_power_2"
CONS = "sensor.gx_device_consumption_power_l1_2"
SETPOINT = "number.gx_device_ac_power_setpoint_2"
MIN_SOC = "number.gx_device_ess_min_soc_limit_2"


class FakeForecast:
    def __init__(self, fc: SolarForecast) -> None:
        self.fc = fc

    def read(self) -> SolarForecast:
        return self.fc


class SolarStack:
    """Everything SolarModule wires, minus Home Assistant."""

    def __init__(self, now: datetime | None = None, soc: float = 60, pv_w: float = 3000,
                 house_w: float = 500, memory: SolarMemory | None = None,
                 forecast: SolarForecast | None = None) -> None:
        self.hass = FakeHass()
        self.clock = FakeClock(now or at(12), sunrise=time(8), sunset=time(16))
        self.set_states(soc=soc, pv_w=pv_w, house_w=house_w)
        self.hass.states.set(SETPOINT, "30")
        self.hass.states.set(MIN_SOC, "20")
        self.bus = MessageBus()
        self.registry = ControlRegistry()
        self.registry.register(SolarControlKeys.DRY_RUN, True)
        self.registry.register(SolarControlKeys.EV_DAY_RESERVE, 60.0)
        self.registry.register(SolarControlKeys.EV_BATTERY_POLICY, "hold")
        self.store = FakeStore()
        self.repo = SolarMemoryRepository(StorageSection(self.store, "solar_memory"))
        self.repo.update(memory or SolarMemory(last_full_charge=at(12, day_offset=-1), migrated=True))
        self.scheduler = FakeScheduler()
        t = DEFAULT_TUNING
        sreader = StateReader(self.hass)  # type: ignore[arg-type]
        self.reader = SolarStateReader(self.hass, PowerFlowReader(sreader, CERBO), self.clock)  # type: ignore[arg-type]
        self.publisher = BudgetPublisher(self.bus, t)
        self.forecast = FakeForecast(forecast or SolarForecast(12.0, 8.0, 2.0, 15.0, 10.0, 11.0))
        self.victron = VictronService(self.hass, CERBO, sreader)  # type: ignore[arg-type]
        self.signals = SignalController(self.clock, self.reader, self.publisher.measured_demand, t)
        self.battery = BatteryController(
            engine=PlanEngine(t), reader=self.reader, signals=self.signals, forecast=self.forecast,
            victron=self.victron, publisher=self.publisher, registry=self.registry, repo=self.repo,
            limits_fn=lambda: SystemLimits(16.0, 4000.0), tariff_fn=lambda: Tariff(1.4, 0.3, "RON"),
            clock=self.clock, scheduler=self.scheduler, tuning=t)
        self.automation = SolarAutomationController(
            clock=self.clock, reader=self.reader, detector=FullChargeDetector(t),
            balancing=BalancingPolicy(t), calibration=PvCalibration(t), repo=self.repo,
            battery=self.battery, signals=self.signals, forecast=self.forecast,
            publisher=self.publisher, scheduler=self.scheduler, tuning=t)

    def set_states(self, soc: float | None = None, pv_w: float | None = None,
                   house_w: float | None = None, soc_changed: datetime | None = None) -> None:
        s = self.hass.states
        if soc is not None:
            s.set(SOC, str(soc), at=soc_changed or self.clock.now())
        if pv_w is not None:
            s.set(PV, str(pv_w), {"unit_of_measurement": "W"})
        if house_w is not None:
            s.set(CONS, str(house_w), {"unit_of_measurement": "W"})
        s.set(f"{MPPT[0]}_yield_today_2", "3.0", {"unit_of_measurement": "kWh"})
        s.set(f"{MPPT[1]}_yield_today_2", "2.0", {"unit_of_measurement": "kWh"})

    def live(self) -> None:
        self.registry.set(SolarControlKeys.DRY_RUN, False)

    def writes(self) -> list[tuple[str, Any]]:
        return [(d["entity_id"], d["value"]) for dom, svc, d in self.hass.services.calls
                if (dom, svc) == ("number", "set_value")]
