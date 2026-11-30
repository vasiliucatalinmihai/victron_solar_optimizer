"""The YAML ``status_text`` for each decision (English, shown as the ev_status reason)."""

from __future__ import annotations


class StatusText:
    """The YAML ``status_text`` for each decision (spec 2.1 "status_text"), without the dry-run prefix."""

    OFF = "Off - HA leaves the charger alone (Plug & Charge on, no messages)"
    UNPLUGGED = "Car not plugged in"
    UNPLUGGED_STOP = "Car not plugged in - charger switched off"
    WAIT_SUN = "Waiting for solar surplus"
    WAIT = "Waiting - no sun, no grid charge planned"
    NOT_ENOUGH_SUN = "not enough sun"
    NO_SUN = "no sun, no grid charge planned"
    DRY_RUN_PREFIX = "DRY RUN - "

    @staticmethod
    def full(target: float) -> str:
        return f"At target {int(target)} %"

    @staticmethod
    def stop(why: str) -> str:
        return f"Stop - {why}"

    @staticmethod
    def target_reached(target: float) -> str:
        return f"target {int(target)} % reached"

    @staticmethod
    def grid_start(amps: int, reason: str) -> str:
        return f"Start grid charge at {amps} A - {reason}"

    @staticmethod
    def grid_adjust(amps: int, reason: str) -> str:
        return f"Grid charging {amps} A - {reason}"

    @staticmethod
    def solar_start(amps: int) -> str:
        return f"Start solar charge at {amps} A"

    @staticmethod
    def solar_adjust(amps: int) -> str:
        return f"Solar charging {amps} A"
