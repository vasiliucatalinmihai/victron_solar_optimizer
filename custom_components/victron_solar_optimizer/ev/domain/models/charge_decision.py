"""Result of a policy: kind, switch action, target amps and the reason text."""

from __future__ import annotations

from dataclasses import dataclass

from .charge_action import ChargeAction
from .decision_kind import DecisionKind


@dataclass(frozen=True, slots=True)
class ChargeDecision:
    """Result of a policy: kind, switch action, target amps and the reason text.

    ``target_amps`` is the wanted current before rate limiting (None: leave it). ``reason`` is the
    YAML ``status_text`` (without the dry-run prefix). ``want_grid_hold`` is X1 (grid charging and
    the house battery must stay out). ``solar_window`` is the YAML ``solar_ok`` (mode Auto / Solar
    only and the sun is up) and only distinguishes ``wait_sun`` from ``wait`` in ``legacy_label``.
    """

    kind: DecisionKind
    action: ChargeAction
    target_amps: int | None
    reason: str
    want_grid_hold: bool = False
    solar_window: bool = False

    @property
    def switch_on(self) -> bool | None:
        """Wanted switch state: True (start/adjust), False (stop), None (leave it)."""
        if self.action in (ChargeAction.START, ChargeAction.ADJUST):
            return True
        if self.action is ChargeAction.STOP:
            return False
        return None

    @property
    def is_start(self) -> bool:
        return self.action is ChargeAction.START

    @property
    def legacy_label(self) -> str:
        """The YAML decision name (off, unplugged, full, stop, grid_start, ..., wait_sun, wait)."""
        if self.kind in (DecisionKind.OFF, DecisionKind.UNPLUGGED):
            return self.kind.value
        if self.action is ChargeAction.STOP:
            return "stop"
        if self.kind is DecisionKind.FULL:
            return "full"
        if self.kind in (DecisionKind.GRID, DecisionKind.SOLAR):
            suffix = "start" if self.action is ChargeAction.START else "adjust"
            return f"{self.kind.value}_{suffix}"
        return "wait_sun" if self.solar_window else "wait"
