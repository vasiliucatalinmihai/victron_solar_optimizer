"""Charges now at max amps from grid + solar; the house battery is held (X1)."""

from __future__ import annotations

from ..models.charge_mode import ChargeMode
from ..models.policy_input import PolicyInput
from .base_policy import ChargePolicy


class NowGridPolicy(ChargePolicy):
    """Charges now at max amps from grid + solar; the house battery is held (want_grid_hold, X1)."""

    mode = ChargeMode.NOW_GRID

    def _grid_reason(self, inp: PolicyInput) -> str | None:
        return "Now mode"
