"""Algorithm tuning constants of the Solar module (from docs/spec.md, "Shared constants" and "Hardcoded constants").

Defined inside ``solar/domain`` because pure domain code may only import ``solar.domain`` (purity
test); ``solar/solar_tuning.py`` re-exports it for the rest of the module. These are not user
settings. ``reserve_soc`` and ``balance_days`` have config-flow overrides (CONF_RESERVE_SOC /
CONF_BALANCE_DAYS) applied by ``SolarTuning.with_settings``. Battery capacity and inverter power come
from SystemCapabilities at runtime; the ``fallback_*`` values are used only when the Cerbo cannot
tell (spec bug B18).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import time, timedelta
from typing import Any

from ...const import CONF_BALANCE_DAYS, CONF_RESERVE_SOC


@dataclass(frozen=True, slots=True)
class SolarTuning:
    """Algorithm tuning constants of the Solar module. Units: W, kW, kWh, %, hours."""

    # --- ESS targets -------------------------------------------------------------------------
    reserve_soc: int = 20                       # lowest ESS min SoC the optimizer writes, %
    normal_setpoint_w: int = 30                 # normal grid setpoint (slight import), W
    grid_charge_setpoint_w: int = 3000          # balancing grid-charge setpoint, W
    balance_days: int = 5                       # plan balancing (goal 100 %, margin x1.25) at >= this
    # sunset grid charge needs >= balance_days + 1 days since full AND SoC below this:
    balancing_soc_limit: float = 99.0

    # --- system (fallbacks only; real values from SystemCapabilities, B18) -------------------
    fallback_battery_kwh: float = 16.0
    fallback_inverter_max_w: int = 4000
    array_peak_kw: float = 6.5                  # cap for the modelled PV peak, kW DC

    # --- sun-curve / forecast model ----------------------------------------------------------
    day_frac: float = 0.83                      # effective production window / (sunset - sunrise)
    inverter_eff: float = 0.95                  # PV DC -> AC and house AC -> DC
    peak_trust_lo: float = 0.2                  # trust real-PV implied peak for 0.2*pi < theta < 0.8*pi
    peak_trust_hi: float = 0.8
    min_rest: float = 0.05                      # minimal (1 + cos theta) for the forecast peak
    k_full_weight_kwh: float = 8.0              # k_today gets full weight at 8 kWh forecast so far
    k_min_so_far_kwh: float = 1.0               # k_today used only when fc_so_far > 1 kWh
    k_min: float = 0.5                          # k_today clamp
    k_max: float = 3.0
    clip_now_horizon_h: float = 0.5             # (pv_now - clip) * 0.5 lower bound of the clip estimate

    # --- battery share / export --------------------------------------------------------------
    fill_margin: float = 1.2
    clip_margin: float = 1.2
    balancing_margin_factor: float = 1.25       # margin 1.2 -> 1.5 while balancing
    min_surplus_kwh: float = 0.1                # share denominator floor
    full_export_share: float = 0.02             # share <= this -> export the full cap
    step_w: int = 100                           # export setpoint step (floored)
    min_export_w: int = 100                     # export mode needs at least this

    # --- min-SoC holds -----------------------------------------------------------------------
    hold_gap: int = 3                           # min SoC sits >= 3 % below SoC (no "SoC below min")
    hold_round: int = 5                         # export hold floored to 5 %
    hold_cap: int = 95
    deficit_horizon_h: float = 0.5              # % of battery to cover the deficit for 30 min

    # --- EV / economics ----------------------------------------------------------------------
    ev_day_reserve_default: float = 60.0        # house battery goal on EV-solar days, %
    tariff_roundtrip_eff: float = 0.9           # battery round trip efficiency (tariff mode)
    tariff_margin: float = 1.2                  # expected export tomorrow >= available * 1.2
    assumed_sunrise_soc: float = 30.0           # ev_solar_tomorrow: house SoC at sunrise while sun up

    # --- overnight house load (outlook to sunrise) -----------------------------------------------
    evening_hours: float = 2.0                  # hours at the current 60-min house load, then night rate
    night_house_kw_default: float = 0.5         # until a night was measured (2026-11 nights: 0.35-0.6)
    night_kw_min: float = 0.1
    night_kw_max: float = 3.0
    night_learn_alpha: float = 0.3              # EMA weight of the newest night
    night_learn_min_hours: float = 6.0          # covered hours needed for a night to count
    night_max_gap: timedelta = timedelta(minutes=10)

    # --- full-charge detection ---------------------------------------------------------------
    full_cross_soc: float = 98.8                # numeric_state "above 98.8 for 30 min"
    full_cross_for: timedelta = timedelta(minutes=30)
    full_stable_soc: float = 99.0               # tick path: SoC >= 99, unchanged >= 30 min,
    full_stable_for: timedelta = timedelta(minutes=30)
    full_repeat_after: timedelta = timedelta(hours=2)   # and >= 2 h since the last full record

    # --- calibration -------------------------------------------------------------------------
    history_days: int = 7
    scale_min: float = 0.5
    scale_max: float = 3.0
    scale_min_forecast_kwh: float = 1.0         # h[1] > 1 / h[3] > 1
    mppt_reset_max_kwh: float = 0.1             # yield_today < 0.1 after the ~21:20 MPPT day roll
    mppt_reset_min_hour: int = 12               # ... and yield_yesterday changed today after 12:00
    calibration_time: time = time(23, 55)

    # --- scheduling --------------------------------------------------------------------------
    replan_minutes: tuple[int, ...] = (0, 15, 30, 45)
    predawn_offset: timedelta = timedelta(hours=-2)
    replan_debounce_s: float = 2.0
    heartbeat: timedelta = timedelta(minutes=30)    # budget at least every 30 min (EV freshness)
    full_check_interval: timedelta = timedelta(minutes=1)
    replan_log_size: int = 10
    house_meter_max_gap: timedelta = timedelta(minutes=10)

    def with_settings(self, settings: Any) -> SolarTuning:
        """Copy with the config-flow overrides (reserve SoC, balance days); ``settings.get(key)``."""
        changes: dict[str, Any] = {}
        for key, attr in ((CONF_RESERVE_SOC, "reserve_soc"), (CONF_BALANCE_DAYS, "balance_days")):
            raw = settings.get(key)
            try:
                if raw not in (None, ""):
                    changes[attr] = int(float(raw))
            except (TypeError, ValueError):
                continue
        return replace(self, **changes) if changes else self


DEFAULT_TUNING = SolarTuning()
