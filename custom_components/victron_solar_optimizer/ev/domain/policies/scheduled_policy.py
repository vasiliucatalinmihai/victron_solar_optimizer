"""Ready by a date and time at a chosen %: solar first, the grid only as the last resort."""

from __future__ import annotations

from dataclasses import replace

from ..models.charge_decision import ChargeDecision
from ..models.charge_mode import ChargeMode
from ..models.decision_kind import DecisionKind
from ..models.policy_input import PolicyInput
from .auto_policy import AutoPolicy


class ScheduledPolicy(AutoPolicy):
    """Ready by a date and time at a chosen %: solar first, the grid only as the last resort.

    While the schedule is active (``EvControls.schedule_active``) the target is the schedule's %.
    The grid start is planned like a trip (``inp.schedule``: learned car current below / above
    80 %, 1 h buffer before the ready time) and recomputed every tick, so every kWh the sun adds
    moves it later. Before that start the car charges on solar surplus only (same start / stop
    hysteresis as Auto); from that start it grid-charges at max amps, with the house battery held
    (PROTECT, like any grid charge). A trip that is due wins. The night top-up of Auto does not
    run while a schedule is active. Once the ready time has passed (or none is set) the mode
    behaves exactly as Auto with the daily target.
    """

    mode = ChargeMode.SCHEDULED

    def decide(self, inp: PolicyInput) -> ChargeDecision:
        decision = super().decide(inp)
        plan = inp.schedule
        if plan is None or not inp.controls.schedule_active(inp.now):
            return decision
        if decision.kind in (DecisionKind.WAIT, DecisionKind.SOLAR):
            start = plan.start_at.strftime("%a %H:%M")
            ready = plan.departure.strftime("%a %H:%M")
            if plan.start_at <= inp.now:
                tail = f"{int(plan.target_soc)} % by {ready}"
            else:
                tail = f"grid from {start} if the sun is not enough ({int(plan.target_soc)} % by {ready})"
            if decision.kind is DecisionKind.WAIT and decision.switch_on is None:
                return replace(decision, reason=f"Waiting - solar first, {tail}")
            return replace(decision, reason=f"{decision.reason} - {tail}")
        return decision

    def _grid_reason(self, inp: PolicyInput) -> str | None:
        if not inp.controls.schedule_active(inp.now):
            return super()._grid_reason(inp)              # expired / unset: Auto
        trip = self._trip_reason(inp)
        if trip:
            return trip
        plan = inp.schedule
        if plan is not None and plan.is_due(inp.now):
            return f"ready by {plan.departure.strftime('%a %H:%M')} at {int(plan.target_soc)} %"
        return None
