"""EV -> Solar: what the car does now and what it wants (published every EV tick, doubles as heartbeat)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import ClassVar

from .battery_request import BatteryRequest


@dataclass(frozen=True, slots=True)
class EvDemand:
    """EV -> Solar: what the car does now and what it wants (published every EV tick, doubles as heartbeat).

    Units: power in W, energy in kWh, SoC in % (0-100), datetimes timezone-aware.
    ``published_at`` and ``reason`` are excluded from equality, so two demands compare equal when
    their content is equal.
    """

    published_at: datetime = field(compare=False)
    dry_run: bool                    # EV shadow mode: intent fields are hypothetical
    connected: bool                  # plugged (charger status or car) AND car home
    charging: bool                   # charger power > 300 W
    power_w: float                   # live charger power, W (X4)
    included_in_house_load: bool     # charger on AC-out: Cerbo consumption contains the EV (X4/X5)
    energy_today_kwh: float          # EV energy since local midnight, kWh (X5)
    battery_request: BatteryRequest  # X1 (PROTECT) / X3 (USE)
    wants_solar: bool                # X2
    soc_pct: float | None            # estimated car SoC, %
    effective_target_soc_pct: float  # 100 when a trip is active, else the target, %
    energy_needed_kwh: float         # (target - soc) * capacity / 100, >= 0, kWh
    max_power_w: float               # max_amps * V * phases, W
    charge_start: datetime | None    # planned trip / grid start
    deadline: datetime | None        # trip departure
    reason: str = field(default="", compare=False)  # why it was published (e.g. "session started")

    MAX_AGE: ClassVar[timedelta] = timedelta(minutes=3)

    @classmethod
    def absent(cls, now: datetime) -> EvDemand:
        """Default when the EV module is disabled or its demand is stale: no car, 0 W, no request."""
        return cls(
            published_at=now,
            dry_run=False,
            connected=False,
            charging=False,
            power_w=0.0,
            included_in_house_load=False,
            energy_today_kwh=0.0,
            battery_request=BatteryRequest.NONE,
            wants_solar=False,
            soc_pct=None,
            effective_target_soc_pct=0.0,
            energy_needed_kwh=0.0,
            max_power_w=0.0,
            charge_start=None,
            deadline=None,
            reason="absent",
        )

    def is_fresh(self, now: datetime, max_age: timedelta = MAX_AGE) -> bool:
        """True if published at most ``max_age`` before ``now``."""
        return now - self.published_at <= max_age

    def plan_key(self) -> tuple[object, ...]:
        """Fields whose change triggers a Solar re-plan (X12)."""
        return (
            self.connected,
            self.charging,
            self.battery_request,
            self.wants_solar,
            self.effective_target_soc_pct,
            self.charge_start,
            self.deadline,
            self.dry_run,
        )

    def without_intents(self) -> EvDemand:
        """Copy with the intent fields neutralised (shadow rule: a live Solar ignores dry-run intents).

        Measured fields (power_w, connected, charging, energy_today_kwh) are kept.
        """
        return replace(self, battery_request=BatteryRequest.NONE, wants_solar=False)
