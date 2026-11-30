"""Pushes the EV state to the status sensors after every tick (state + attributes)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any, Protocol

from ..domain.models.charge_session import ChargeSession
from ..domain.models.ev_memory import EvMemory
from ..domain.policies.status_text import StatusText
from .tick_context import TickContext

_DRY_LABELS = frozenset({"stop", "grid_start", "grid_adjust", "solar_start", "solar_adjust"})


class StatusSink(Protocol):
    """What a status sensor offers (``StatusSensorBase.update_status``)."""

    def update_status(self, state: Any, attributes: Mapping[str, Any] | None = None) -> None: ...


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class StatusReporter:
    """Pushes the EV state to the status sensors after every tick.

    Sinks by key: ``ev_status``, ``ev_session``, ``ev_trip``, ``ev_schedule``, ``car_soc_estimate``,
    ``ev_usage``, ``car_learned_current``. Missing sinks are skipped. ``status_text`` reproduces the YAML text,
    with the "DRY RUN - " prefix for stop / start / adjust decisions in dry run.
    """

    def __init__(self, sinks: Mapping[str, StatusSink] | None = None,
                 suppressed_fn: Callable[[], list[str]] | None = None) -> None:
        self._sinks = dict(sinks or {})
        self._suppressed_fn = suppressed_fn  # last notifications only logged in dry run
        self.last_would_write: list[str] = []
        self.last_would_write_at: datetime | None = None
        self.last_status: dict[str, Any] = {}

    def add_sink(self, key: str, sink: StatusSink) -> None:
        self._sinks[key] = sink

    @staticmethod
    def status_text(ctx: TickContext) -> str:
        text = ctx.decision.reason
        if ctx.controls.dry_run and ctx.decision.legacy_label in _DRY_LABELS:
            text = StatusText.DRY_RUN_PREFIX + text
        return text

    def _push(self, key: str, state: Any, attrs: Mapping[str, Any]) -> None:
        sink = self._sinks.get(key)
        if sink is not None:
            sink.update_status(state, attrs)

    def report(self, ctx: TickContext, memory: EvMemory, extra: Mapping[str, Any],
               daily_use: float, days_left: float) -> None:
        if ctx.would_write:
            self.last_would_write = list(ctx.would_write)
            self.last_would_write_at = ctx.now
        d, snap, b = ctx.decision, ctx.snapshot, ctx.budget
        status = {
            "reason": self.status_text(ctx),
            "decision": d.legacy_label,
            "action": d.action.value,
            "target_amps": d.target_amps,
            "current_limit_a": snap.limit_a,
            "mode": ctx.controls.mode.value,
            "dry_run": ctx.controls.dry_run,
            "connected": snap.connected,
            "charger_status": snap.status.value,
            "power_w": round(snap.power_w),
            "soc_estimate": round(ctx.soc_est, 1) if ctx.soc_est is not None else None,
            "effective_target_soc": ctx.effective_target,
            "headroom_w": round(ctx.headroom_w),
            "headroom_5min_w": round(ctx.headroom5_w),
            "budget_source": b.source,
            "plan_mode": b.budget.plan_mode,
            "battery_share": round(b.battery_share, 3),
            "permission": b.permission.explanation,
            "battery_permission_allowed": b.permission.allowed,
            "want_grid_hold": d.want_grid_hold,
            "written": list(ctx.written),
            "would_write": list(ctx.would_write),
            "last_would_write": self.last_would_write,
            "last_would_write_at": _iso(self.last_would_write_at),
            "skipped": list(ctx.skipped),
            "errors": list(ctx.errors),
            "dry_run_notifications": list(self._suppressed_fn()) if self._suppressed_fn else [],
            "timers": {
                "switch_state_min": round(snap.switch_state_for().total_seconds() / 60, 1),
                "current_limit_age_min": round(snap.limit_age().total_seconds() / 60, 1),
                **{k: v for k, v in extra.items()},
            },
            "updated": ctx.now.isoformat(),
        }
        self.last_status = status
        self._push("ev_status", d.kind.value, status)
        self._push_session(ctx, memory)
        trip = ctx.trip
        self._push("ev_trip", trip.start_at if trip else None, {
            "departure": _iso(trip.departure) if trip else None,
            "finish": _iso(trip.finish_at) if trip else None,
            "energy_kwh": round(trip.energy_kwh, 2) if trip else None,
            "hours": round(trip.hours, 2) if trip else None,
            "amps_low": trip.amps_low if trip else None,
            "amps_high": trip.amps_high if trip else None,
            "due": trip.is_due(ctx.now) if trip else False,
        })
        plan = ctx.schedule
        c = ctx.controls
        self._push("ev_schedule", plan.start_at if plan else None, {
            "active": c.schedule_active(ctx.now),
            "ready_at": _iso(c.schedule_ready_at),
            "target_soc": c.schedule_target_soc,
            "energy_kwh": round(plan.energy_kwh, 2) if plan else None,
            "grid_hours": round(plan.hours, 2) if plan else None,
            "grid_due": plan.is_due(ctx.now) if plan else False,
        })
        self._push("car_soc_estimate", round(ctx.soc_est) if ctx.soc_est is not None else None, {
            "last_real_soc": memory.last_real_soc,
            "last_real_soc_at": _iso(memory.last_real_soc_at),
            "kwh_since_reading": round(memory.kwh_since_soc, 3),
        })
        self._push("ev_usage", daily_use, {
            "history": list(memory.usage_history),
            "used_today": memory.used_today_pct,
            "days_left": days_left,
        })
        self._push("car_learned_current", memory.amps_low, {"amps_high": memory.amps_high})

    def _push_session(self, ctx: TickContext, memory: EvMemory) -> None:
        s: ChargeSession | None = ctx.session.session or memory.session
        if s is None:
            self._push("ev_session", 0.0, {"energy_today_kwh": round(memory.energy_today_kwh, 3)})
            return
        self._push("ev_session", round(s.total_kwh, 3), {
            "started_at": _iso(s.started_at),
            "ended_at": _iso(s.ended_at),
            "solar_kwh": round(s.solar_kwh, 3),
            "grid_kwh": round(s.grid_kwh, 3),
            "battery_kwh": round(s.battery_kwh, 3),
            "solar_pct": s.share_pct(s.solar_kwh),
            "grid_pct": s.share_pct(s.grid_kwh),
            "battery_pct": s.share_pct(s.battery_kwh),
            "soc_at_start": s.soc_at_start,
            "energy_today_kwh": round(memory.energy_today_kwh, 3),
        })
