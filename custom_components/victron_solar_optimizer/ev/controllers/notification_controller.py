"""Phone notifications of the EV module (spec 2.3), through the shared NotifyService."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from ...shared.models.notification import Notification
from ...shared.models.send_result import SendResult
from ..domain.models.charge_action import ChargeAction
from ..domain.models.charge_mode import ChargeMode
from ..domain.models.daily_weather import DailyWeather
from ..domain.models.decision_kind import DecisionKind
from ..domain.notifications.notification_texts import NotificationTexts
from ..domain.planning.evening_advice import EveningAdvice
from ..domain.planning.evening_advisor import EveningAdvisor
from ..domain.tuning import DEFAULT_TUNING, EvTuning
from ..entities.ev_specs import EvSpecs as S
from .ev_controls_reader import EvControlsReader
from .tick_context import TickContext

_LOGGER = logging.getLogger(__name__)

SendFn = Callable[[Notification, datetime], Awaitable[SendResult]]
WeatherFn = Callable[[], Awaitable[list[DailyWeather] | None]]


class NotificationController:
    """Phone notifications of the EV module (spec 2.3). English texts, tags ``ev_<name>``.

    - ``plug_sun`` (arrive home / 10:00): solar mode, not connected, 9 <= hour < 15, soc <= 65,
      solar for the car today >= 5 kWh, sun up.
    - ``evening_plan`` (20:00): EveningAdvisor; sets ``grid_charge_tonight`` (and
      ``grid_target_soc``) through the ControlRegistry; messages for top-up / low / sunny.
    - ``plugged`` (connected for 1 min): solar mode, soc < target, no trip, grid tonight off.
    - ``session_summary`` (once per session, B8 fix): when the session reached its target and the
      charger has been off for 2 min, or when the session ended (unplugged); total >= 0.5 kWh.
    - ``full_idle``: soc_est > 94 % for 2 h, not in a trip.
    - ``charger_fault``: start retries exhausted (B11 fix).
    - 08:00: ``grid_charge_tonight`` off (also in Off mode). Nothing else is sent in Off mode.
    Quiet hours 22-08 are handled by NotifyService, which queues instead of dropping (B15 fix).
    "Solar for the car today / tomorrow" = EnergyBudget ``surplus_left_today_kwh`` /
    ``surplus_tomorrow_kwh`` (0 / None on the meter fallback).
    """

    def __init__(self, send: SendFn, controls: EvControlsReader, advisor: EveningAdvisor,
                 texts: NotificationTexts, weather: WeatherFn | None,
                 daily_use_fn: Callable[[], float], tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._send = send
        self._controls = controls
        self._advisor = advisor
        self._texts = texts
        self._weather = weather
        self._daily_use = daily_use_fn
        self._t = tuning
        self.ctx: TickContext | None = None
        self._connected_since: datetime | None = None
        self._plugged_sent_for: datetime | None = None
        self._above_since: datetime | None = None
        self._full_idle_sent = False
        self._summary_sent_for: str | None = None
        self.last_results: dict[str, str] = {}
        self.last_advice: EveningAdvice | None = None
        self._dry_marked: set[str] = set()  # dedup markers set by a message that was only logged (dry run)

    def restore(self, summary_sent_for: str | None, dry_run: bool = False) -> None:
        """Restore the summary marker; in dry run it counts as only logged (``forget_dry_run``)."""
        self._summary_sent_for = summary_sent_for
        if dry_run and summary_sent_for:
            self._dry_marked.add("session_summary")

    @property
    def summary_sent_for(self) -> str | None:
        return self._summary_sent_for

    def forget_dry_run(self) -> list[str]:
        """Dry run turned off: forget the dedup markers of messages that were only logged.

        So the first real session summary / full-idle message after cutover is sent. The
        ``plugged`` marker is kept: a car plugged in hours ago should not get "plugged" at cutover.
        Returns the names forgotten.
        """
        forgotten = sorted(self._dry_marked & {"session_summary", "full_idle"})
        if "session_summary" in forgotten:
            self._summary_sent_for = None
        if "full_idle" in forgotten:
            self._full_idle_sent = False
        self._dry_marked.clear()
        return forgotten

    # --- helpers -------------------------------------------------------------------------------
    async def _notify(self, name: str, title: str, message: str, now: datetime,
                      once_per_day: bool = True) -> SendResult:
        n = Notification(tag=f"ev_{name}", title=title, message=message,
                         once_per_day=once_per_day, data={"group": "ev"})
        result = await self._send(n, now)
        self.last_results[name] = f"{result.value} {now.isoformat(timespec='minutes')}"
        if result is SendResult.DRY_RUN:
            self._dry_marked.add(name)
        else:
            self._dry_marked.discard(name)
        _LOGGER.debug("EV notification %s: %s", name, result)
        return result

    @staticmethod
    def _today_kwh(ctx: TickContext) -> float:
        return 0.0 if ctx.budget.is_meter else max(ctx.budget.budget.surplus_left_today_kwh, 0.0)

    @staticmethod
    def _tomorrow_kwh(ctx: TickContext) -> float | None:
        return None if ctx.budget.is_meter else ctx.budget.budget.surplus_tomorrow_kwh

    def _days_left(self, ctx: TickContext) -> float:
        return round(max((ctx.soc_est or 0.0) - ctx.controls.min_soc, 0.0)
                     / max(self._daily_use(), 1.0), 1)

    # --- scheduled -----------------------------------------------------------------------------
    async def async_plug_sun(self, now: datetime) -> bool:
        """Arrive home / 10:00 reminder."""
        ctx = self.ctx
        if ctx is None or not ctx.controls.mode.is_solar_mode or ctx.snapshot.connected:
            return False
        soc = int(ctx.soc_est or 0)
        today = self._today_kwh(ctx)
        lo, hi = self._t.plug_sun_hours
        if not (lo <= now.hour < hi and soc <= self._t.plug_sun_max_soc
                and today >= self._t.plug_sun_min_kwh and ctx.snapshot.sun_up):
            return False
        title, msg = self._texts.plug_sun(soc, today, ctx.controls.target_soc)
        await self._notify("plug_sun", title, msg, now)
        return True

    async def async_evening(self, now: datetime) -> EveningAdvice | None:
        """20:00 evening plan."""
        ctx = self.ctx
        controls = self._controls.read()
        if ctx is None or controls.mode is ChargeMode.OFF:
            return None
        weather = await self._weather() if self._weather is not None else None
        advice = self._advisor.advise(
            now, ctx.soc_est or 0.0, self._daily_use(), controls.min_soc, controls.target_soc,
            controls.behaviour_mode(now), ctx.snapshot.connected, self._tomorrow_kwh(ctx), weather,
            self._texts.kpp * 100)
        self.last_advice = advice
        if advice.grid_target is not None:
            self._controls.set(S.GRID_TARGET_SOC.key, float(advice.grid_target))
        if advice.grid_tonight is not None:
            self._controls.set(S.GRID_CHARGE_TONIGHT.key, advice.grid_tonight)
        if advice.title:
            await self._notify("evening_plan", advice.title, advice.message, now)
        return advice

    def reset_grid_tonight(self, _now: datetime | None = None) -> None:
        """08:00: grid charge tonight off (runs in every mode)."""
        self._controls.set(S.GRID_CHARGE_TONIGHT.key, False)

    async def async_charger_fault(self, now: datetime, attempts: int) -> None:
        title, msg = self._texts.charger_fault(attempts)
        await self._notify("charger_fault", title, msg, now)

    # --- every tick ----------------------------------------------------------------------------
    async def async_on_tick(self, ctx: TickContext) -> None:
        self.ctx = ctx
        if ctx.controls.mode is ChargeMode.OFF:
            self._connected_since = None
            self._above_since = None
            return
        await self._check_plugged(ctx)
        await self._check_session(ctx)
        await self._check_full_idle(ctx)

    async def _check_plugged(self, ctx: TickContext) -> None:
        snap, c = ctx.snapshot, ctx.controls
        if not snap.connected:
            self._connected_since = None
            return
        if self._connected_since is None:
            self._connected_since = ctx.now
        if self._plugged_sent_for == self._connected_since:
            return
        if ctx.now - self._connected_since < self._t.plugged_delay:
            return
        self._plugged_sent_for = self._connected_since
        soc = int(ctx.soc_est or 0)
        if not (c.mode.is_solar_mode and soc < c.effective_target(ctx.now) and not c.trip_active(ctx.now)
                and not c.grid_charge_tonight):
            return
        title, msg = self._texts.plugged(soc, snap.sun_up, self._today_kwh(ctx), self._tomorrow_kwh(ctx),
                                         self._days_left(ctx), c.effective_target(ctx.now),
                                         self._t.plugged_min_kwh)
        await self._notify("plugged", title, msg, ctx.now)

    async def _check_session(self, ctx: TickContext) -> None:
        step = ctx.session
        session = step.ended or step.session
        if session is None or session.total_kwh < self._t.session_min_kwh:
            return
        key = session.started_at.isoformat()
        if self._summary_sent_for == key:
            return
        snap = ctx.snapshot
        done_charging = (ctx.decision.kind is DecisionKind.FULL
                         and ctx.decision.action is ChargeAction.NONE and not snap.switch_on
                         and snap.switch_state_for() >= self._t.session_stop_delay)
        if not (step.ended is not None or done_charging):
            return
        self._summary_sent_for = key
        title, msg = self._texts.session_summary(int(ctx.soc_est or 0), session.total_kwh,
                                                 session.share_pct(session.solar_kwh))
        await self._notify("session_summary", title, msg, ctx.now, once_per_day=False)

    async def _check_full_idle(self, ctx: TickContext) -> None:
        soc = ctx.soc_est or 0.0
        if soc <= self._t.full_idle_soc:
            self._above_since = None
            self._full_idle_sent = False
            return
        if self._above_since is None:
            self._above_since = ctx.now
            return
        if (self._full_idle_sent or ctx.now - self._above_since < self._t.full_idle_for
                or ctx.controls.trip_active(ctx.now)):
            return
        self._full_idle_sent = True  # once per period above 94 % (plus NotifyService once per day)
        title, msg = self._texts.full_idle(int(soc), ctx.controls.target_soc)
        await self._notify("full_idle", title, msg, ctx.now)
