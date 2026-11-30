"""The user controls of the EV module at one moment."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .charge_mode import ChargeMode

TRIP_TARGET_SOC = 100.0


@dataclass(frozen=True, slots=True)
class EvControls:
    """The user controls of the EV module at one moment (values of the setting entities).

    SoC in %, amps in A, interval in minutes. ``trip_departure`` is timezone-aware or None.
    """

    mode: ChargeMode = ChargeMode.AUTO
    target_soc: float = 80.0
    min_soc: float = 25.0
    max_amps: int = 25
    trip_enabled: bool = False
    trip_departure: datetime | None = None
    grid_charge_tonight: bool = False
    grid_target_soc: float = 80.0
    change_interval_min: float = 3.0
    dry_run: bool = True

    def trip_active(self, now: datetime) -> bool:
        """Trip switch on and the departure still ahead (YAML ``trip``)."""
        return self.trip_enabled and self.trip_departure is not None and self.trip_departure > now

    def effective_target(self, now: datetime, trip_target: float = TRIP_TARGET_SOC) -> float:
        """100 % while a trip is active, else the daily target (fixes B2 on the EV side)."""
        return trip_target if self.trip_active(now) else self.target_soc
