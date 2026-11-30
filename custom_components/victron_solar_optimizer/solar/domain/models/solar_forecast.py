"""Raw VRM forecast values (not yet corrected)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SolarForecast:
    """Raw VRM forecast values in kWh (None = sensor unavailable / no VRM device)."""

    pv_today_kwh: float | None = None
    pv_remaining_kwh: float | None = None
    pv_next_hour_kwh: float | None = None
    pv_tomorrow_kwh: float | None = None
    consumption_today_kwh: float | None = None
    consumption_tomorrow_kwh: float | None = None

    @classmethod
    def empty(cls) -> SolarForecast:
        return cls()
