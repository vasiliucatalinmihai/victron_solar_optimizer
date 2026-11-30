"""Kinds of charger write commands."""

from __future__ import annotations

from enum import StrEnum


class CommandKind(StrEnum):
    """Kinds of charger write commands (the only writes the EV module makes)."""

    SET_CURRENT = "set_current"   # value: int amps (number.set_value on the current limit)
    SWITCH = "switch"             # value: bool (charging switch on/off)
    AUTOSTART = "autostart"       # value: bool (Plug & Charge switch on/off)
