"""Battery plan modes, in the planner's priority order."""

from __future__ import annotations

from enum import StrEnum


class PlanMode(StrEnum):
    """Battery plan modes, in the planner's priority order (values are the sensor state labels).

    balancing: grid charge to 100 % (cell balancing). ev_grid: the car grid-charges, house battery
    held at SoC - 3. ev_free: the car charges and the battery may help. night: sun down, normal
    ESS. ev_solar: surplus to the car instead of export. export: export the planned surplus.
    normal: normal ESS. The YAML's ``ev_hold`` was never produced (bug B1) and does not exist.
    """

    BALANCING = "balancing"
    EV_GRID = "ev_grid"
    EV_FREE = "ev_free"
    NIGHT = "night"
    EV_SOLAR = "ev_solar"
    EXPORT = "export"
    NORMAL = "normal"
