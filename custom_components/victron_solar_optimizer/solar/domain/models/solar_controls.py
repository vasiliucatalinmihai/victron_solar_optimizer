"""The user controls of the Solar module, read once per plan."""

from __future__ import annotations

from dataclasses import dataclass

from .ev_battery_policy import EvBatteryPolicy


@dataclass(frozen=True, slots=True)
class SolarControls:
    """The user controls of the Solar module, read once per plan (dry run ON until restored)."""

    dry_run: bool = True
    ev_day_reserve_pct: float = 60.0
    ev_battery_policy: EvBatteryPolicy = EvBatteryPolicy.HOLD
