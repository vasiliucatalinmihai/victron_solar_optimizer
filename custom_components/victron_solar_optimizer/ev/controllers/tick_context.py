"""Everything one EV tick computed, handed to the publisher, notifications and status sensors."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..domain.models.budget_view import BudgetView
from ..domain.models.charge_decision import ChargeDecision
from ..domain.models.ev_controls import EvControls
from ..domain.models.ev_snapshot import EvSnapshot
from ..domain.models.trip_plan import TripPlan
from ..domain.session.session_accountant import SessionStep


@dataclass(frozen=True, slots=True)
class TickContext:
    """Everything one EV tick computed (inputs, decision, session step, writes)."""

    now: datetime
    snapshot: EvSnapshot
    controls: EvControls
    budget: BudgetView
    decision: ChargeDecision
    soc_est: float | None
    trip: TripPlan | None
    schedule: TripPlan | None
    headroom_w: float
    headroom5_w: float
    session: SessionStep
    effective_target: float
    written: list[str] = field(default_factory=list)
    would_write: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
