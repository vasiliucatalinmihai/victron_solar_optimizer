"""What the decision asks the charging switch to do."""

from __future__ import annotations

from enum import StrEnum


class ChargeAction(StrEnum):
    """What the decision asks the charging switch to do.

    START: switch on (current set first, not rate limited). ADJUST: keep running, maybe change the
    current (rate limited). STOP: switch off. NONE: leave the charger alone.
    """

    NONE = "none"
    START = "start"
    ADJUST = "adjust"
    STOP = "stop"
