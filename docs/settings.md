# Where every value comes from

Audit of the values hardcoded in the current YAML (`packages/victron_solar_optimizer.yaml`,
`script.victron_solar_plan_ev`, `packages/ev_solar_optimizer.yaml`, EV automations) and where the
integration gets them instead.

## Read from the Cerbo GX (no setting needed)

| YAML today | Value | Integration source |
|---|---|---|
| `capacity_kwh: 16`, `... / 100 * 16` | 16 kWh | BMS installed capacity (Ah) × nominal V (cells from max charge V: 57.6 / 3.6 = 16 × 3.2 = 51.2 V) × SoH → **15.9 kWh** |
| `inverter_max_w: 4000`, `3900 - house` | 4000 W | ESS max inverter power if set (> 0), else MultiPlus model `48/5000` → 5000 VA × 0.8 = **4000 W** (override in options) |
| — (not used yet) | — | Multi input current limit 32 A × 230 V → **grid max 7360 W** (EV + house must stay below) |
| — (not used yet) | — | ESS max feed-in power 5000 W → export cap |
| two MPPT `yield_today` entity ids | 2 entities | all `solarcharger_*` devices of the GX (works for any number of MPPTs) |
| `gx_device_*` entity ids | ids | resolved from the Cerbo device by unique id (no entity picking) |
| L1 only | 1 phase | grid power L2/L3 present → 3 phases |

## Config / options (install facts the Cerbo can't know)

| YAML today | Value | Setting |
|---|---|---|
| "1:1 net metering" | wrong | **import price / export price** (fixed or entity) |
| `reserve_soc: 20` | 20 % | Lowest battery charge the optimizer may use |
| `balance_days: 5` | 5 d | Full charge at least every N days |
| VRM forecast sensors | ids | VRM device (optional) |
| `weather.home` | id | Weather entity (optional) |
| charger entity ids | ids | EV charger step |
| `0.36` kWh per % | 36 kWh | **Car usable battery size** |
| Mazda entity ids | ids | Car step |
| "charger on AC-out" (comment) | yes | Charger wired to AC-out (counts in Multi consumption, limited by inverter) |
| `input_text.ev_notify_targets` | list | Notify services |

## Read from the charger entity attributes

| YAML today | Value | Source |
|---|---|---|
| amps clamp `6` … `ev_max_amps` max 32 | 6–32 A | `min` / `max` / `step` attributes of the current limit number entity |

## User controls (entities created by the integration, change any time)

EV charge mode, target SoC (80), min SoC (25), max amps (25, long cable), trip mode + departure,
grid top-up target, house battery reserve for EV days (60), current change interval (3 min),
solar dry run, EV dry run.

## Learned at runtime (stored, not configured)

| YAML today | Value | Learner |
|---|---|---|
| `pv_forecast_scale`, `consumption_forecast_scale` | 0.5–3 | PvCalibration (7-day rolling) |
| `ev_car_max_amps_low/high` | 16.1 / 12.9 A | CarCurrentLearner |
| `ev_usage_history`, default `17` %/day | 14 days | UsageTracker |
| `array_peak_kw: 6.5` | 6.5 kW | highest MPPT `max_power_today` sum over the last 30 days |
| `day_frac: 0.83` | fitted Oct 2026 | fit from actual PV vs sun window (later; constant until then) |
| `victron_last_full_charge` | date | stored when SoC ≥ 99 % |

## Constants in code (algorithm tuning, documented, not settings)

| Value | Meaning |
|---|---|
| 0.95 | inverter efficiency (DC ↔ AC) |
| 100 W | setpoint step |
| 30 W | normal grid setpoint (small import, avoids accidental export) |
| 1.2 / 1.2 | fill margin, clip margin |
| 3 % | min SoC gap below SoC (ESS never sees "SoC below min") |
| 1.6 kW / 3 min, 1.1 kW / 5 min, 10 min | EV solar start / stop hysteresis, min run |
| 2 A | current change deadband |
| 2.5 A | "car-limited" threshold for the learner |
| 80 % | car taper split for trip timing |
| 1 h | trip finish buffer |
| 30 s / 15 min | EV loop / battery plan interval |
| 21:00–07:00 | night grid top-up window |
| 22:00–08:00 | notification quiet hours |
| 230 V | fallback voltage when the charger has no voltage sensor |

