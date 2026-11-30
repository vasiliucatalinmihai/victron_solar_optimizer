"""VRM forecast after the k / scale corrections."""

from __future__ import annotations

from dataclasses import dataclass

from .solar_forecast import SolarForecast


@dataclass(frozen=True, slots=True)
class CorrectedForecast:
    """VRM forecast after the k / scale corrections (spec 1.2). Energy in kWh.

    ``k`` = round(k_weight * k_today + (1 - k_weight) * pv_scale, 2); today's values use k,
    tomorrow's use the 7-day scales (spec 2.0 ``ev_solar_tomorrow``).
    """

    raw: SolarForecast
    k: float
    k_today: float
    k_weight: float
    fc_so_far_kwh: float
    pv_remaining_kwh: float          # fc_left * k
    pv_next_hour_kwh: float          # fc_next_h * k
    pv_tomorrow_kwh: float | None    # x pv_scale
    consumption_tomorrow_kwh: float | None   # x consumption_scale
