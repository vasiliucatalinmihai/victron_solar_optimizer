"""What the EV controller decided, as shown by the ev_status sensor."""

from __future__ import annotations

from enum import StrEnum


class DecisionKind(StrEnum):
    """What the EV controller decided (``sensor.ev_status`` state; labels in strings.json)."""

    OFF = "off"
    UNPLUGGED = "unplugged"
    FULL = "full"
    GRID = "grid"
    SOLAR = "solar"
    WAIT = "wait"
