"""How Solar answers the car's request for the house battery (select ``ev_battery_policy``)."""

from __future__ import annotations

from enum import StrEnum


class EvBatteryPolicy(StrEnum):
    """How Solar answers the car's request for the house battery (select ``ev_battery_policy``).

    HOLD: YAML parity, the battery never feeds a grid-charging car. TARIFF: the battery may feed it
    when that is profitable and tomorrow's surplus refills it (see Economics).
    """

    HOLD = "hold"
    TARIFF = "tariff"
