"""The user controls of the EV module at one moment."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .charge_mode import ChargeMode

TRIP_TARGET_SOC = 100.0


@dataclass(frozen=True, slots=True)
class EvControls:
    """The user controls of the EV module at one moment (values of the setting entities).

    SoC in %, amps in A, interval in minutes. ``trip_departure`` / ``schedule_ready_at`` are
    timezone-aware or None.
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
    schedule_ready_at: datetime | None = None
    schedule_target_soc: float = 80.0

    def trip_active(self, now: datetime) -> bool:
        """Trip switch on and the departure still ahead (YAML ``trip``)."""
        return self.trip_enabled and self.trip_departure is not None and self.trip_departure > now

    def schedule_active(self, now: datetime) -> bool:
        """Scheduled mode with its ready-by time still ahead (after it, the mode behaves as Auto)."""
        return (self.mode is ChargeMode.SCHEDULED and self.schedule_ready_at is not None
                and self.schedule_ready_at > now)

    def behaviour_mode(self, now: datetime) -> ChargeMode:
        """The mode as it behaves now: an expired / unset schedule behaves as Auto."""
        if self.mode is ChargeMode.SCHEDULED and not self.schedule_active(now):
            return ChargeMode.AUTO
        return self.mode

    def effective_target(self, now: datetime, trip_target: float = TRIP_TARGET_SOC) -> float:
        """100 % while a trip is active (fixes B2 on the EV side), the schedule's % while a
        schedule is active, else the daily target."""
        if self.trip_active(now):
            return trip_target
        if self.schedule_active(now):
            return self.schedule_target_soc
        return self.target_soc
