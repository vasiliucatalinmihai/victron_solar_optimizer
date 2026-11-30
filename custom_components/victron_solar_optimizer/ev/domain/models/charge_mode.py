"""User charge modes: auto, solar_only, scheduled, now_grid, now_battery, off."""

from __future__ import annotations

from enum import StrEnum


class ChargeMode(StrEnum):
    """User charge modes: auto, solar_only, scheduled, now_grid, now_battery, off.

    Values are the ``select.charge_mode`` options (labels in strings.json). ``from_legacy`` maps
    the YAML ``input_select.ev_charge_mode`` labels. ``scheduled`` (ready by a date and time at a
    chosen %, solar first, grid as last resort) has no YAML equivalent.
    """

    AUTO = "auto"
    SOLAR_ONLY = "solar_only"
    SCHEDULED = "scheduled"
    NOW_GRID = "now_grid"
    NOW_BATTERY = "now_battery"
    OFF = "off"

    @property
    def is_now(self) -> bool:
        """'Now - ...' modes: grid charge at max amps right away."""
        return self in (ChargeMode.NOW_GRID, ChargeMode.NOW_BATTERY)

    @property
    def is_solar_mode(self) -> bool:
        """Auto, Solar only and Scheduled: HA starts and stops on solar surplus."""
        return self in (ChargeMode.AUTO, ChargeMode.SOLAR_ONLY, ChargeMode.SCHEDULED)

    @property
    def wants_autostart(self) -> bool:
        """Plug & Charge desired state: on in Now and Off (the wallbox starts itself), off otherwise."""
        return self.is_now or self is ChargeMode.OFF

    @classmethod
    def from_legacy(cls, label: str | None) -> ChargeMode | None:
        """YAML input_select label (or a value) -> mode; None if unknown."""
        if label is None:
            return None
        text = label.strip()
        mapping = {
            "auto": cls.AUTO,
            "solar only": cls.SOLAR_ONLY,
            "scheduled": cls.SCHEDULED,
            "now - grid + solar": cls.NOW_GRID,
            "now - grid + solar + battery": cls.NOW_BATTERY,
            "off": cls.OFF,
        }
        found = mapping.get(text.lower())
        if found is not None:
            return found
        try:
            return cls(text)
        except ValueError:
            return None
