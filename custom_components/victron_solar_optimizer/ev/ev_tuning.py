"""EV tuning constants: every number of the YAML EV automations, in one documented place.

The dataclass itself is defined in ``ev/domain/tuning.py`` so that pure domain code can import it
(the purity test allows only ``ev.domain`` inside the module; see docs/requests-ev.md R1). This
module is the public entry point for the rest of ``ev/``.

| Field | Value | Meaning (spec reference) |
|---|---|---|
| tick_interval | 30 s | controller tick (2.1 `tick`) |
| early_tick_debounce | 2 s | early tick after a charger / car / control change |
| headroom_mean_window | 5 min | `ev_solar_headroom_5_min_mean` (2.0) |
| min_amps / max_amps_fallback | 6 / 32 A | used only if the charger number has no `min` / `max` attribute |
| default_max_amps | 25 A | user `max_amps` default |
| ramp_up_a / deadband_a | 3 / 2 A | solar adjust: +3 A max per change, +-2 A deadband, drop straight down |
| default_change_interval_min | 3 min | rate limit of current changes, starts exempt (quirk 7) |
| set_current_delay | 2 s | set current, wait, switch on (2.1 actions) |
| solar_start_w / solar_start_off_for | 1600 W / 5 min | solar start hysteresis (quirk 9) |
| solar_stop_w / solar_stop_ran_for | 1100 W / 10 min | solar stop hysteresis (quirk 9) |
| pv_efficiency | 0.95 | headroom battery target `share*max(pv*0.95 - house, 0)` |
| house_default_w | 500 W | house load fallback (headroom) |
| inverter_margin_w | 100 W | AC-out clamp `inverter_max - 100 - house` (YAML 3900 = 4000 - 100, B18) |
| inverter_max_fallback_w | 4000 W | when the Cerbo does not tell the inverter power |
| default_voltage_v / min_voltage_v | 230 / 200 V | 0 or missing voltage -> 230 V (B16 fix); real readings floored at 200 |
| night_start / night_end | 21:00 / 07:00 | Auto night top-up window |
| trip_target_soc | 100 % | effective target in trip mode |
| trip_split_soc / trip_buffer / high_amps_default_factor | 80 % / 1 h / 0.6 | trip planner |
| default_capacity_kwh | 36 kWh | car size if not configured (YAML 0.36 kWh per %) |
| charging_power_w | 300 W | "charging" for EvDemand and battery USE (X3) |
| integrate_min_w / integrate_max_gap | 50 W / 120 s | session energy integration (real dt, B9 fix) |
| session_end_grace | 10 min | a session spans the whole plug-in; it ends after 10 min disconnected (B8 fix) |
| learner_* | 1 min, 180 s, 3 A, 2.5 A, 0.3 A | car current learner (2.5) |
| usage_* | 40 %, 14 d, 3 entries, 17 %/day, 23:55 | usage tracker (2.2) |
| refresh_min_interval / refresh_after_home | 15 / 10 min | Mazda cloud refresh (quirk 3) |
| start_max_attempts / fault_retry_after / start_attempt_spacing | 3 / 30 min / 25 s | bounded start retries, then FAULT + notification (B11 fix) |
| plug_sun_* | 9-15 h, soc <= 65, >= 5 kWh | plug-in reminder (2.3) |
| good_sun_kwh, partial_sun_kwh, sunny_conditions, sun_search_default_days, grid_days_cap, grid_margin_pct | 5 kWh, 2.5 kWh, sunny/partlycloudy, 7, 3, 5 % | evening advice (2.3; partial tomorrow smooths the top-up target) |
| plugged_min_kwh / plugged_delay | 2 kWh / 1 min | plugged message |
| session_min_kwh / session_stop_delay | 0.5 kWh / 2 min | session summary |
| full_idle_soc / full_idle_for | 94 % / 2 h | full idle reminder |
| morning_time / evening_time / reset_time | 10:00 / 20:00 / 08:00 | notification schedule |
"""

from __future__ import annotations

from .domain.tuning import DEFAULT_TUNING, EvTuning

__all__ = ["DEFAULT_TUNING", "EvTuning"]
