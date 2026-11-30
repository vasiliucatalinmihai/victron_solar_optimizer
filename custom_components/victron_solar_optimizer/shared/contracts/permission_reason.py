"""Why Solar allowed or denied a BatteryRequest (part of BatteryPermission)."""

from __future__ import annotations

from enum import StrEnum


class PermissionReason(StrEnum):
    """Why Solar allowed or denied a BatteryRequest (part of BatteryPermission)."""

    SOLAR_DISABLED = "solar_disabled"
    NO_REQUEST = "no_request"
    HOLD_DURING_GRID_CHARGE = "hold_during_grid_charge"
    USER_MANUAL_CHARGE = "user_manual_charge"
    TOMORROW_SURPLUS_EXPORTED = "tomorrow_surplus_exported"
    INSUFFICIENT_SURPLUS_TOMORROW = "insufficient_surplus_tomorrow"
    RESERVE_REACHED = "reserve_reached"
    NOT_PROFITABLE = "not_profitable"