## Solar

Everything the Solar module (`solar/`) uses, and where it comes from. Tuning constants live in
`SolarTuning` (`solar/domain/solar_tuning.py`, re-exported by `solar/solar_tuning.py`; it sits in
the domain package because pure code may only import `solar.domain`).

### User controls (entities, restored)

| Entity (key) | Default | Replaces | Used by |
|---|---|---|---|
| switch `solar_dry_run` | **ON** | `input_boolean.victron_solar_dry_run` | VictronService: no `number.set_value` at all while on (and until restore finished); `would_write` attribute shows what would be written |
| number `ev_day_battery_reserve` | 60 % (30–100, step 5) | `input_number.ev_house_battery_reserve` (seeded once from it if the entity had no restored state) | battery goal in `ev_solar` mode; EnergyBudget `ev_day_battery_goal_pct` |
| select `ev_battery_policy` | `hold` | new | Economics: `hold` = YAML (battery never feeds a grid-charging car); `tariff` = allowed when profitable (below) |
| button `solar_replan` | | | re-plan now |

Status sensors: `battery_plan` (state = plan mode; attributes setpoint_w, min_soc, battery_goal,
battery_share, export_w, reason, inputs, would_write, last_write, next_plan, ev_demand, permission,
replan_log), `energy_budget` (kWh PV left today; budget fields), `forecast_calibration`
(diagnostic: PV scale; consumption scale, history), `last_full_charge` (diagnostic timestamp).

### Config / options

| Setting | Default | Note |
|---|---|---|
| `reserve_soc` | 20 % | lowest min SoC written; lower clamp of every hold |
| `balance_days` | 5 d | plan aims for 100 % (margin x1.25) at >= 5 days since full; sunset grid charge at >= 6 days and SoC < 99 % |
| VRM device | – | forecast sensors resolved from the device via the entity registry (production today / remaining / next hour / tomorrow, consumption today / tomorrow); without a device every VRM-integration sensor is considered |
| weather entity | – | optional, `ForecastService.async_weather_daily` (not used by the plan) |
| inverter max W | from Cerbo | overrides `SystemCapabilities.inverter_max_w` |

### Read from the Cerbo (B18)

Battery capacity and inverter power come from `SystemCapabilities` (BMS Ah x nominal V x SoH,
ESS max inverter power / MultiPlus model), not the YAML's 16 kWh / 4000 W. Fallbacks when the Cerbo
cannot tell: 16 kWh, 4000 W. The clip threshold is `inverter_max / 0.95`.

### Learned / stored (`solar_memory` storage section)

| Value | Learner | Note |
|---|---|---|
| `pv_scale`, `consumption_scale` (0.5–3) | PvCalibration at 23:55 | 7-day window; MPPT ~21:20 day-roll fallback to `yield_yesterday`; days with actual 0 or forecast <= 1 kWh skipped |
| history (7 days) | PvCalibration | imported once from `input_text.victron_solar_forecast_history` |
| `last_full_charge` | FullChargeDetector | unknown -> no forced balancing until the first full charge (B22); imported once from `input_datetime.victron_last_full_charge` |
| `balancing_active` | sunset / predawn / full charge | replaces `input_boolean.victron_solar_grid_charge` |
| house energy meter | SignalController | integrates Cerbo consumption with real dt; calibration subtracts `EvDemand.energy_today_kwh` (when the charger is on AC-out); a day not covered from midnight counts as invalid (0) |
| `array_peak_kw` | not learned yet | `None` -> constant 6.5 kW |

### Tuning constants (SolarTuning, YAML values)

