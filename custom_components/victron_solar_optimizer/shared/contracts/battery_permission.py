"""Solar -> EV: whether the car may use the house battery, how much, down to which SoC, and why."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import ClassVar

from .battery_request import BatteryRequest
from .permission_reason import PermissionReason


@dataclass(frozen=True, slots=True)
class BatteryPermission:
    """Solar -> EV: whether the car may use the house battery, how much, down to which SoC, and why.

    Units: power in W, SoC in %, value in currency/kWh, energy in kWh. ``published_at`` is
    excluded from equality.
    """

    published_at: datetime = field(compare=False)
    answers: BatteryRequest                       # which request this decides
    allowed: bool
    max_discharge_w: float                        # 0 if not allowed; else inverter_max - house (>= 0), W
    floor_soc_pct: float                          # house SoC the car may drain down to, %
    reason: PermissionReason
    explanation: str                              # human text, shown in both status sensors
    value_per_kwh: float | None                   # import*eta - export, currency/kWh (tariff mode)
    expected_export_tomorrow_kwh: float | None
    policy: str                                   # "hold" | "tariff" (Solar select)

    MAX_AGE: ClassVar[timedelta] = timedelta(minutes=30)
    DEFAULT_POLICY: ClassVar[str] = "hold"

    @classmethod
    def denied(
        cls, now: datetime, reason: PermissionReason = PermissionReason.SOLAR_DISABLED
    ) -> BatteryPermission:
        """Default when Solar is disabled or has not answered: battery not allowed."""
        return cls(
            published_at=now,
            answers=BatteryRequest.NONE,
            allowed=False,
            max_discharge_w=0.0,
            floor_soc_pct=100.0,
            reason=reason,
            explanation=f"House battery not available for the car ({reason.value.replace('_', ' ')})",
            value_per_kwh=None,
            expected_export_tomorrow_kwh=None,
            policy=cls.DEFAULT_POLICY,
        )

    def is_fresh(self, now: datetime, max_age: timedelta = MAX_AGE) -> bool:
        """True if published at most ``max_age`` before ``now``."""
        return now - self.published_at <= max_age
