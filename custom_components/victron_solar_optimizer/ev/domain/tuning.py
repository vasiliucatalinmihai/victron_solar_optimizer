"""EV algorithm tuning constants (pure; re-exported by ``ev/ev_tuning.py``).

The canonical definition lives inside ``ev/domain`` because pure domain code may only import
stdlib, ``shared.contracts``, ``shared.models``, ``const`` and ``ev.domain`` (purity test).
See ``ev/ev_tuning.py`` for the documentation table; values are the YAML constants (docs/spec.md,
"Hardcoded constants") unless a bug fix says otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time, timedelta


@dataclass(frozen=True, slots=True)
class EvTuning:
    """EV algorithm tuning constants (units in the field names; see ev/ev_tuning.py)."""

    # --- loop ----------------------------------------------------------------------------------
    tick_interval: timedelta = timedelta(seconds=30)        # controller tick (YAML time_pattern /30 s)
    early_tick_debounce: timedelta = timedelta(seconds=2)   # debounce of state/control early ticks
    headroom_mean_window: timedelta = timedelta(minutes=5)  # sensor.ev_solar_headroom_5_min_mean

    # --- charging current ----------------------------------------------------------------------
    min_amps: int = 6                     # IEC 61851 minimum, fallback if the charger has no `min`
    max_amps_fallback: int = 32           # charger number `max` fallback
    default_max_amps: int = 25            # user max amps default (long cable)
    ramp_up_a: int = 3                    # max +3 A per change
    deadband_a: int = 2                   # +-2 A deadband (|want - now| < 2 -> keep)
    default_change_interval_min: int = 3  # rate limit between current changes (except starts)
    set_current_delay: timedelta = timedelta(seconds=2)     # between set current and switch on

    # --- solar hysteresis ----------------------------------------------------------------------
    solar_start_w: float = 1600.0                    # head5 >= 1600 W ...
    solar_start_off_for: timedelta = timedelta(minutes=5)   # ... and switch off >= 5 min
    solar_stop_w: float = 1100.0                     # head5 < 1100 W ...
    solar_stop_ran_for: timedelta = timedelta(minutes=10)   # ... and running >= 10 min

    # --- headroom ------------------------------------------------------------------------------
    pv_efficiency: float = 0.95           # DC PV -> AC
    house_default_w: float = 500.0        # house load when the Cerbo consumption is unavailable
    inverter_margin_w: float = 100.0      # AC-out clamp: inverter_max - 100 - house (YAML 3900 = 4000 - 100)
    inverter_max_fallback_w: float = 4000.0  # when SystemCapabilities has no inverter power

    # --- voltage -------------------------------------------------------------------------------
    default_voltage_v: float = 230.0      # used when the charger reports 0 / nothing (B16 fix)
    min_voltage_v: float = 200.0          # YAML floor for real readings

    # --- grid reasons --------------------------------------------------------------------------
    night_start: time = time(21, 0)       # Auto night top-up window 21:00-07:00
    night_end: time = time(7, 0)
    trip_target_soc: float = 100.0        # effective target while a trip is active

    # --- trip planner --------------------------------------------------------------------------
    trip_split_soc: float = 80.0          # taper split (learned low / high amps)
    trip_buffer: timedelta = timedelta(hours=1)  # done 1 h before departure
    high_amps_default_factor: float = 0.6  # default high amps = max_a * 0.6

    # --- car -----------------------------------------------------------------------------------
    default_capacity_kwh: float = 36.0    # 0.36 kWh per % in the YAML (wall energy per %)
    charging_power_w: float = 300.0       # "charging" for EvDemand / battery USE
    integrate_min_w: float = 50.0         # below this the charger power counts as 0
    integrate_max_gap: timedelta = timedelta(seconds=120)  # longer gaps are skipped (restart)
    session_end_grace: timedelta = timedelta(minutes=10)   # disconnected this long ends a session

    # --- learner (spec 2.5) --------------------------------------------------------------------
    learner_interval: timedelta = timedelta(minutes=1)
    learner_settle: timedelta = timedelta(seconds=180)     # limit unchanged >= 180 s
    learner_min_current_a: float = 3.0                     # current > 3 A
    learner_car_limited_margin_a: float = 2.5              # cur < lim - 2.5 -> car-limited
    learner_min_change_a: float = 0.3                      # store only changes >= 0.3 A

    # --- usage (spec 2.2) ----------------------------------------------------------------------
    usage_max_drop_pct: float = 40.0      # drops >= 40 % are glitches (not counted)
    usage_history_days: int = 14
    usage_min_entries: int = 3
    usage_default_pct_per_day: float = 17.0
    usage_rollover: time = time(23, 55)

    # --- car refresh ---------------------------------------------------------------------------
    refresh_min_interval: timedelta = timedelta(minutes=15)
    refresh_after_home: timedelta = timedelta(minutes=10)

    # --- charger gateway (B11) -----------------------------------------------------------------
    start_max_attempts: int = 3                            # then FAULT + charger_fault notification
    fault_retry_after: timedelta = timedelta(minutes=30)   # a latched fault is retried after this
    start_attempt_spacing: timedelta = timedelta(seconds=25)  # give the charger a tick to react

    # --- notifications (spec 2.3) --------------------------------------------------------------
    plug_sun_hours: tuple[int, int] = (9, 15)              # 9 <= hour < 15
    plug_sun_max_soc: float = 65.0
    plug_sun_min_kwh: float = 5.0
    good_sun_kwh: float = 5.0                              # tomorrow >= 5 kWh is a good day
    partial_sun_kwh: float = 2.5                           # 2.5..5 kWh: tomorrow counts in part
    sunny_conditions: tuple[str, ...] = field(default=("sunny", "partlycloudy"))
    sun_search_default_days: int = 7
    grid_days_cap: int = 3                                 # min(days, 3) - 0.5
    grid_margin_pct: float = 5.0
    plugged_min_kwh: float = 2.0
    plugged_delay: timedelta = timedelta(minutes=1)
    session_min_kwh: float = 0.5
    session_stop_delay: timedelta = timedelta(minutes=2)
    full_idle_soc: float = 94.0
    full_idle_for: timedelta = timedelta(hours=2)
    morning_time: time = time(10, 0)
    evening_time: time = time(20, 0)
    reset_time: time = time(8, 0)


DEFAULT_TUNING = EvTuning()
