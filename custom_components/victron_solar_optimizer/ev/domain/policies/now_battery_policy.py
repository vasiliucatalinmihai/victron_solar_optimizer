"""Charges now at max amps; the house battery may help (no grid hold, X3)."""

from __future__ import annotations

from ..models.charge_mode import ChargeMode
from ..models.policy_input import PolicyInput
from .base_policy import ChargePolicy


class NowBatteryPolicy(ChargePolicy):
    """Charges now at max amps; the house battery may help (no grid hold; EvDemand USE, X3)."""

    mode = ChargeMode.NOW_BATTERY
    holds_battery_on_grid = False

    def _grid_reason(self, inp: PolicyInput) -> str | None:
        return "Now mode, house battery may help"