| Value | Meaning |
|---|---|
| 30 W / 3000 W | normal setpoint / balancing grid-charge setpoint |
| 0.83, 0.95 | day_frac (effective production window), inverter efficiency |
| 0.2π–0.8π, 0.05 | trust window for the real-PV peak, min (1+cos θ) for the forecast peak |
| 6.5 kW | array peak cap |
| 1 kWh / 8 kWh, 0.5–3 | k_today used above 1 kWh forecast so far, full weight at 8 kWh, k_today clamp |
| 1.2, 1.2, x1.25, 0.1 kWh | fill margin, clip margin, balancing factor, share denominator floor |
| 0.02, 100 W | share at/below which the full export cap is used, export step (floored) |
| 3 %, 5 %, 95 %, 0.5 h | hold gap, hold_min rounding, hold cap, deficit horizon |
| 98.8 % / 30 min; 99 % / 30 min / 2 h | full detection (crossing; stable path) |
| −2 h, :00/:15/:30/:45, 23:55 | predawn plan, replan slots (sun up), calibration |
| 2 s, 30 min | EvDemand re-plan debounce, budget heartbeat (EV freshness, also at night) |
| 0.9, 1.2 | tariff policy: battery round-trip efficiency, margin on tomorrow's export |
| 30 % | assumed house SoC at sunrise for `surplus_tomorrow_kwh` while the sun is up (night: estimated from the house load until sunrise) |

### Tariff policy (`ev_battery_policy = tariff`)

A grid-charging car (`PROTECT`) may use the house battery when all hold:
`value_per_kwh = import x 0.9 − export > 0`; floor = reserve + house energy until sunrise (% of
capacity, rounded up, max 95); `expected_export_tomorrow = (pv_tomorrow − consumption_tomorrow x
day_h/24) − energy to refill the battery tomorrow >= (SoC − floor) x capacity x 1.2`. Never during a
balancing grid charge. The plan then is `ev_free` with min SoC = floor; the explanation lists all
numbers.

### Notes

- B20: the consumption scale only affects `EnergyBudget.consumption_tomorrow_kwh` (EV's
  tomorrow estimate), not the plan. Actual house energy excludes the EV, the VRM consumption
  forecast may include it, so the scale may be biased low on car days.

## EV module

All EV tuning numbers live in `ev/ev_tuning.py` (`EvTuning`, defined in `ev/domain/tuning.py` so pure
domain code can import it). Values are the YAML constants unless a bug fix says otherwise.

### Install facts (config flow, EV charger / car steps)

| YAML today | Setting | Notes |
|---|---|---|
| `sensor.yard_duosida_mode3_32a_power / _current / _voltage / _status` | `CONF_CHARGER_POWER / _CURRENT / _VOLTAGE / _STATUS` | current and voltage optional; missing or 0 V -> 230 V |
| `switch.yard_duosida_mode3_32a_charging` | `CONF_CHARGER_SWITCH` | the only start/stop write |
| `number.yard_duosida_mode3_32a_max_current` | `CONF_CHARGER_MAX_CURRENT` | its `min` / `max` / `step` give the current range (6 / 32 / 1 fallback) and the `max_amps` slider range |
| `switch.yard_duosida_mode3_32a_plug_and_charge` | `CONF_CHARGER_AUTOSTART` (optional) | set only on a mode / dry-run change |
| 1 phase | `CONF_CHARGER_PHASES` | amps = W / (V x phases) |
| "charger on AC-out" | `CONF_CHARGER_ON_AC_OUT` | yes: EV power is in the Cerbo consumption, headroom clamped to inverter_max - 100 - house |
| `sensor.yard_2019_mx_30_charge_level` | `CONF_CAR_SOC` | readings <= 0 % ignored |
| `binary_sensor.yard_2019_mx_30_plugged_in` | `CONF_CAR_PLUGGED` (optional) | |
| `device_tracker.yard_2019_mx_30_device_tracker` | `CONF_CAR_TRACKER` (optional) | not configured or unavailable = home |
| `button.yard_2019_mx_30_refresh_status` | `CONF_CAR_REFRESH` (optional) | pressed at most every 15 min |
| `0.36` kWh per % | `CONF_CAR_CAPACITY_KWH` | kWh per % = capacity / 100 (36 kWh default) |
| `weather.home` | `CONF_WEATHER_ENTITY` (shared) | evening "next good sun" search |
| `input_text.ev_notify_targets` | `CONF_NOTIFY_TARGETS` (shared NotifyService) | |
| 3900 W headroom cap | `SystemCapabilities.inverter_max_w` (- 100 W) | Cerbo / MultiPlus, `CONF_INVERTER_MAX_W` override; 4000 W fallback |

