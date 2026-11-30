"""Owns the PV / house rolling means and the house daily energy meter (replaces the YAML statistics sensors)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from ...shared.contracts.ev_demand import EvDemand
from ...shared.models.rolling_mean import TimeWeightedMean
from ...shared.services.clock import Clock
from ..domain.learning.house_energy_meter import HouseEnergyMeter
from ..domain.learning.night_load_learner import NightLoadLearner
from ..domain.models.signal_means import SignalMeans
from ..domain.solar_tuning import SolarTuning
from ..services.solar_state_reader import SolarStateReader
from .scheduler import Scheduler, Unsub


class SignalController:
    """Owns the PV / house rolling means and the house daily energy meter.

    Samples on every state change of the Cerbo PV / consumption entities plus every 30 s:
    - PV 15-min and 60-min means of the Cerbo PV power;
    - house-without-EV = consumption - EvDemand.power_w (only when ``included_in_house_load``),
      floored at 0 (YAML ``house_power_without_ev``) and its 60-min mean;
    - the house daily energy meter integrates the full consumption; calibration subtracts the
      EV's daily energy (``house_energy_for_calibration``, X5);
    - the overnight house load (NightLoadLearner): at the first sample after sunrise the measured
      night is passed to ``on_night_learned(kw)``.
    Pure: scheduling goes through the injected Scheduler.
    """

    SAMPLE_INTERVAL = timedelta(seconds=30)

    def __init__(self, clock: Clock, reader: SolarStateReader,
                 demand_fn: Callable[[datetime], EvDemand], tuning: SolarTuning,
                 on_night_learned: Callable[[float], None] | None = None) -> None:
        self._clock = clock
        self._night = NightLoadLearner(tuning)
        self._on_night_learned = on_night_learned
        self._reader = reader
        self._demand_fn = demand_fn
        self._pv15 = TimeWeightedMean(timedelta(minutes=15))
        self._pv60 = TimeWeightedMean(timedelta(minutes=60))
        self._house60 = TimeWeightedMean(timedelta(minutes=60))
        self._meter = HouseEnergyMeter(tuning.house_meter_max_gap)
        self._house_now: float | None = None
        self._unsubs: list[Unsub] = []

    @property
    def meter(self) -> HouseEnergyMeter:
        return self._meter

    def restore_meter(self, raw: dict[str, Any]) -> None:
        self._meter.restore(raw)

    def start(self, scheduler: Scheduler) -> None:
        self.stop()
        self._unsubs.append(scheduler.track_states(
            [*self._reader.pv_entity_ids(), *self._reader.consumption_entity_ids()], self.sample))
        self._unsubs.append(scheduler.every(self.SAMPLE_INTERVAL, lambda _now: self.sample()))
        self.sample()

    def stop(self) -> None:
        while self._unsubs:
            self._unsubs.pop()()

    def sample(self, now: datetime | None = None) -> None:
        now = now or self._clock.now()
        pv = self._reader.pv_power_w()
        if pv is not None:
            self._pv15.add(now, pv)
            self._pv60.add(now, pv)
        consumption = self._reader.consumption_w()
        if consumption is None:
            self._house_now = None
            self._learn_night(now)
            return
        demand = self._demand_fn(now)
        ev_w = demand.power_w if demand.included_in_house_load else 0.0
        self._house_now = max(consumption - ev_w, 0.0)
        self._house60.add(now, self._house_now)
        self._meter.add(now, consumption)
        self._learn_night(now)

    def _learn_night(self, now: datetime) -> None:
        night = not self._reader.sun_window(now).contains(now)
        kw = self._night.add(now, self._house_now, night)
        if kw is not None and self._on_night_learned is not None:
            self._on_night_learned(kw)

    @property
    def night_learner(self) -> NightLoadLearner:
        return self._night

    def means(self, now: datetime | None = None) -> SignalMeans:
        now = now or self._clock.now()
        return SignalMeans(
            pv_mean15_w=self._pv15.mean(now),
            pv_mean60_w=self._pv60.mean(now),
            house_no_ev_w=self._house_now,
            house_no_ev_mean60_w=self._house60.mean(now),
        )

    def house_energy_for_calibration(self, now: datetime, demand: EvDemand) -> float:
        """Today's house energy without the EV, kWh; 0 when the day was not fully covered (skipped)."""
        today = self._meter.today_kwh(now)
        if not self._meter.complete or self._meter.day != now.date():
            return 0.0
        ev = demand.energy_today_kwh if demand.included_in_house_load else 0.0
        return max(today - ev, 0.0)
