"""Car side: real SoC readings, SoC estimate, usage tracking and the cloud refresh triggers."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

from ..domain.learning.usage_tracker import UsageTracker
from ..domain.models.charge_mode import ChargeMode
from ..domain.models.ev_snapshot import EvSnapshot
from ..domain.planning.soc_estimator import SocEstimator
from ..domain.tuning import DEFAULT_TUNING, EvTuning
from ..services.car_service import CarService
from ..services.ev_memory_repository import EvMemoryRepository
from .scheduler import Scheduler, Unsub

_LOGGER = logging.getLogger(__name__)


class CarController:
    """Car side: real SoC readings, SoC estimate, usage tracking and cloud refresh (spec 2.2).

    - ``sync(snap)`` (every tick): a new real reading (> 0 %, newer than the stored one) updates
      the usage of today (drops 0 < d < 40 %), the last real SoC and the energy reference.
    - ``soc_estimate()``: last real SoC + kWh since it / (capacity / 100), max 100.
    - Refresh (``button.press``, at most every 15 min): on every charger status change and
      10 min after the car arrived home (if still home); skipped when the car reports plugged in
      or the mode is Off.
    - 23:55: usage rollover (history of 14 days, today's use back to 0).
    """

    def __init__(self, repo: EvMemoryRepository, car: CarService, capacity_kwh: float,
                 mode_fn: Callable[[], ChargeMode], tuning: EvTuning = DEFAULT_TUNING,
                 dry_run_fn: Callable[[], bool] = lambda: False) -> None:
        self._dry_run_fn = dry_run_fn  # automatic refresh presses are skipped in dry run (YAML presses meanwhile)
        self._repo = repo
        self._car = car
        self._capacity = capacity_kwh
        self._mode_fn = mode_fn
        self._t = tuning
        self._usage = UsageTracker(tuning)
        self._estimator = SocEstimator()
        self._home_timer: Unsub | None = None
        self._last_snap: EvSnapshot | None = None

    @property
    def usage(self) -> UsageTracker:
        return self._usage

    # --- SoC -----------------------------------------------------------------------------------
    def sync(self, snap: EvSnapshot) -> bool:
        """Take a new real SoC reading from the snapshot; True if one was taken."""
        self._last_snap = snap
        raw, at = snap.car_soc_raw, snap.car_soc_at or snap.now
        m = self._repo.memory
        if not self._estimator.is_real_reading(raw):
            return False
        if m.last_real_soc_at is not None and at <= m.last_real_soc_at:
            return False
        assert raw is not None
        m.used_today_pct = self._usage.on_soc(m.used_today_pct, m.last_real_soc, raw)
        m.last_real_soc = raw
        m.last_real_soc_at = at
        m.kwh_at_last_soc = m.energy_total_kwh
        self._repo.save()
        return True

    def soc_estimate(self) -> float | None:
        m = self._repo.memory
        return self._estimator.estimate(m.last_real_soc, m.kwh_since_soc, self._capacity)

    def daily_use(self) -> float:
        return self._usage.daily_use(self._repo.memory.usage_history)

    def days_left(self, min_soc: float) -> float:
        return self._usage.days_left(self.soc_estimate(), min_soc, self._repo.memory.usage_history)

    def rollover(self, _now: datetime | None = None) -> None:
        m = self._repo.memory
        m.usage_history = self._usage.rollover(m.usage_history, m.used_today_pct)
        m.used_today_pct = 0.0
        self._repo.save()

    # --- refresh -------------------------------------------------------------------------------
    def should_refresh(self, snap: EvSnapshot | None) -> bool:
        if self._mode_fn() is ChargeMode.OFF or snap is None or self._dry_run_fn():
            return False
        return snap.home is not False and snap.plugged_in is not True

    async def async_maybe_refresh(self, now: datetime, snap: EvSnapshot | None = None) -> bool:
        snap = snap or self._last_snap
        if not self.should_refresh(snap):
            return False
        pressed = await self._car.async_refresh(now)
        if pressed:
            self._repo.memory.last_refresh_at = now
            self._repo.save()
        return pressed

    async def async_force_refresh(self, now: datetime) -> bool:
        """User button: press now (no rate limit, also in dry run) and remember it across restarts."""
        pressed = await self._car.async_refresh(now, force=True)
        if pressed:
            self._repo.memory.last_refresh_at = now
            self._repo.save()
        return pressed

    def on_arrived_home(self, scheduler: Scheduler, now: datetime, still_home: Callable[[], bool]) -> None:
        """Schedule the refresh 10 min after arriving home (``still_home()`` re-checked then)."""
        if self._home_timer is not None:
            self._home_timer()

        def _fire(at: datetime) -> None:
            self._home_timer = None
            if still_home():
                scheduler.spawn(self.async_maybe_refresh(at))

        self._home_timer = scheduler.later(self._t.refresh_after_home, _fire)

    def stop(self) -> None:
        if self._home_timer is not None:
            self._home_timer()
            self._home_timer = None
