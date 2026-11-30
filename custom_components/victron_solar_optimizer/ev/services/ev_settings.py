"""The EV install facts from the config entry (entity ids, wiring, car size), pure."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ...const import (
    CONF_CAR_CAPACITY_KWH,
    CONF_CAR_PLUGGED,
    CONF_CAR_REFRESH,
    CONF_CAR_SOC,
    CONF_CAR_TRACKER,
    CONF_CHARGER_AUTOSTART,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_MAX_CURRENT,
    CONF_CHARGER_ON_AC_OUT,
    CONF_CHARGER_PHASES,
    CONF_CHARGER_POWER,
    CONF_CHARGER_STATUS,
    CONF_CHARGER_SWITCH,
    CONF_CHARGER_VOLTAGE,
    CONF_WEATHER_ENTITY,
)

DEFAULT_CAPACITY_KWH = 36.0


@dataclass(frozen=True, slots=True)
class EvSettings:
    """The EV install facts from the config entry (CONF_CHARGER_*, CONF_CAR_*), pure.

    Optional entities are None when not configured. ``capacity_kwh`` replaces the YAML 0.36 kWh
    per % (36 kWh); ``kwh_per_pct`` = capacity / 100.
    """

    charger_power: str | None = None
    charger_current: str | None = None
    charger_voltage: str | None = None
    charger_status: str | None = None
    charger_switch: str | None = None
    charger_max_current: str | None = None
    charger_autostart: str | None = None
    phases: int = 1
    on_ac_out: bool = True
    car_soc: str | None = None
    car_plugged: str | None = None
    car_tracker: str | None = None
    car_refresh: str | None = None
    capacity_kwh: float = DEFAULT_CAPACITY_KWH
    weather_entity: str | None = None

    @property
    def kwh_per_pct(self) -> float:
        return self.capacity_kwh / 100

    def watched_entities(self) -> list[str]:
        """Charger and car entities whose change triggers an early tick."""
        ids = (self.charger_status, self.charger_switch, self.charger_max_current,
               self.charger_autostart, self.car_soc, self.car_plugged, self.car_tracker)
        return [e for e in ids if e]

    @classmethod
    def from_getter(cls, get: Callable[[str, Any], Any]) -> EvSettings:
        """Build from ``EntrySettings.get`` (or ``dict.get``)."""

        def opt(key: str) -> str | None:
            value = get(key, None)
            return str(value) if value else None

        try:
            phases = int(str(get(CONF_CHARGER_PHASES, 1) or 1))
        except ValueError:
            phases = 1
        try:
            capacity = float(get(CONF_CAR_CAPACITY_KWH, DEFAULT_CAPACITY_KWH) or DEFAULT_CAPACITY_KWH)
        except (TypeError, ValueError):
            capacity = DEFAULT_CAPACITY_KWH
        return cls(
            charger_power=opt(CONF_CHARGER_POWER),
            charger_current=opt(CONF_CHARGER_CURRENT),
            charger_voltage=opt(CONF_CHARGER_VOLTAGE),
            charger_status=opt(CONF_CHARGER_STATUS),
            charger_switch=opt(CONF_CHARGER_SWITCH),
            charger_max_current=opt(CONF_CHARGER_MAX_CURRENT),
            charger_autostart=opt(CONF_CHARGER_AUTOSTART),
            phases=max(phases, 1),
            on_ac_out=bool(get(CONF_CHARGER_ON_AC_OUT, True)),
            car_soc=opt(CONF_CAR_SOC),
            car_plugged=opt(CONF_CAR_PLUGGED),
            car_tracker=opt(CONF_CAR_TRACKER),
            car_refresh=opt(CONF_CAR_REFRESH),
            capacity_kwh=capacity if capacity > 0 else DEFAULT_CAPACITY_KWH,
            weather_entity=opt(CONF_WEATHER_ENTITY),
        )
