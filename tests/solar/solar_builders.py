"""Builders and fakes for the Solar tests (snapshot, forecast, plan context, scheduler)."""

from __future__ import annotations

from collections.abc import Callable, Coroutine, Iterable
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any

from custom_components.victron_solar_optimizer.shared.contracts.ev_demand import EvDemand
from custom_components.victron_solar_optimizer.shared.models.power_flow import PowerFlow
from custom_components.victron_solar_optimizer.shared.models.tariff import Tariff
from custom_components.victron_solar_optimizer.shared.models.time_window import TimeWindow
from custom_components.victron_solar_optimizer.solar.controllers.scheduler import Scheduler, TimeCallback, Unsub
from custom_components.victron_solar_optimizer.solar.domain.models.solar_controls import SolarControls
from custom_components.victron_solar_optimizer.solar.domain.models.solar_forecast import SolarForecast
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.models.solar_snapshot import SolarSnapshot
from custom_components.victron_solar_optimizer.solar.domain.models.system_limits import SystemLimits
from custom_components.victron_solar_optimizer.solar.domain.planning.plan_engine import PlanEngine, PlanResult
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING, SolarTuning
from tests.fakes.builders import TZ, ev_demand

DAY = datetime(2026, 11, 29, 0, 0, tzinfo=TZ)
SUN = TimeWindow(DAY.replace(hour=8), DAY.replace(hour=16))        # 8 h day, noon = 12:00
NOON = DAY.replace(hour=12)
LIMITS = SystemLimits(16.0, 4000.0)
TARIFF = Tariff(1.4, 0.3, "RON")


def at(hour: int, minute: int = 0, day_offset: int = 0) -> datetime:
    return DAY.replace(hour=hour, minute=minute) + timedelta(days=day_offset)


def snapshot(now: datetime = NOON, soc: float = 60.0, pv15: float | None = 3000.0,
             pv60: float | None = 3000.0, house: float | None = 500.0, house60: float | None = 500.0,
             sun: TimeWindow = SUN, mppt_today: float | None = 0.0) -> SolarSnapshot:
    return SolarSnapshot(
        now=now,
        flow=PowerFlow(at=now, pv_w=pv15, grid_w=0.0, battery_w=0.0, battery_soc_pct=soc,
                       consumption_w=house),
        pv_mean15_w=pv15, pv_mean60_w=pv60, house_no_ev_w=house, house_no_ev_mean60_w=house60,
        sun=sun, mppt_yield_today_kwh=mppt_today)


def forecast(today: float = 12.0, remaining: float = 8.0, next_hour: float = 2.0,
             tomorrow: float | None = 15.0, cons_today: float = 10.0,
             cons_tomorrow: float | None = 10.0) -> SolarForecast:
    return SolarForecast(today, remaining, next_hour, tomorrow, cons_today, cons_tomorrow)


def no_car(now: datetime = NOON) -> EvDemand:
    return EvDemand.absent(now)


def car(**overrides: Any) -> EvDemand:
    overrides.setdefault("published_at", NOON)
    overrides.setdefault("wants_solar", False)
    return ev_demand(**overrides)


def evaluate(snap: SolarSnapshot | None = None, fc: SolarForecast | None = None,
             ev: EvDemand | None = None, controls: SolarControls | None = None,
             memory: SolarMemory | None = None, limits: SystemLimits = LIMITS,
             tariff: Tariff = TARIFF, tuning: SolarTuning = DEFAULT_TUNING) -> PlanResult:
    snap = snap or snapshot()
    return PlanEngine(tuning).evaluate(
        snap, fc or forecast(), ev or no_car(snap.now), controls or SolarControls(dry_run=True),
        memory or SolarMemory(pv_scale=1.0, last_full_charge=snap.now - timedelta(days=1)),
        limits, tariff)


@dataclass
class _Job:
    kind: str
    cb: Any
    arg: Any = None
    active: bool = True


@dataclass
class FakeScheduler(Scheduler):
    """Records registrations; tests fire them by hand. ``spawned`` collects coroutines."""

    jobs: list[_Job] = field(default_factory=list)
    spawned: list[Coroutine[Any, Any, Any]] = field(default_factory=list)

    def _add(self, kind: str, cb: Any, arg: Any = None) -> Unsub:
        job = _Job(kind, cb, arg)
        self.jobs.append(job)

        def unsub() -> None:
            job.active = False

        return unsub

    def every(self, interval: timedelta, cb: TimeCallback) -> Unsub:
        return self._add("every", cb, interval)

    def at_minutes(self, minutes: Iterable[int], cb: TimeCallback) -> Unsub:
        return self._add("at_minutes", cb, tuple(minutes))

    def daily(self, at_time: time, cb: TimeCallback) -> Unsub:
        return self._add("daily", cb, at_time)

    def sunrise(self, cb: TimeCallback, offset: timedelta = timedelta(0)) -> Unsub:
        return self._add("sunrise", cb, offset)

    def sunset(self, cb: TimeCallback, offset: timedelta = timedelta(0)) -> Unsub:
        return self._add("sunset", cb, offset)

    def later(self, delay_s: float, cb: Callable[[], None]) -> Unsub:
        return self._add("later", cb, delay_s)

    def track_states(self, entity_ids: Iterable[str], cb: Callable[[], None]) -> Unsub:
        return self._add("track", cb, tuple(entity_ids))

    def spawn(self, coro: Coroutine[Any, Any, Any], name: str) -> None:
        self.spawned.append(coro)

    def active(self, kind: str) -> list[_Job]:
        return [j for j in self.jobs if j.active and j.kind == kind]

    def fire_later(self) -> int:
        """Fire every pending ``later`` job; returns how many fired."""
        pending = self.active("later")
        for job in pending:
            job.active = False
            job.cb()
        return len(pending)

    async def run_spawned(self) -> list[Any]:
        results = []
        while self.spawned:
            results.append(await self.spawned.pop(0))
        return results

    def close_spawned(self) -> None:
        while self.spawned:
            self.spawned.pop().close()
