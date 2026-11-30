"""Planned ESS setpoint, min SoC and plan mode with reason and the numbers behind it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .plan_mode import PlanMode


@dataclass(frozen=True, slots=True)
class BatteryPlan:
    """Planned ESS setpoint (W, > 0 import, < 0 export) and min SoC (%), with mode and reason.

    ``battery_goal_pct`` / ``battery_share`` (0..1) / ``export_w`` are the plan's view of the
    battery; ``inputs`` holds every intermediate number (shown as sensor attributes).
    """

    mode: PlanMode
    setpoint_w: int
    min_soc_pct: int
    battery_goal_pct: float
    battery_share: float
    export_w: int
    reason: str
    inputs: Mapping[str, float | str | bool | None] = field(default_factory=dict)

    def targets(self) -> tuple[int, int]:
        """(setpoint_w, min_soc_pct): what VictronService writes."""
        return self.setpoint_w, self.min_soc_pct

    def summary(self) -> dict[str, Any]:
        return {"mode": self.mode.value, "setpoint_w": self.setpoint_w,
                "min_soc": self.min_soc_pct, "reason": self.reason}
