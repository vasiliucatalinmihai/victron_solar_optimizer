"""30 s loop: snapshot + budget -> policy -> charger commands, plus early ticks on changes."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from ...shared.models.rolling_mean import TimeWeightedMean
from ..budget.budget_provider import EnergyBudgetProvider
from ..domain.learning.car_current_learner import CarCurrentLearner
from ..domain.models.charge_mode import ChargeMode
from ..domain.models.charger_command import ChargerCommand
from ..domain.models.ev_controls import EvControls
from ..domain.models.ev_snapshot import EvSnapshot
from ..domain.models.policy_input import PolicyInput
from ..domain.models.trip_plan import TripPlan
from ..domain.planning.headroom_calculator import HeadroomCalculator
from ..domain.planning.trip_planner import TripPlanner
from ..domain.policies.policy_factory import PolicyFactory
from ..domain.rules.command_planner import CommandPlanner
from ..domain.tuning import DEFAULT_TUNING, EvTuning
from ..services.charger_service import ChargerService
from ..services.ev_memory_repository import EvMemoryRepository
from ..services.ev_state_reader import EvStateReader
from .car_controller import CarController
from .demand_publisher import DemandPublisher
from .ev_controls_reader import EvControlsReader
from .notification_controller import NotificationController
from .scheduler import Scheduler, Unsub
from .session_controller import SessionController
from .status_reporter import StatusReporter
from .tick_context import TickContext

_LOGGER = logging.getLogger(__name__)


class EvController:
    """30 s loop: snapshot + budget -> policy -> charger commands (architecture 3.2).

    - Ticks every 30 s, plus debounced (2 s) early ticks on charger / car state changes and on
      control changes. Ticks never overlap (a request during a tick re-runs once afterwards).
    - Nothing happens before ``activate()`` (hass started and controls restored); until then
      the registry returns the defaults, so dry run is ON.
    - Owns the 5-min time-weighted headroom mean (sampled every tick) and the learner minute.
    - Plug & Charge is set only after a mode or dry-run change (on in Now / Off, off in Auto /
      Solar only). Entering Off resets the current to max_amps once; Off is otherwise hands-off.
    - Every write goes through ``ChargerService`` (dry run -> would_write only).
    - Publishes EvDemand every tick and pushes the status sensors.
    """

    def __init__(self, *, reader: EvStateReader, budget: EnergyBudgetProvider, policies: PolicyFactory,
                 charger: ChargerService, sessions: SessionController, demand: DemandPublisher,
                 car: CarController, notifications: NotificationController | None,
                 controls: EvControlsReader, repo: EvMemoryRepository, scheduler: Scheduler,
                 reporter: StatusReporter, clock: Any, inverter_max_w: float | None,
                 tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._reader = reader
        self._budget = budget
        self._policies = policies
        self._charger = charger
        self._sessions = sessions
        self._demand = demand
        self._car = car
        self._notifications = notifications
        self._controls = controls
        self._repo = repo
        self._scheduler = scheduler
        self._reporter = reporter
        self._clock = clock
        self._inverter_max_w = inverter_max_w
        self._t = tuning
        self._headroom = HeadroomCalculator(tuning)
        self._trip_planner = TripPlanner(tuning)
        self._learner = CarCurrentLearner(tuning)
        self._commands = CommandPlanner()
        self.headroom_mean = TimeWeightedMean(tuning.headroom_mean_window)
        self._unsubs: list[Unsub] = []
        self._pending_tick: Unsub | None = None
        self._pending_reason = "tick"
        self._ready = False
        self._busy = False
        self._again = False
        self._mode_changed = False
        self._last_learn: datetime | None = None
        self.last: TickContext | None = None

    # --- lifecycle -----------------------------------------------------------------------------
    @property
    def ready(self) -> bool:
        return self._ready

    def activate(self) -> None:
        """Start ticking (call after hass started and the controls are restored)."""
        if self._ready:
            return
        self._ready = True
        s = self._scheduler
        self._unsubs.append(s.every(self._t.tick_interval, lambda _now: s.spawn(self.async_tick("tick"))))
        watched = self._reader.settings.watched_entities()
        if watched:
            self._unsubs.append(s.on_change(watched, self._on_entity_change))
        self._unsubs.append(self._controls.registry.listen(self._on_control_change))
        s.spawn(self.async_tick("start"))

    def stop(self) -> None:
        self._ready = False
        while self._unsubs:
            self._unsubs.pop()()
        if self._pending_tick is not None:
            self._pending_tick()
            self._pending_tick = None

    # --- triggers ------------------------------------------------------------------------------
    def _on_entity_change(self, entity_id: str, old: str | None, new: str | None) -> None:
        if old == new:
            return
        self.request_tick(f"{entity_id} changed")

    def _on_control_change(self, key: str, _value: Any) -> None:
        if key in EvControlsReader.MODE_KEYS:
            self._mode_changed = True
        self.request_tick(f"{key} changed")

    def request_tick(self, reason: str) -> None:
        """Debounced early tick (2 s)."""
        if not self._ready:
            return
        self._pending_reason = reason
        if self._pending_tick is not None:
            return

        def _fire(_now: datetime) -> None:
            self._pending_tick = None
            self._scheduler.spawn(self.async_tick(self._pending_reason))

        self._pending_tick = self._scheduler.later(self._t.early_tick_debounce, _fire)

    # --- the tick ------------------------------------------------------------------------------
    async def async_tick(self, reason: str = "tick") -> TickContext | None:
        if not self._ready:
            return None
        if self._busy:
            self._again = True
            return None
        self._busy = True
        try:
            ctx = await self._async_tick_once(reason)
            while self._again:
                self._again = False
                ctx = await self._async_tick_once("re-run")
            return ctx
        finally:
            self._busy = False

    async def _async_tick_once(self, reason: str) -> TickContext:
        now = self._clock.now()
        controls = self._controls.read()
        snap = self._reader.snapshot(now)
        budget = self._budget.current(now)
        headroom = self._headroom.for_budget(snap.flow, snap.power_w, budget, snap.on_ac_out,
                                             self._inverter_max_w)
        self.headroom_mean.add(now, headroom)
        head5 = self.headroom_mean.mean(now)
        head5 = headroom if head5 is None else head5
        self._car.sync(snap)
        soc_est = self._car.soc_estimate()
        step = self._sessions.on_tick(now, snap, soc_est)
        soc_est = self._car.soc_estimate()
        trip = self._trip(now, snap, controls, soc_est)
        schedule = self._schedule(now, snap, controls, soc_est)
        inp = PolicyInput(now=now, snapshot=snap, controls=controls, budget=budget, soc_est=soc_est,
                          trip=trip, headroom_w=headroom, headroom5_w=head5, schedule=schedule)
        decision = self._policies.for_mode(controls.mode).decide(inp)
        self._charger.guard.observe(now, snap.switch_on, decision.is_start)
        cmds = self._mode_change_commands(snap, controls, inp.max_amps)
        if controls.mode is not ChargeMode.OFF:
            interval = timedelta(minutes=controls.change_interval_min)
            cmds += self._commands.commands(decision, snap, interval, now)
        result = await self._charger.async_apply(cmds, controls.dry_run, now)
        if self._charger.guard.take_new_fault() and self._notifications is not None:
            await self._notifications.async_charger_fault(now, self._charger.guard.attempts)
        self._learn(now, snap, soc_est)
        ctx = TickContext(now=now, snapshot=snap, controls=controls, budget=budget, decision=decision,
                          soc_est=soc_est, trip=trip, schedule=schedule, headroom_w=headroom,
                          headroom5_w=head5,
                          session=step, effective_target=controls.effective_target(now, self._t.trip_target_soc),
                          written=result.written, would_write=result.would_write,
                          skipped=result.skipped, errors=result.errors)
        self._demand.publish(self._demand.build(now, snap, controls, decision, soc_est,
                                                trip or schedule, self._sessions.energy_today_kwh,
                                                reason))
        if self._notifications is not None:
            await self._notifications.async_on_tick(ctx)
            summary = self._notifications.summary_sent_for
            if self._repo.memory.timers.get("summary_sent_for") != summary:
                if summary is None:  # forgotten after a dry-run-only summary (cutover)
                    self._repo.memory.timers.pop("summary_sent_for", None)
                else:
                    self._repo.memory.timers["summary_sent_for"] = summary
                self._repo.save()
        self._reporter.report(ctx, self._repo.memory, {
            **self._charger.guard.as_dict(),
            "headroom_samples": self.headroom_mean.sample_count,
            "tick_reason": reason,
        }, self._car.daily_use(), self._car.days_left(controls.min_soc))
        self.last = ctx
        return ctx

    def _trip(self, now: datetime, snap: EvSnapshot, controls: EvControls,
              soc_est: float | None) -> TripPlan | None:
        if not controls.trip_active(now) or controls.trip_departure is None:
            return None
        m = self._repo.memory
        max_a = min(max(controls.max_amps, snap.limit_min_a), snap.limit_max_a)
        return self._trip_planner.plan(soc_est or 0.0, controls.trip_departure, m.amps_low, m.amps_high,
                                       max_a, snap.volts, snap.phases, self._reader.settings.capacity_kwh)

    def _schedule(self, now: datetime, snap: EvSnapshot, controls: EvControls,
                  soc_est: float | None) -> TripPlan | None:
        """Last-resort grid plan of an active schedule (planned like a trip, to the schedule's %)."""
        if not controls.schedule_active(now) or controls.schedule_ready_at is None:
            return None
        m = self._repo.memory
        max_a = min(max(controls.max_amps, snap.limit_min_a), snap.limit_max_a)
        return self._trip_planner.plan(soc_est or 0.0, controls.schedule_ready_at, m.amps_low,
                                       m.amps_high, max_a, snap.volts, snap.phases,
                                       self._reader.settings.capacity_kwh,
                                       target_soc=controls.schedule_target_soc)

    def _mode_change_commands(self, snap: EvSnapshot, controls: EvControls,
                              max_amps: int) -> list[ChargerCommand]:
        """Plug & Charge (and the Off current reset) only right after a mode / dry-run change."""
        if not self._mode_changed:
            return []
        self._mode_changed = False
        cmds: list[ChargerCommand] = []
        desired = controls.mode.wants_autostart
        if self._reader.settings.charger_autostart and snap.autostart_on is not desired:
            cmds.append(ChargerCommand.autostart(desired))
        if controls.mode is ChargeMode.OFF and snap.amps_now != max_amps:
            cmds.append(ChargerCommand.set_current(max_amps))
        return cmds

    def _learn(self, now: datetime, snap: EvSnapshot, soc_est: float | None) -> None:
        if not snap.switch_on:
            return
        if self._last_learn is not None and now - self._last_learn < self._t.learner_interval:
            return
        self._last_learn = now
        m = self._repo.memory
        low, high = self._learner.observe(now, snap.switch_on, snap.limit_a, snap.current_a,
                                          soc_est or 0.0, snap.limit_changed_at, m.amps_low, m.amps_high)
        if (low, high) != (m.amps_low, m.amps_high):
            _LOGGER.info("EV learned car current: low %s -> %s A, high %s -> %s A",
                         m.amps_low, low, m.amps_high, high)
            m.amps_low, m.amps_high = low, high
            self._repo.save()
