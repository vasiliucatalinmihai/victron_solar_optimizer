"""Charger (OCPP-like) status reduced to what the controller needs."""

from __future__ import annotations

from enum import StrEnum


class ChargerStatus(StrEnum):
    """Charger status reduced to what the controller needs.

    Only CHARGING, SUSPENDED_EVSE and SUSPENDED_EV mean "a car is plugged in" (quirk 3); available,
    preparing and finishing are IDLE and do not count as plugged.
    """

    CHARGING = "charging"
    SUSPENDED_EVSE = "suspended_evse"
    SUSPENDED_EV = "suspended_ev"
    IDLE = "idle"
    FAULT = "fault"
    UNKNOWN = "unknown"

    @property
    def indicates_plugged(self) -> bool:
        return self in (ChargerStatus.CHARGING, ChargerStatus.SUSPENDED_EVSE, ChargerStatus.SUSPENDED_EV)

    @classmethod
    def from_raw(cls, raw: str | None) -> ChargerStatus:
        """Raw entity state (any case, spaces or dashes) -> status."""
        if raw is None:
            return cls.UNKNOWN
        text = raw.strip().lower().replace(" ", "_").replace("-", "_")
        if text in ("charging",):
            return cls.CHARGING
        if text in ("suspended_evse", "suspendedevse"):
            return cls.SUSPENDED_EVSE
        if text in ("suspended_ev", "suspendedev"):
            return cls.SUSPENDED_EV
        if text in ("available", "preparing", "finishing", "idle", "reserved", "standby"):
            return cls.IDLE
        if text in ("fault", "faulted", "error", "unavailable_fault"):
            return cls.FAULT
        return cls.UNKNOWN
