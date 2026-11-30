"""Plans the battery (every 15 min while the sun is up, on events and re-plans) and applies the plan."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol

from ...shared.contracts.battery_permission import BatteryPermission
from ...shared.contracts.energy_budget import EnergyBudget
from ...shared.contracts.ev_demand import EvDemand
from ...shared.models.tariff import Tariff
from ...shared.services.clock import Clock
from ...shared.services.control_registry import ControlRegistry
from ..domain.models.battery_plan import BatteryPlan
from ..domain.models.ev_battery_policy import EvBatteryPolicy
from ..domain.models.solar_controls import SolarControls
from ..domain.models.solar_forecast import SolarForecast
from ..domain.models.system_limits import SystemLimits
from ..domain.planning.plan_engine import PlanEngine, PlanResult
from ..domain.solar_tuning import SolarTuning
from ..services.solar_memory_repository import SolarMemoryRepository
from ..services.solar_state_reader import SolarStateReader
from ..services.victron_service import VictronService, WriteResult
from .budget_publisher import BudgetPublisher
from .scheduler import Scheduler, Unsub
from .signal_controller import SignalController

_LOGGER = logging.getLogger(__name__)


class ForecastSource(Protocol):
    def read(self) -> SolarForecast: ...


@dataclass(frozen=True, slots=True)
class ReplanEntry:
    """One line of the re-plan log (plan sensor attribute)."""

    at: datetime
    reason: str
    mode: str
    setpoint_w: int
    min_soc: int

    def as_dict(self) -> dict[str, Any]:
        return {"at": self.at.isoformat(), "reason": self.reason, "mode": self.mode,
                "setpoint_w": self.setpoint_w, "min_soc": self.min_soc}


class SolarControlKeys:
    """ControlRegistry keys of the Solar module (= entity translation keys)."""

    DRY_RUN = "solar_dry_run"
    EV_DAY_RESERVE = "ev_day_battery_reserve"
    EV_BATTERY_POLICY = "ev_battery_policy"


class BatteryController:
    """Plans the battery and applies the plan through VictronService (the only write gateway).

    When it plans:
    - every 15 min (:00/:15/:30/:45) while the sun is up (YAML ``replan``);
    - on ``async_plan`` calls from SolarAutomationController (sunset, predawn, full charge, 23:55);
    - debounced 2 s after the EvDemand ``plan_key()`` changes (X12) or ``request_replan``;
    - heartbeat: if nothing was published for 30 min (also at night) the plan is re-evaluated; the
      new budget and permission are published, but the plan is applied only if its mode changed
      (night holds stay as the YAML left them).
    After every plan the EnergyBudget and the BatteryPermission are published. Listeners (the
    status entities) are called after every plan or publish. Pure: no Home Assistant imports.
    """

    def __init__(self, *, engine: PlanEngine, reader: SolarStateReader, signals: SignalController,
                 forecast: ForecastSource, victron: VictronService, publisher: BudgetPublisher,
                 registry: ControlRegistry, repo: SolarMemoryRepository,
                 limits_fn: Callable[[], SystemLimits], tariff_fn: Callable[[], Tariff],
                 clock: Clock, scheduler: Scheduler, tuning: SolarTuning) -> None:
        self._engine = engine
        self._reader = reader
        self._signals = signals
        self._forecast = forecast
        self._victron = victron
        self._publisher = publisher
        self._registry = registry
        self._repo = repo
        self._limits_fn = limits_fn
        self._tariff_fn = tariff_fn
        self._clock = clock
        self._scheduler = scheduler
        self._t = tuning
        self._lock = asyncio.Lock()
        self._unsubs: list[Unsub] = []
        self._pending: Unsub | None = None
        self._pending_reason: str | None = None
        self._listeners: list[Callable[[], None]] = []
        self._last_result: PlanResult | None = None
        self._last_apply: WriteResult | None = None
        self._last_write: WriteResult | None = None
        self._last_published: datetime | None = None
        self._last_key: tuple[object, ...] | None = None
        self._log: deque[ReplanEntry] = deque(maxlen=tuning.replan_log_size)
        self._running = False

    # --- lifecycle -----------------------------------------------------------------------------
    def start(self) -> None:
        self.stop()
        self._running = True
        s = self._scheduler
        self._unsubs.append(s.at_minutes(self._t.replan_minutes, self._on_tick))
        self._unsubs.append(s.every(timedelta(minutes=5), self._on_watch))
        self._unsubs.append(self._publisher.on_demand(self._on_demand))

    def stop(self) -> None:
        self._running = False
        while self._unsubs:
            self._unsubs.pop()()
        self._cancel_pending()

    # --- state -------------------------------------------------------------------------------
    @property
    def last_result(self) -> PlanResult | None:
        return self._last_result

    @property
    def last_plan(self) -> BatteryPlan | None:
        return self._last_result.plan if self._last_result else None

    @property
    def last_permission(self) -> BatteryPermission | None:
        return self._publisher.last_permission

    @property
    def last_budget(self) -> EnergyBudget | None:
        return self._publisher.last_budget

    @property
    def last_apply(self) -> WriteResult | None:
        """Result of the latest apply (would_write = differences at that time)."""
        return self._last_apply

    @property
    def last_write(self) -> WriteResult | None:
        """Latest apply that wrote something (live)."""
        return self._last_write

    @property
    def replan_log(self) -> list[ReplanEntry]:
        return list(self._log)

    def add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb) if cb in self._listeners else None

    def controls(self) -> SolarControls:
        r = self._registry
        try:
            policy = EvBatteryPolicy(r.get(SolarControlKeys.EV_BATTERY_POLICY))
        except (KeyError, ValueError):
            policy = EvBatteryPolicy.HOLD
        try:
            reserve = float(r.get(SolarControlKeys.EV_DAY_RESERVE))
        except (KeyError, TypeError, ValueError):
            reserve = self._t.ev_day_reserve_default
        try:
            dry = bool(r.get(SolarControlKeys.DRY_RUN))
        except KeyError:
            dry = True
        return SolarControls(dry_run=dry, ev_day_reserve_pct=reserve, ev_battery_policy=policy)

    def next_plan(self, now: datetime) -> datetime:
        """Next scheduled 15-min plan while the sun is up, else the predawn plan."""
        minute = (now.minute // 15 + 1) * 15
        slot = now.replace(minute=0, second=0, microsecond=0) + timedelta(minutes=minute)
        sun = self._reader.sun_window(slot)
        if sun.contains(slot):
            return slot
        predawn = sun.start + self._t.predawn_offset
        return predawn if predawn > now else sun.start

    # --- triggers ------------------------------------------------------------------------------
    def request_replan(self, reason: str) -> None:
        """Debounced (2 s) re-plan; the latest reason wins."""
        self._pending_reason = reason
        self._cancel_pending()
        self._pending = self._scheduler.later(self._t.replan_debounce_s, self._fire_pending)

    def _fire_pending(self) -> None:
        self._pending = None
        reason = self._pending_reason or "re-plan"
        self._pending_reason = None
        self._scheduler.spawn(self.async_plan(reason), "solar re-plan")

    def _cancel_pending(self) -> None:
        if self._pending is not None:
            self._pending()
            self._pending = None

    def _on_tick(self, now: datetime) -> None:
        if self._reader.sun_window(now).contains(now):
            self._scheduler.spawn(self.async_plan("15-min plan"), "solar 15-min plan")

    def _on_watch(self, now: datetime) -> None:
        demand = self._publisher.latest_demand(now, self.controls().dry_run)
        if self._last_key is not None and demand.plan_key() != self._last_key:
            self.request_replan(f"car demand changed ({demand.reason or 'stale'})")
            return
        if self._last_published is None or now - self._last_published >= self._t.heartbeat:
            self._scheduler.spawn(self.async_plan("heartbeat", heartbeat=True), "solar heartbeat")

    def _on_demand(self, demand: EvDemand) -> None:
        effective = self._publisher.effective(demand, self.controls().dry_run)
        key = effective.plan_key()
        if key != self._last_key:
            self._last_key = key
            self.request_replan(f"car: {demand.reason or 'demand changed'}")

    # --- planning --------------------------------------------------------------------------------
    def evaluate(self, now: datetime | None = None) -> PlanResult:
        """Run the planner on the current inputs (no writes, no publish)."""
        now = now or self._clock.now()
        controls = self.controls()
        demand = self._publisher.latest_demand(now, controls.dry_run)
        snapshot = self._reader.snapshot(self._signals.means(now), now)
        return self._engine.evaluate(snapshot, self._forecast.read(), demand, controls,
                                     self._repo.memory, self._limits_fn(), self._tariff_fn())

    async def async_plan(self, reason: str, heartbeat: bool = False) -> PlanResult | None:
        """Plan, apply (unless a heartbeat with unchanged mode), publish, notify listeners."""
        async with self._lock:
            try:
                return await self._async_plan_locked(reason, heartbeat)
            except Exception:  # noqa: BLE001 - one bad plan must not stop the controller
                _LOGGER.exception("Solar plan failed (%s)", reason)
                return None

    async def _async_plan_locked(self, reason: str, heartbeat: bool) -> PlanResult:
        now = self._clock.now()
        result = self.evaluate(now)
        self._last_key = result.ctx.ev.plan_key()
        last = self._last_result
        if heartbeat and last is not None and last.plan.mode is result.plan.mode:
            self._publisher.publish(result, now)
            self._last_published = now
            self._notify()
            return result
        apply = await self._victron.async_apply(result.plan, result.ctx.controls.dry_run, now)
        self._last_apply = apply
        if apply.written:
            self._last_write = apply
        self._last_result = result
        self._publisher.publish(result, now)
        self._last_published = now
        plan = result.plan
        self._log.append(ReplanEntry(now, reason, plan.mode.value, plan.setpoint_w, plan.min_soc_pct))
        _LOGGER.debug("Solar plan (%s): %s %s W / %s %% - %s", reason, plan.mode, plan.setpoint_w,
                      plan.min_soc_pct, plan.reason)
        self._notify()
        return result

    def _notify(self) -> None:
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Solar status listener failed")
