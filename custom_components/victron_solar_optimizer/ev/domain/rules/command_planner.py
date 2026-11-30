"""Turns a ChargeDecision into charger commands (rate limited current, set current before switch on)."""

from __future__ import annotations

from datetime import datetime, timedelta

from ..models.charge_action import ChargeAction
from ..models.charge_decision import ChargeDecision
from ..models.charger_command import ChargerCommand
from ..models.ev_snapshot import EvSnapshot
from .rate_limiter import RateLimiter


class CommandPlanner:
    """Turns a ChargeDecision into charger commands (spec 2.1 "Actions" 10).

    - STOP: switch off (only if the switch is on).
    - START: set current if it changes (exempt from the rate limit), then switch on.
    - ADJUST: set current if it changes and the change interval has passed.
    - NONE: nothing.
    ``amps_change`` = int(target) != amps_now and target >= min_a and (start or limit age >= interval).
    """

    def __init__(self, rate_limiter: RateLimiter | None = None) -> None:
        self._rate = rate_limiter or RateLimiter()

    def amps_change(self, decision: ChargeDecision, snap: EvSnapshot, interval: timedelta,
                    now: datetime) -> bool:
        target = decision.target_amps
        if target is None or int(target) == snap.amps_now or int(target) < snap.limit_min_a:
            return False
        return self._rate.allow(now, snap.limit_changed_at, interval, decision.is_start)

    def commands(self, decision: ChargeDecision, snap: EvSnapshot, interval: timedelta,
                 now: datetime) -> list[ChargerCommand]:
        cmds: list[ChargerCommand] = []
        if decision.action is ChargeAction.STOP:
            if snap.switch_on:
                cmds.append(ChargerCommand.switch(False))
            return cmds
        if decision.action in (ChargeAction.START, ChargeAction.ADJUST):
            if self.amps_change(decision, snap, interval, now):
                cmds.append(ChargerCommand.set_current(int(decision.target_amps or 0)))
            if decision.action is ChargeAction.START and not snap.switch_on:
                cmds.append(ChargerCommand.switch(True))
        return cmds
