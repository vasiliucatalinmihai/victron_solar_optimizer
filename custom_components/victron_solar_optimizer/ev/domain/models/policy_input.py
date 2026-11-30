"""Everything a ChargePolicy needs for one decision."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .budget_view import BudgetView
from .ev_controls import EvControls
from .ev_snapshot import EvSnapshot
from .trip_plan import TripPlan


@dataclass(frozen=True, slots=True)
class PolicyInput:
    """Everything a ChargePolicy needs for one decision.

    ``headroom_w`` is the instantaneous EV headroom (solar adjust), ``headroom5_w`` its 5-min
    time-weighted mean (solar start / stop). ``soc_est`` None means unknown (treated as 0 %, as
    the YAML ``f(soc_est, 0)``). ``trip`` is set only while a trip is active, ``schedule`` (the
    last-resort grid plan) only while a schedule is active.
    """

    now: datetime
    snapshot: EvSnapshot
    controls: EvControls
    budget: BudgetView | None
    soc_est: float | None
    trip: TripPlan | None
    headroom_w: float
    headroom5_w: float
    schedule: TripPlan | None = None

    @property
    def soc(self) -> float:
        return self.soc_est if self.soc_est is not None else 0.0

    @property
    def max_amps(self) -> int:
        """User max amps clamped to the charger's range."""
        s = self.snapshot
        return int(min(max(self.controls.max_amps, s.limit_min_a), s.limit_max_a))

    @property
    def min_amps(self) -> int:
        return int(self.snapshot.limit_min_a)
