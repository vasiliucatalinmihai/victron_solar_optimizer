"""Hands-off: the charger runs on its own (Plug & Charge on, no commands, no messages)."""

from __future__ import annotations

from ..models.charge_action import ChargeAction
from ..models.charge_decision import ChargeDecision
from ..models.charge_mode import ChargeMode
from ..models.decision_kind import DecisionKind
from ..models.policy_input import PolicyInput
from .base_policy import ChargePolicy
from .status_text import StatusText


class OffPolicy(ChargePolicy):
    """Hands-off: the charger runs on its own. Always OFF; the controller only resets the current
    to max amps once on entering Off mode (and sets Plug & Charge on)."""

    mode = ChargeMode.OFF

    def _off(self, inp: PolicyInput) -> ChargeDecision | None:
        return ChargeDecision(DecisionKind.OFF, ChargeAction.NONE, None, StatusText.OFF)

    def _grid_reason(self, inp: PolicyInput) -> str | None:  # pragma: no cover - never reached
        return None
