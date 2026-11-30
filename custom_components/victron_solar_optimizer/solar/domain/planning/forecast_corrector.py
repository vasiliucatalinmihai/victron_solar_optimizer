"""Corrects the VRM forecast: blends today's measured/forecast ratio with the 7-day scale."""

from __future__ import annotations

from ..models.corrected_forecast import CorrectedForecast
from ..models.solar_forecast import SolarForecast
from ..models.solar_memory import SolarMemory
from ..solar_tuning import SolarTuning


class ForecastCorrector:
    """Corrects the VRM forecast: blends today's measured/forecast ratio with the 7-day scale.

    Spec 1.2::

        fc_so_far = fc_today - fc_left
        k_today   = clamp(pv_today / fc_so_far, 0.5, 3)  if fc_so_far > 1 else pv_scale
        k_weight  = min(fc_so_far / 8, 1)                if fc_so_far > 1 else 0
        k         = round(k_weight*k_today + (1-k_weight)*pv_scale, 2)

    Remaining-today values are multiplied by k; tomorrow's PV by the 7-day pv_scale and tomorrow's
    consumption by the 7-day consumption_scale (spec 2.0 ``ev_solar_tomorrow``).
    """

    def __init__(self, tuning: SolarTuning) -> None:
        self._t = tuning

    def factor(self, raw: SolarForecast, pv_today_kwh: float, pv_scale: float) -> tuple[float, float, float, float]:
        """(k, k_today, k_weight, fc_so_far)."""
        t = self._t
        fc_today = raw.pv_today_kwh or 0.0
        fc_left = raw.pv_remaining_kwh or 0.0
        fc_so_far = fc_today - fc_left
        if fc_so_far > t.k_min_so_far_kwh:
            k_today = min(max(pv_today_kwh / fc_so_far, t.k_min), t.k_max)
            k_weight = min(fc_so_far / t.k_full_weight_kwh, 1.0)
        else:
            k_today = pv_scale
            k_weight = 0.0
        k = round(k_weight * k_today + (1 - k_weight) * pv_scale, 2)
        return k, k_today, k_weight, fc_so_far

    def correct(self, raw: SolarForecast, memory: SolarMemory,
                pv_today_kwh: float | None) -> CorrectedForecast:
        k, k_today, k_weight, so_far = self.factor(raw, pv_today_kwh or 0.0, memory.pv_scale)
        return CorrectedForecast(
            raw=raw,
            k=k,
            k_today=k_today,
            k_weight=k_weight,
            fc_so_far_kwh=so_far,
            pv_remaining_kwh=(raw.pv_remaining_kwh or 0.0) * k,
            pv_next_hour_kwh=(raw.pv_next_hour_kwh or 0.0) * k,
            pv_tomorrow_kwh=(raw.pv_tomorrow_kwh * memory.pv_scale
                             if raw.pv_tomorrow_kwh is not None else None),
            consumption_tomorrow_kwh=(raw.consumption_tomorrow_kwh * memory.consumption_scale
                                      if raw.consumption_tomorrow_kwh is not None else None),
        )
