"""Session energy (total / solar / grid / battery) with the real dt; energy today rolls at midnight."""

from __future__ import annotations

from datetime import datetime

from ..domain.models.ev_snapshot import EvSnapshot
from ..domain.session.session_accountant import SessionAccountant, SessionStep
from ..domain.tuning import DEFAULT_TUNING, EvTuning
from ..services.ev_memory_repository import EvMemoryRepository


class SessionController:
    """Session energy with the real dt (B9), sessions spanning the plug-in (B8), persisted.

    Every tick: ``SessionAccountant.observe`` (connected, charger power, grid import, battery
    discharge). The energy goes into the open session, ``energy_today_kwh`` (reset at local
    midnight, used for EvDemand X5) and the lifetime counter behind the SoC estimate. Runs in
    dry run and Off mode too (it only measures, as the YAML).
    """

    def __init__(self, repo: EvMemoryRepository, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._repo = repo
        self.accountant = SessionAccountant(tuning)
        self.last_closed = None

    def restore(self) -> None:
        m = self._repo.memory
        self.accountant.restore(m.session, m.accountant)
        if m.session is not None and m.session.ended_at is not None:
            self.last_closed = m.session

    @property
    def energy_today_kwh(self) -> float:
        return self._repo.memory.energy_today_kwh

    def roll_day(self, now: datetime) -> None:
        m = self._repo.memory
        if m.energy_day != now.date():
            m.energy_day = now.date()
            m.energy_today_kwh = 0.0

    def on_tick(self, now: datetime, snap: EvSnapshot, soc: float | None) -> SessionStep:
        m = self._repo.memory
        self.roll_day(now)
        step = self.accountant.observe(now, snap.connected, snap.power_w, snap.flow.import_w,
                                       snap.flow.battery_discharge_w, soc)
        m.energy_today_kwh += step.split.total_kwh
        m.energy_total_kwh += step.split.total_kwh
        if step.ended is not None:
            self.last_closed = step.ended
        m.session = self.accountant.session or step.ended or m.session
        m.accountant = self.accountant.to_dict()
        self._repo.save()
        return step