### User controls (entities; restored; seeded once from the YAML helpers when no restore state)

| Entity key | Default / range | Replaces |
|---|---|---|
| `select.charge_mode` | auto (auto, solar_only, now_grid, now_battery, off) | `input_select.ev_charge_mode` |
| `number.target_soc` | 80 %, 50-100 step 5 | `input_number.ev_target_soc` |
| `number.min_soc` | 25 %, 10-50 step 5 | `input_number.ev_min_soc` |
| `number.max_amps` | 25 A, range from the charger number | `input_number.ev_max_amps` |
| `number.grid_target_soc` | 80 %, 0-100 (written by the 20:00 evening plan) | `input_number.ev_grid_target_soc` |
| `number.current_change_interval` | 3 min, 1-15 | `input_number.ev_current_change_interval` |
| `switch.trip_mode` | off | `input_boolean.ev_trip_mode` |
| `datetime.trip_departure` | none | `input_datetime.ev_trip_departure` |
| `switch.grid_charge_tonight` | off (set 20:00, cleared 08:00) | `input_boolean.ev_grid_charge_tonight` |
| `switch.ev_dry_run` | **ON** (never imported) | `input_boolean.ev_dry_run` |
| `button.car_refresh` | | manual car cloud refresh |

### Learned / stored (storage section `ev_memory`, not settings)

| YAML today | Stored as | Imported once from |
|---|---|---|
| `ev_car_max_amps_low/high` | `amps_low` / `amps_high` (CarCurrentLearner) | `input_number.ev_car_max_amps_low/high` (values <= 3 A = not learned) |
| `ev_usage_history`, `ev_soc_used_today` | `usage_history` (14 d), `used_today_pct` | `input_text.ev_usage_history`, `input_number.ev_soc_used_today` |
| `ev_car_soc`, `ev_soc_reference_energy`, `ev_session_energy` | `last_real_soc` (+ time), lifetime `energy_total_kwh` and its value at the reading | `input_number.ev_car_soc` (+ last_changed), session - reference energy |
| `ev_session_*` | `session` (spans the whole plug-in), `energy_today_kwh` | - |
| `ev_notify_log` | shared NotifyService log | - |

Dropped as helpers: `ev_grid_charging` (now `EvDemand.battery_request`), `ev_controller_status`
(`sensor.ev_status` attribute `reason`), `ev_solar_budget` (X8, display only on the Solar side).

### Algorithm constants (EvTuning)

| Value | Meaning |
|---|---|
| 30 s tick, 2 s debounced early tick | controller loop; early tick on charger / car / control change |
| 5 min | headroom time-weighted mean (start / stop hysteresis) |
| 1600 W / 5 min, 1100 W / 10 min | solar start / stop hysteresis (minutes rounded to 0.1 as the YAML) |
| 6 A min, +3 A ramp, 2 A deadband, drop straight down | current adjuster |
| 2 s | set current, then switch on |
| 3 attempts, 25 s apart, then fault for 30 min | bounded start retries + `charger_fault` notification |
| 21:00-07:00 | Auto night top-up window |
| 80 % split, 0.6 x max default high amps, 1 h buffer | trip planner |
| 300 W | "charging" for EvDemand and battery USE |
| 50 W, 120 s max gap, 10 min unplug grace | session energy (real dt) and session end |
| 180 s, > 3 A, 2.5 A, 0.3 A | car current learner |
| 40 %, 14 d, >= 3 d, 17 %/day, 23:55 | usage tracker |
| 15 min, 10 min after arriving home | car refresh |
| 9-15 h, <= 65 %, >= 5 kWh; 5 kWh good day; 7 d default; min(d, 3) - 0.5; +5 %; 2 kWh; 0.5 kWh; > 94 % for 2 h | notifications |
| 10:00, 20:00, 08:00 | plug-sun reminder, evening plan, grid-tonight reset |
