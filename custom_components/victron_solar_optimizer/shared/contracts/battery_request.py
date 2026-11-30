"""What the EV module asks of the house battery (part of EvDemand)."""

from __future__ import annotations

from enum import StrEnum


class BatteryRequest(StrEnum):
    """What the EV module asks of the house battery (part of EvDemand).

    NONE: no request. PROTECT: the car is grid-charging, keep the house battery out of it (X1).
    USE: the car is charging manually (now_battery / off mode), the battery may help (X3).
    """

    NONE = "none"
    PROTECT = "protect"
    USE = "use"
