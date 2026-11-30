"""Full-charge detection, sunset balancing decision, predawn, nightly calibration."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from ...shared.services.clock import Clock
from ..domain.learning.balancing_policy import BalancingPolicy
from ..domain.learning.full_charge_detector import FullChargeDetector
from ..domain.learning.pv_calibration import PvCalibration
from ..domain.models.day_record import DayRecord
from ..domain.solar_tuning import SolarTuning
from ..services.solar_memory_repository import SolarMemoryRepository
from ..services.solar_state_reader import SolarStateReader
from .battery_controller import BatteryController, ForecastSource
from .budget_publisher import BudgetPublisher
from .scheduler import Scheduler, Unsub
from .signal_controller import SignalController

_LOGGER = logging.getLogger(__name__)


class SolarAutomationController:
    """Full-charge detection, sunset balancing decision, predawn, nightly calibration (spec 1.1/1.4).

    - every minute: FullChargeDetector; a full charge records ``last_full_charge``, ends balancing
      and requests a re-plan. It never writes the Victron directly (bug B6: the EV hold stays).
    - sunset: BalancingPolicy may start the balancing grid charge; then a plan (night / ev_grid
      with the 95 % cap, bug B7).
    - predawn (sunrise - 2 h): ends balancing, plans.
    - 23:55: calibration (MPPT reset fallback, EV energy excluded) and a heartbeat publish with
      the new scales (fresh tomorrow forecasts for EV).
    - every 10 min: persists the house energy meter.
    Pure: scheduling through the injected Scheduler.
    """

    METER_PERSIST = timedelta(minutes=10)

    def __init__(self, *, clock: Clock, reader: SolarStateReader, detector: FullChargeDetector,
                 balancing: BalancingPolicy, calibration: PvCalibration, repo: SolarMemoryRepository,
                 battery: BatteryController, signals: SignalController, forecast: ForecastSource,
                 publisher: BudgetPublisher, scheduler: Scheduler, tuning: SolarTuning) -> None:
        self._clock = clock
        self._reader = reader
        self._detector = detector
        self._balancing = balancing
        self._calibration = calibration
        self._repo = repo
        self._battery = battery
        self._signals = signals
        self._forecast = forecast
        self._publisher = publisher
        self._scheduler = scheduler
        self._t = tuning
        self._unsubs: list[Unsub] = []
        self._last_calibration: DayRecord | None = None

    @property
    def last_calibration(self) -> DayRecord | None:
        return self._last_calibration

    def start(self) -> None:
        self.stop()
        s = self._scheduler
        self._unsubs.append(s.every(self._t.full_check_interval, self._on_minute))
        self._unsubs.append(s.every(self.METER_PERSIST, lambda _now: self.persist_meter()))
        self._unsubs.append(s.sunset(self._on_sunset))
        self._unsubs.append(s.sunrise(self._on_predawn, self._t.predawn_offset))
        self._unsubs.append(s.daily(self._t.calibration_time, self._on_calibrate))

    def stop(self) -> None:
        while self._unsubs:
            self._unsubs.pop()()

    # --- full charge -------------------------------------------------------------------------
    def _on_minute(self, now: datetime) -> None:
        self.check_full(now)

    def check_full(self, now: datetime) -> bool:
        memory = self._repo.memory
        fired = self._detector.observe(now, self._reader.soc(), self._reader.soc_last_changed(),
                                       memory.last_full_charge)
        if fired is None:
            return False
        was_balancing = memory.balancing_active
        self._repo.update(memory.with_changes(last_full_charge=fired, balancing_active=False))
        _LOGGER.info("Battery full: full charge recorded, balancing counter reset%s",
                     " (balancing grid charge done)" if was_balancing else "")
        self._battery.request_replan(
            "full charge recorded" + (", balancing grid charge done" if was_balancing else ""))
        return True

    # --- sun events ----------------------------------------------------------------------------
    def _on_sunset(self, now: datetime) -> None:
        self._scheduler.spawn(self.async_sunset(now), "solar sunset")

    def _on_predawn(self, now: datetime) -> None:
        self._scheduler.spawn(self.async_predawn(now), "solar predawn")

    async def async_sunset(self, now: datetime | None = None) -> None:
        now = now or self._clock.now()
        memory = self._repo.memory
        action = self._balancing.at_sunset(now, self._reader.soc(), memory.last_full_charge)
        if action.start_balancing:
            self._repo.update(memory.with_changes(balancing_active=True))
            _LOGGER.info("%s", action.reason)
        await self._battery.async_plan(f"sunset: {action.reason}")

    async def async_predawn(self, now: datetime | None = None) -> None:
        memory = self._repo.memory
        reason = "predawn"
        if memory.balancing_active:
            self._repo.update(memory.with_changes(balancing_active=False))
            reason = "predawn: balancing ended"
        await self._battery.async_plan(reason)

    # --- calibration ---------------------------------------------------------------------------
    def _on_calibrate(self, now: datetime) -> None:
        self._scheduler.spawn(self.async_calibrate(now), "solar calibration")

    async def async_calibrate(self, now: datetime | None = None) -> DayRecord:
        now = now or self._clock.now()
        raw = self._forecast.read()
        pv_act = self._calibration.pv_actual(self._reader.mppt_yields(), now)
        demand = self._publisher.measured_demand(now)
        cons_act = self._signals.house_energy_for_calibration(now, demand)
        record = DayRecord.rounded(now.date(), pv_act, raw.pv_today_kwh or 0.0, cons_act,
                                   raw.consumption_today_kwh or 0.0)
        memory = self._calibration.record(self._repo.memory, record)
        self._repo.update(memory.with_changes(house_meter=self._signals.meter.to_dict()))
        self._last_calibration = record
        _LOGGER.info(
            "Forecast calibration: today PV %.1f kWh vs VRM %.1f, house %.1f kWh vs VRM %.1f -> "
            "7-day scales PV x%s, consumption x%s", record.pv_actual, record.pv_forecast,
            record.cons_actual, record.cons_forecast, memory.pv_scale, memory.consumption_scale)
        await self._battery.async_plan("calibration", heartbeat=True)
        return record

    def persist_meter(self) -> None:
        self._repo.update(self._repo.memory.with_changes(house_meter=self._signals.meter.to_dict()))
