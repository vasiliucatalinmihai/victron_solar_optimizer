"""Charging session lifecycle and energy split (total / solar / grid / battery) with the real dt."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..models.charge_session import ChargeSession
from ..models.energy_split import EnergySplit
from ..tuning import DEFAULT_TUNING, EvTuning


@dataclass(frozen=True, slots=True)
class SessionStep:
    """Result of one ``observe``: the energy added, and whether a session started or ended."""

    split: EnergySplit
    session: ChargeSession | None
    started: bool = False
    ended: ChargeSession | None = None


class SessionAccountant:
    """Charging session lifecycle and energy split with the real dt (fixes B8 and B9).

    Energy: left Riemann sum over the real time between samples (the YAML assumed 30 s per tick,
    B9). The interval [previous, now] is counted at the previous sample's values; gaps longer than
    ``integrate_max_gap`` (restart, stall) are skipped. Charger power <= 50 W counts as 0 (YAML).
    Split per step (YAML formulas, plus the battery part): ``grid = min(ev, import)``,
    ``solar = max(ev - import - discharge, 0)``, ``battery = min(max(ev - import, 0), discharge)``,
    so solar + grid + battery = ev. Runs in dry run and Off mode too (it only measures).

    Lifecycle (B8 fix): a session starts when the car becomes connected and spans the whole
    plug-in, so solar stop/start cycles do not reset it. It ends once the car has been
    disconnected for ``session_end_grace`` (10 min, rides over Mazda / tracker glitches); the end
    time is when it was first seen disconnected. Energy while no session is open still counts
    for the day / lifetime totals (returned in ``split``).
    """

    def __init__(self, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._t = tuning
        self.session: ChargeSession | None = None
        self._last_at: datetime | None = None
        self._last: tuple[float, float, float] = (0.0, 0.0, 0.0)  # ev, import, discharge (W)
        self._disconnected_since: datetime | None = None

    # --- persistence ---------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "last_at": self._last_at.isoformat() if self._last_at else None,
            "last": list(self._last),
            "disconnected_since": (self._disconnected_since.isoformat()
                                   if self._disconnected_since else None),
        }

    def restore(self, session: ChargeSession | None, raw: Mapping[str, Any] | None) -> None:
        self.session = session if session is not None and session.ended_at is None else None
        raw = raw or {}
        try:
            self._last_at = datetime.fromisoformat(raw["last_at"]) if raw.get("last_at") else None
            last = raw.get("last") or [0.0, 0.0, 0.0]
            self._last = (float(last[0]), float(last[1]), float(last[2]))
            ds = raw.get("disconnected_since")
            self._disconnected_since = datetime.fromisoformat(ds) if ds else None
        except (KeyError, TypeError, ValueError, IndexError):
            self._last_at, self._last, self._disconnected_since = None, (0.0, 0.0, 0.0), None

    # --- energy ----------------------------------------------------------------------------------
    def split(self, ev_w: float, import_w: float, discharge_w: float, seconds: float) -> EnergySplit:
        """Energy of ``seconds`` at constant power, split by source (kWh)."""
        ev = ev_w if ev_w > self._t.integrate_min_w else 0.0
        if ev <= 0 or seconds <= 0:
            return EnergySplit()
        imp = max(import_w, 0.0)
        dis = max(discharge_w, 0.0)
        grid = min(ev, imp)
        solar = max(ev - imp - dis, 0.0)
        battery = min(max(ev - imp, 0.0), dis)
        k = seconds / 3_600_000
        return EnergySplit(ev * k, solar * k, grid * k, battery * k)

    def observe(self, at: datetime, connected: bool, ev_w: float, import_w: float,
                discharge_w: float, soc: float | None = None) -> SessionStep:
        split = EnergySplit()
        if self._last_at is not None and at > self._last_at:
            dt = at - self._last_at
            if dt <= self._t.integrate_max_gap:
                split = self.split(*self._last, dt.total_seconds())
        if self._last_at is None or at >= self._last_at:
            self._last_at = at
            self._last = (ev_w, import_w, discharge_w)
        if self.session is not None:
            self.session = self.session.with_energy(split)
        started = False
        ended: ChargeSession | None = None
        if connected:
            self._disconnected_since = None
            if self.session is None:
                self.session = ChargeSession(started_at=at, soc_at_start=soc)
                started = True
        elif self.session is not None:
            if self._disconnected_since is None:
                self._disconnected_since = at
            if at - self._disconnected_since >= self._t.session_end_grace:
                ended = self.session.ended(self._disconnected_since)
                self.session = None
                self._disconnected_since = None
        return SessionStep(split=split, session=self.session, started=started, ended=ended)

