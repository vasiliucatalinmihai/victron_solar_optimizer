"""Everything the EV module learns and must keep across restarts (one storage section)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from .charge_session import ChargeSession


def _dt(raw: Any) -> datetime | None:
    return datetime.fromisoformat(str(raw)) if raw else None


def _float(raw: Any) -> float | None:
    try:
        return None if raw is None else float(raw)
    except (TypeError, ValueError):
        return None


@dataclass(slots=True)
class EvMemory:
    """Everything the EV module learns and must keep across restarts (storage section ev_memory).

    - ``amps_low`` / ``amps_high``: learned car current below / at-or-above 80 % (spec 2.5).
    - ``usage_history`` (last 14 days, % per day) and ``used_today_pct`` (spec 2.2).
    - ``last_real_soc`` / ``last_real_soc_at``: last real (> 0 %) car SoC reading.
    - ``energy_total_kwh``: lifetime EV energy counter (never reset); ``kwh_at_last_soc`` is its
      value at the last real SoC reading. The estimate is last SoC + (total - ref) / (cap/100), so
      a session restart can no longer drop energy from the estimate (B8 consequence 2).
    - ``session`` (open or last closed), ``energy_today_kwh`` / ``energy_day`` (rolls at midnight).
    - ``accountant``: SessionAccountant sample state (real-dt integration across restarts).
    - ``timers``: small named ISO timestamps (e.g. summary sent for a session).
    """

    amps_low: float | None = None
    amps_high: float | None = None
    usage_history: list[float] = field(default_factory=list)
    used_today_pct: float = 0.0
    last_real_soc: float | None = None
    last_real_soc_at: datetime | None = None
    energy_total_kwh: float = 0.0
    kwh_at_last_soc: float = 0.0
    session: ChargeSession | None = None
    energy_today_kwh: float = 0.0
    energy_day: date | None = None
    last_refresh_at: datetime | None = None
    accountant: dict[str, Any] = field(default_factory=dict)
    timers: dict[str, str] = field(default_factory=dict)
    migrated: bool = False

    @property
    def kwh_since_soc(self) -> float:
        return max(self.energy_total_kwh - self.kwh_at_last_soc, 0.0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "amps_low": self.amps_low,
            "amps_high": self.amps_high,
            "usage_history": [round(float(v), 1) for v in self.usage_history],
            "used_today_pct": round(self.used_today_pct, 1),
            "last_real_soc": self.last_real_soc,
            "last_real_soc_at": self.last_real_soc_at.isoformat() if self.last_real_soc_at else None,
            "energy_total_kwh": round(self.energy_total_kwh, 6),
            "kwh_at_last_soc": round(self.kwh_at_last_soc, 6),
            "session": self.session.to_dict() if self.session else None,
            "energy_today_kwh": round(self.energy_today_kwh, 6),
            "energy_day": self.energy_day.isoformat() if self.energy_day else None,
            "last_refresh_at": self.last_refresh_at.isoformat() if self.last_refresh_at else None,
            "accountant": dict(self.accountant),
            "timers": dict(self.timers),
            "migrated": self.migrated,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any] | None) -> EvMemory:
        """Inverse of to_dict; tolerant of missing or bad keys (falls back to defaults)."""
        if not raw:
            return cls()
        session_raw = raw.get("session")
        try:
            session = ChargeSession.from_dict(session_raw) if session_raw else None
        except (KeyError, TypeError, ValueError):
            session = None
        history = []
        for v in raw.get("usage_history") or []:
            f = _float(v)
            if f is not None:
                history.append(f)
        day = raw.get("energy_day")
        try:
            energy_day = date.fromisoformat(str(day)) if day else None
        except ValueError:
            energy_day = None
        return cls(
            amps_low=_float(raw.get("amps_low")),
            amps_high=_float(raw.get("amps_high")),
            usage_history=history,
            used_today_pct=_float(raw.get("used_today_pct")) or 0.0,
            last_real_soc=_float(raw.get("last_real_soc")),
            last_real_soc_at=_dt(raw.get("last_real_soc_at")),
            energy_total_kwh=_float(raw.get("energy_total_kwh")) or 0.0,
            kwh_at_last_soc=_float(raw.get("kwh_at_last_soc")) or 0.0,
            session=session,
            energy_today_kwh=_float(raw.get("energy_today_kwh")) or 0.0,
            energy_day=energy_day,
            last_refresh_at=_dt(raw.get("last_refresh_at")),
            accountant=dict(raw.get("accountant") or {}),
            timers={str(k): str(v) for k, v in (raw.get("timers") or {}).items()},
            migrated=bool(raw.get("migrated", False)),
        )
