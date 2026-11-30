"""PV, grid, battery and house load values at one moment, plus the sun window."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ....shared.models.power_flow import PowerFlow
from ....shared.models.time_window import TimeWindow


@dataclass(frozen=True, slots=True)
class SolarSnapshot:
    """PV, grid, battery and house load values at one moment, plus the sun window.

    Units: W, kWh, %. ``sun`` is today's sunrise..sunset while ``now`` is before today's sunset,
    otherwise tomorrow's (this is what the YAML derives from ``sun.next_rising/next_setting``).
    ``house_no_ev_*`` is the AC consumption minus the EV when the charger is on AC-out. Any value
    may be None (entity unavailable); the planner applies the YAML defaults.
    """

    now: datetime
    flow: PowerFlow
    pv_mean15_w: float | None
    pv_mean60_w: float | None
    house_no_ev_w: float | None
    house_no_ev_mean60_w: float | None
    sun: TimeWindow
    mppt_yield_today_kwh: float | None

    @property
    def soc_pct(self) -> float:
        """House battery SoC, 0 when unknown (YAML default)."""
        return self.flow.battery_soc_pct if self.flow.battery_soc_pct is not None else 0.0

    @property
    def sun_up(self) -> bool:
        return self.sun.contains(self.now)
