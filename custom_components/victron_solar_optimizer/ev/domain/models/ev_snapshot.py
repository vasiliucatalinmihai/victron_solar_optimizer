"""Charger, car and plug state at one moment."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from ....shared.models.power_flow import PowerFlow
from .charger_status import ChargerStatus

DEFAULT_VOLTAGE_V = 230.0
MIN_VOLTAGE_V = 200.0


@dataclass(frozen=True, slots=True)
class EvSnapshot:
    """Charger, car and plug state at one moment.

    Units: W, A, V, %. ``voltage_v`` is normalised in ``__post_init__``: 0 or None becomes 230 V
    (B16 fix: an idle charger reports 0 V, the YAML floored that to 200 V and planned the trip
    start too early); real readings are floored at 200 V as in the YAML.
    ``plugged_in`` / ``home`` are None when the car entity is not configured; a missing tracker
    counts as home. ``switch_changed_at`` / ``limit_changed_at`` are the entities' last_changed
    (YAML ``run_min`` / ``amps_age_min``). ``limit_a`` is None when the number is unavailable.
    """

    now: datetime
    status: ChargerStatus
    power_w: float
    current_a: float
    voltage_v: float | None
    switch_on: bool
    limit_a: int | None
    limit_min_a: int
    limit_max_a: int
    autostart_on: bool | None
    car_soc_raw: float | None
    car_soc_at: datetime | None
    plugged_in: bool | None
    home: bool | None
    flow: PowerFlow
    sun_up: bool
    phases: int = 1
    switch_changed_at: datetime | None = None
    limit_changed_at: datetime | None = None
    on_ac_out: bool = True

    def __post_init__(self) -> None:
        v = self.voltage_v
        fixed = DEFAULT_VOLTAGE_V if v is None or v <= 0 else max(v, MIN_VOLTAGE_V)
        object.__setattr__(self, "voltage_v", fixed)
        object.__setattr__(self, "phases", max(int(self.phases or 1), 1))

    @property
    def volts(self) -> float:
        """Normalised voltage (never None after __post_init__)."""
        return float(self.voltage_v or DEFAULT_VOLTAGE_V)

    @property
    def connected(self) -> bool:
        """Plugged (charger status or car sensor) AND car at home (quirk 3)."""
        plugged = self.status.indicates_plugged or bool(self.plugged_in)
        return plugged and self.home is not False

    def charging(self, threshold_w: float = 300.0) -> bool:
        """Charger power above the threshold (EvDemand.charging, X3)."""
        return self.power_w > threshold_w

    def switch_state_for(self) -> timedelta:
        """Time in the current switch state (YAML run_min); 0 if unknown."""
        if self.switch_changed_at is None:
            return timedelta(0)
        return max(self.now - self.switch_changed_at, timedelta(0))

    def limit_age(self) -> timedelta:
        """Time since the current limit last changed (YAML amps_age_min); 99 min if unknown."""
        if self.limit_changed_at is None:
            return timedelta(minutes=99)
        return max(self.now - self.limit_changed_at, timedelta(0))

    @property
    def amps_now(self) -> int:
        """Current limit as int (YAML ``amps_now``, 0 when unavailable)."""
        return int(self.limit_a or 0)
