# HA YAML energy system: behavioural spec for the Python rewrite (SOLAR, EV, CROSS-MODULE)

This spec covers the five automations, the scripts `victron_solar_plan_ev`, `victron_solar_apply` and `ev_notify`, and the template and statistics sensors in both packages. I read the files without changing anything. `plan_ev.yaml` in the same folder is byte-identical to `scripts.yaml` lines 535-805. Nothing outside these automations and scripts references any EV or Victron optimizer entity.

Notation:
- `f(x, d)` means `float(state(x))`, or the default `d` if the entity is unavailable or not a number.
- `int()` truncates toward zero, as Jinja's `| int` does.
- `round(x, n)` is Jinja's normal rounding (round half to even, as Python does).
- `clamp(x, lo, hi) = min(max(x, lo), hi)`.
- Sign conventions as implied by the formulas: grid power > 0 means import. Battery power > 0 means charging, < 0 means discharging.

---

# PART 1 - SOLAR

## 1.0 Entities

**Inputs:**
| Entity | Meaning | Default used |
|---|---|---|
| `sensor.gx_device_dc_battery_charge_2` | House battery SoC % | 0 |
| `sensor.victron_pv_power_15_min_mean` | Statistics mean of `sensor.gx_device_pv_power_2`, max_age 15 min, sampling_size 2000 | 0 |
| `sensor.victron_pv_power_60_min_mean` | Same source, max_age 60 min, sampling_size 6000 | pv_now_kw*1000 |
| `sensor.house_power_without_ev` | Template, see 2.0 | `f(gx_device_consumption_power_l1_2, 500) - ev_power_w` |
| `sensor.house_power_without_ev_60_min_mean` | Statistics mean, 60 min, sampling_size 6000, precision 0 | house_now_kw*1000 |
| `sensor.gx_device_consumption_power_l1_2` | AC consumption, including the EV (charger is on AC-out) | 500 (inside the fallback) |
| `sensor.yard_duosida_mode3_32a_power` | EV charger power W | 0 |
| `sensor.victron_remote_monitoring_estimated_energy_production_today` / `_today_remaining` / `_next_hour` | VRM PV forecast, kWh | 0 |
| `sensor.victron_remote_monitoring_estimated_energy_consumption_today` | VRM consumption forecast | 0 |
| `sensor.smartsolar_mppt_ve_can_250_70_rev2_id_1_yield_today_2` and `sensor.smartsolar_mppt_ve_can_250_70_rev2_yield_today_2` | Yield today of the 2 MPPTs, kWh | 0 each (in the plan) |
| `..._yield_yesterday_2` (both MPPTs) | Used only by calibration | - |
| `sensor.house_energy_without_ev_daily` | utility_meter (daily) over the integration of house_power_without_ev | 0 |
| `sun.sun` | state, `next_setting`, `next_rising` | - |
| `number.gx_device_ac_power_setpoint_2` | Current grid setpoint | 0 (for comparison) |
| `number.gx_device_ess_min_soc_limit_2` | Current ESS min SoC | 0 (for comparison) |

**State and helpers:**
| Helper | Range / type | Stores | Written by |
|---|---|---|---|
| `input_boolean.victron_solar_dry_run` | bool | Apply script only logs | user |
| `input_boolean.victron_solar_export_mode` | bool | Informational: on only in `export` mode | plan, sunset |
| `input_boolean.victron_solar_grid_charge` | bool | Balancing grid charge active | sunset (on), predawn (off), full (off) |
| `input_number.victron_solar_battery_share` | 0-100, step 1 % | round(share*100) | plan (only when sun is up) |
| `input_number.victron_solar_clip_estimate` | 0-30, step 0.1 kWh | min(clip_kwh, 30). Display only, nothing reads it | plan (only when sun is up) |
| `input_number.victron_solar_pv_forecast_scale` | 0.5-3, step 0.01 | 7-day PV scale | calibration |
| `input_number.victron_solar_consumption_forecast_scale` | 0.5-3, step 0.01 | 7-day consumption scale. **Not used by the plan**; only by `sensor.ev_solar_tomorrow` | calibration |
| `input_text.victron_solar_forecast_history` | max 255 chars, JSON | Last 7 entries of `[pv_act, pv_fc, cons_act, cons_fc]`, each rounded to 1 decimal | calibration |
| `input_datetime.victron_last_full_charge` | date + time | Time of the last full charge | full detection |
| `input_number.ev_solar_budget` | 0-10000, step 10 W | export_w if the mode is `ev_solar`, else 0. **Write-only: nothing reads it** | plan |
| `sensor.victron_solar_plan` | trigger-template sensor on event `victron_solar_plan` | state = mode text, attributes = event data plus `updated` = now().isoformat() | plan event |

**Shared constants** (appear in both the automation and the script; keep in sync):
- reserve_soc = 20
- normal_setpoint = 30 W
- balance_days = 5
- grid_charge_setpoint = 3000 W (automation only)
- capacity_kwh = 16
- inverter_max_w = 4000
- array_peak_kw = 6.5
- step_w = 100
- fill_margin = 1.2
- clip_margin = 1.2
- day_frac = 0.83
- hold_gap = 3

## 1.1 Automation `1795200000001`: "Victron solar optimizer EV"

`mode: queued`. No conditions.

**Triggers:**
| id | Trigger |
|---|---|
| `predawn` | sun event sunrise, offset -02:00:00 |
| `replan` | time_pattern minutes `/15` (:00, :15, :30, :45) |
| `tick` | time_pattern minutes `/5` |
| `sunset` | sun event sunset (no offset) |
| `full` | numeric_state `sensor.gx_device_dc_battery_charge_2` above 98.8 for 30 min (fires on crossing only) |
| `calibrate` | time 23:55:00 |

**Variables, evaluated at trigger time:**
- `soc = f(battery_charge, 0)`
- `days_since_full = (today_local - local_date(fromtimestamp(f(victron_last_full_charge.timestamp attr, 0)))).days`. If the helper was never set this gives 1970 and a huge number, so balancing is forced.
- `soc_stable_min = int((now - battery_charge.last_changed).total_seconds() / 60)`, or 0 if the entity does not exist. This is the time since the SoC value last changed.
- `last_full_age_h = round((now_ts - last_full_ts) / 3600, 1)`

**Actions.** A `choose`; the first branch whose condition matches runs:

1. **Full detection**, if `trigger == 'full'` or (`trigger == 'tick'` and `soc >= 99` and `soc_stable_min >= 30` and `last_full_age_h >= 2`):
   - Set `victron_last_full_charge = now`.
   - Logbook (name "Solar optimizer", entity `input_boolean.victron_solar_export_mode`): `"Battery at {soc} % for 30 min: full charge recorded, balancing counter reset"`.
   - If `victron_solar_grid_charge` is on: turn it off, then `apply(setpoint=30, min_soc=20, reason="Balancing grid charge done")`. This writes reserve directly and ignores any EV grid hold (see bug B6).
   - The tick path re-records every 2 h while SoC stays ≥ 99 and unchanged. It catches cases where the numeric_state `for:` was lost, for example after a restart.
2. **predawn:** turn off `victron_solar_grid_charge`, then run the plan with apply=true and wait for it (`action: script.victron_solar_plan_ev`). This ends balancing even if 99 % was never reached.
3. **replan**, only if `sun.sun == above_horizon`: run the plan with apply=true.
4. **sunset:**
   - Turn off `victron_solar_export_mode`.
   - If `days_since_full >= balance_days + 1` (that is ≥ 6) and `soc < 99`:
     - Turn on `victron_solar_grid_charge`.
     - `apply(setpoint=3000, min_soc=20, reason="Balancing: solar attempt failed ({days_since_full} days since full, SOC {soc} %), charging from grid to 99 %")`.
   - Else:
     - `apply(setpoint=30, min_soc = max(20, int(soc - 3)) if ev_grid_charging == on else 20, reason="Sunset, normal ESS")`.
     - Note: there is no upper clamp to 95 here, unlike `hold_grid`.
   - Sunset does **not** call the plan, so `ev_solar_budget` keeps its last daytime value.
   - Balancing then runs all night with setpoint 3000 until one of these happens: the `full` branch ends it, or predawn turns it off.
5. **calibrate (23:55):** see 1.4.

**Differences from the old optimizer `1791447523384`:** the old one calls `script.victron_solar_plan`. Its calibration `cons_act` uses `sensor.victron_house_consumption_daily`, which includes the EV. Its sunset else-branch always uses min_soc 20 (no EV hold). Everything else is identical.

## 1.2 Script `victron_solar_plan_ev`

`mode: queued`, `max: 3`.

**Field:** `apply` (bool, default true). Dry run is handled downstream in the apply script.

**Callers:**
- predawn and replan (the automation waits for completion).
- The EV controller via `script.turn_on` (fire-and-forget, `variables: {apply: true}`).

### Inputs and derived values, in order
```
do_apply    = apply (default true)
soc         = f(gx_device_dc_battery_charge_2, 0)
ev_power_w  = f(yard_duosida_mode3_32a_power, 0)
ev_connected= (duosida_status in ['charging','suspended_evse','suspended_ev']
               or binary_sensor.yard_2019_mx_30_plugged_in == 'on')
              and device_tracker.yard_2019_mx_30_device_tracker == 'home'
ev_solar    = ev_connected and ev_charge_mode in ['Auto','Solar only']
              and f(sensor.ev_car_soc_estimate, 100) < f(input_number.ev_target_soc, 80)
              # NOTE: ignores trip mode (controller uses target 100 in trip)
ev_grid     = input_boolean.ev_grid_charging == 'on'
ev_mode     = state(input_select.ev_charge_mode)
ev_manual   = ev_mode in ['Now - grid + solar + battery','Off']
              and switch.yard_duosida_mode3_32a_charging == 'on'
              and (ev_power_w > 300 or duosida_status == 'charging')
pv_now_kw   = f(victron_pv_power_15_min_mean, 0) / 1000
pv_hour_kw  = f(victron_pv_power_60_min_mean, pv_now_kw*1000) / 1000
house_now_kw  = f(house_power_without_ev, f(gx_consumption_l1, 500) - ev_power_w) / 1000
house_hour_kw = f(house_power_without_ev_60_min_mean, house_now_kw*1000) / 1000
pv_scale    = f(victron_solar_pv_forecast_scale, 1)
fc_today    = f(vrm_production_today, 0)
fc_left     = f(vrm_production_today_remaining, 0)
fc_next_h   = f(vrm_production_next_hour, 0)
pv_today    = f(mppt_id_1_yield_today_2, 0) + f(mppt_yield_today_2, 0)
fc_so_far   = fc_today - fc_left
k_today     = clamp(pv_today / fc_so_far, 0.5, 3) if fc_so_far > 1 else pv_scale
k_weight    = min(fc_so_far / 8, 1)       if fc_so_far > 1 else 0
k           = round(k_weight*k_today + (1-k_weight)*pv_scale, 2)
days_since_full = (as 1.1)
balancing   = days_since_full >= 5
after_sunset= sun == 'below_horizon' and now.hour >= 12
sun_up      = sun == 'above_horizon'
```

### PV sun-curve model
```
set_ts   = timestamp(sun.next_setting)
r        = timestamp(sun.next_rising); rise_ts = r - 86400 if r > set_ts else r
sun_h_left = max((set_ts - now_ts)/3600, 0) if sun_up else 0
win_h    = (set_ts - rise_ts)/3600 * 0.83                 # effective production window, hours
win_start_ts = (rise_ts + set_ts)/2 - win_h*1800          # window centred on solar noon
theta_now = clamp(pi*(now_ts - win_start_ts)/(win_h*3600), 0, pi)
fc_left_k = fc_left * k
rest      = 1 + cos(theta_now)
peak_fc_kw = pi*fc_left_k/(win_h*rest) if win_h > 0 and rest > 0.05 else 0
peak_pv_kw = pv_now_kw / sin(theta_now) if 0.2*pi < theta_now < 0.8*pi else 0
peak_kw    = min(max(peak_fc_kw, peak_pv_kw), 6.5)
peak_src   = 'real PV' if peak_pv_kw > peak_fc_kw else 'forecast'
pv_left    = max(fc_left_k, peak_kw*win_h/pi*(1 + cos(theta_now)))      # kWh remaining
clip_kw    = 4000/1000/0.95                                              # = 4.2105 kW DC
if peak_kw > clip_kw:
    t0 = asin(clip_kw/peak_kw); a = max(theta_now, t0); b = pi - t0
    model = win_h/pi*(peak_kw*(cos(a)-cos(b)) - clip_kw*(b-a)) if a < b else 0
else: model = 0
clip_kwh = round(max(model, (pv_now_kw - clip_kw)*0.5), 2)               # may be negative if model=0
```
Daytime night-side note: when the sun is down, `next_setting` is the coming sunset. `rise_ts` is then corrected by -86400 only if next_rising > set_ts, which works out correctly at night too.

### Battery share and export
```
house_dc_kw  = house_hour_kw / 0.95
surplus_left = pv_left - house_dc_kw * sun_h_left
battery_goal = 100 if (balancing or not ev_solar) else f(input_number.ev_house_battery_reserve, 60)
room_kwh     = max(0, (battery_goal - soc)/100*16)
clip_room    = min(room_kwh, clip_kwh*1.2)
margin       = 1.2 * (1.25 if balancing else 1)            # 1.2 or 1.5
share        = round(clamp((room_kwh - clip_room)*margin / max(surplus_left - clip_kwh, 0.1), 0, 1), 2)
pv_next_kw   = fc_next_h * k
p_ref_kw     = (pv_hour_kw + pv_next_kw)/2
export_cap_kw= max(min(4.0 - house_now_kw, pv_now_kw*0.95 - house_now_kw), 0)
export_kw    = export_cap_kw if share <= 0.02
               else max(min((1-share)*(p_ref_kw - house_dc_kw)*0.95, export_cap_kw), 0)
export_w     = int(int(export_kw*1000/100)*100)            # floor to 100 W steps (truncation)
go           = sun_up and export_w >= 100
```

### Min-SoC holds
```
deficit_kw = max(house_now_kw + export_w/1000 - pv_now_kw*0.95, 0)
hold_min   = int(clamp(int(max(soc - (3 + deficit_kw*0.5/16*100), 0)/5)*5, 20, 95))   # floor to 5 %
house_def  = max(house_now_kw - pv_now_kw*0.95, 0)
hold_ev    = clamp(int(soc - 3 - house_def*0.5/16*100), 20, 95)                      # 1 % resolution, not 5
hold_grid  = clamp(int(soc - 3), 20, 95)
```
`deficit_kw*0.5/16*100` is the % of battery needed to cover the deficit for 30 min.

### plan_mode, in priority order
```
if victron_solar_grid_charge == on: 'balancing'
elif ev_grid:                       'ev_grid'
elif ev_manual:                     'ev_free'
elif after_sunset or not sun_up:    'night'
elif ev_solar:                      'ev_solar'
elif go:                            'export'
else:                               'normal'
# 'ev_hold' is referenced in the outputs but NEVER produced (dead branch)
```

### Sequence
1. **Fire event `victron_solar_plan`**, always (even with apply=false). Fields:
   - `mode` text, chosen in this order:
     - balancing: "Grid balancing charge"
     - ev_grid: "EV charging from grid, battery held"
     - ev_hold: "Car charging (optimizer off), battery held"
     - ev_free: "Car charging (Off|Now + battery), battery may help". Shows "Off" if ev_mode == 'Off'.
     - **after_sunset** (this text test, not plan_mode): "Sun has set"
     - ev_solar: "EV solar ~{export_w} W"
     - export: "Export {export_w} W"
     - else: "Normal ESS". This includes pre-dawn night: plan_mode is `night` but the text says "Normal ESS".
   - `applied = do_apply and plan_mode != 'balancing'`
   - `dry_run = victron_solar_dry_run == on`
   - `export_w`: the value if the mode is export, else 0
   - `battery_share = round(share*100)`
   - `hold_min_soc`: hold_ev for ev_solar; hold_grid for ev_grid or ev_hold; hold_min for export; else 20
   - `soc = round(soc)`
   - `room_kwh` (1 decimal)
   - `pv_last_hour_kw`, `pv_next_hour_kw`, `pv_reference_kw`, `house_last_hour_kw` (2 decimals each)
   - `forecast_factor = k`
   - `pv_left_kwh`, `surplus_left_kwh` (1 decimal)
   - `above_limit_kwh = clip_kwh`
   - `peak_kw` (1 decimal), `peak_source`
   - `days_since_full`, `balancing`
2. **Stop** unless `do_apply and plan_mode != 'balancing'`.
3. **ev_solar_budget:** if `f(ev_solar_budget, -1) != (export_w if ev_solar else 0)`, set it.
4. **If sun_up:**
   - Set `victron_solar_clip_estimate = min(clip_kwh, 30)` if changed. A negative clip_kwh is clamped by the helper's min 0.
   - Set `victron_solar_battery_share = round(share*100)` if changed.
5. **Writes per mode:**

| plan_mode | export_mode bool | setpoint | min_soc | reason text |
|---|---|---|---|---|
| ev_grid | off | 30 | hold_grid | "EV charging from the grid: house battery held at {hold_grid} %" |
| ev_hold (dead) | off | 30 | hold_grid | "Car charging, EV optimizer off (grid + solar): house battery held at {hold_grid} %" |
| ev_free | off | 30 | 20 | "Car charging ({ev_mode}): no export, house battery may help" |
| night | off | 30 | 20 | "Plan - sun down, normal ESS" |
| ev_solar | off | 30 | hold_ev | "Plan: EV solar - surplus to the car instead of export (~{export_w} W), house battery aims for {int(battery_goal)} % (share {share%} %, room {room:.1f} kWh)" |
| export | **on** | **-export_w** | hold_min | "Plan: export {export_w} W (PV ~{p_ref:.1f} kW, house {house_hour:.1f} kW, battery share {share%} %, room {room:.1f} kWh)" |
| normal (default) | off | 30 | 20 | "Plan: normal ESS (battery share {share%} %, room {room:.1f} kWh, surplus left {surplus:.1f} kWh)" |

**Differences from the old `victron_solar_plan`:**
- House load: the old one uses `victron_house_power_60_min_mean` (includes the EV), and `house_now` is the raw consumption.
- `room_kwh` is always (100 - soc).
- The old one has no EV modes.
- The old one is `mode: single`.
- The old one does not apply after sunset or while grid_charge is on. The new one does apply `night` (normal/20) after sunset.

## 1.3 Script `victron_solar_apply(setpoint, min_soc, reason)`

`mode: queued`.

1. Continue only if `f(ac_power_setpoint_2, 0) != float(setpoint)` or `f(ess_min_soc_limit_2, 0) != float(min_soc)`. This is the "only write when changed" guard.
2. Logbook (name "Solar optimizer", entity export_mode): `"{'DRY RUN - ' if victron dry run}{reason}: setpoint {setpoint} W, min SOC {min_soc} %"`.
3. Stop if `victron_solar_dry_run` is on. In dry run the values never converge, so the logbook entry repeats on every call.
4. Write `number.gx_device_ac_power_setpoint_2` if it differs, then write `number.gx_device_ess_min_soc_limit_2` if it differs.

Dry run covers only these two writes. The `export_mode` boolean, `ev_solar_budget`, `battery_share` and `clip_estimate` are still written in dry run.

## 1.4 Calibration (23:55 daily, `calibrate` branch)

```
pv_act: for each MPPT base in [..._id_1, ...(no suffix)]:
   td = state(base+'_yield_today_2'); y = entity base+'_yield_yesterday_2'
   if is_number(td) and float(td) < 0.1 and y exists and is_number(y.state)
      and local_date(y.last_changed) == today and local_hour(y.last_changed) >= 12:
        t += float(y.state)            # MPPT already rolled its day over (~21:20) -> today's yield is now "yesterday"
   elif is_number(td): t += float(td)
   else: ok = False
 pv_act = round(t, 2) if ok else 0
pv_fc   = f(vrm_production_today, 0)
cons_act= f(house_energy_without_ev_daily, 0) if last_reset attr exists and local HH:MM(last_reset) == '00:00' else 0
cons_fc = f(vrm_consumption_today, 0)
hist    = (json(history) if text startswith '[' else []) + [[round(pv_act,1), round(pv_fc,1), round(cons_act,1), round(cons_fc,1)]]  -> keep last 7
new_pv_scale  = round(clamp(sum(h0)/sum(h1), 0.5, 3), 2) over h with h0 > 0 and h1 > 1; if none -> keep current scale (default 1)
new_cons_scale= same with h2 > 0 and h3 > 1
```
Writes: history JSON, both scales (always, no change guard), and a logbook entry:

`"Forecast calibration: today PV {pv_act:.1f} kWh vs VRM {pv_fc:.1f}, house {cons_act:.1f} kWh vs VRM {cons_fc:.1f} -> 7-day scales PV x{pv}, consumption x{cons}"`

`cons_act = 0` (meter not reset at 00:00, for example after a restart) and `pv_act = 0` (an MPPT unavailable) are recorded as 0, and the scale calculation skips them.

## 1.5 Solar statistics and utility meters (`victron_pkg.yaml`)
- `victron_pv_power_15_min_mean` and `_60_min_mean`: see 1.0.
- `victron_house_power_60_min_mean` and `victron_house_consumption_energy` (integration, left method, kWh, round 3) with the `victron_house_consumption_daily` utility meter. These are used only by the old optimizer.

---

# PART 2 - EV

## 2.0 Helpers and template sensors (`package.yaml`)

`input_select.ev_charge_mode` options: `Auto`, `Solar only`, `Now - grid + solar`, `Now - grid + solar + battery`, `Off`.

**Input numbers:**
| Helper | min / max / step | Meaning, default used in code |
|---|---|---|
| ev_target_soc | 50 / 100 / 5 % | daily target (80) |
| ev_min_soc | 10 / 50 / 5 % | (25) |
| ev_max_amps | 6 / 32 / 1 A | (25) |
| ev_car_max_amps_low | 3 / 32 / 0.1 A | learned, SoC < 80 (default max_a) |
| ev_car_max_amps_high | 3 / 32 / 0.1 A | learned, SoC ≥ 80 (default max_a*0.6) |
| ev_current_change_interval | 1 / 15 / 1 min | (3) |
| ev_house_battery_reserve | 30 / 100 / 5 % | house battery goal while the car takes solar (60) |
| ev_car_soc | 0 / 100 / 1 % | last real Mazda SoC |
| ev_soc_reference_energy | 0 / 200 / 0.001 kWh | session energy at the last real SoC reading |
| ev_session_energy, ev_session_solar_energy, ev_session_grid_energy | 0 / 200 / 0.001 kWh | session counters |
| ev_soc_used_today | 0 / 300 / 0.1 % | |
| ev_grid_target_soc | 0 / 100 / 1 % | night top-up target (0) |
| ev_solar_budget | 0 / 10000 / 10 W | written by the plan |

**Other helpers:**
- Input booleans: `ev_dry_run`, `ev_trip_mode`, `ev_grid_charge_tonight`, `ev_grid_charging`.
- `input_datetime.ev_trip_departure` (date + time).
- Input texts, max 255 each:
  - `ev_notify_targets`: CSV of notify service names.
  - `ev_usage_history`: JSON list of up to 14 floats.
  - `ev_notify_log`: JSON dict tag → ISO date.
  - `ev_controller_status`.

**Template sensors:**
- `sensor.house_power_without_ev = round(max(c - f(duosida_power, 0), 0))` if `c = gx_consumption_l1` is numeric, else `None`.
- `sensor.ev_daily_use = round(mean(hist), 1)` if `len(hist) >= 3`, else 17. Unit is % per day. Zero days count.
- `sensor.ev_car_soc_estimate = round(min(f(ev_car_soc, 0) + max(f(session, 0) - f(ref, 0), 0)/0.36, 100))`
- `sensor.ev_days_left = round(max(f(soc_est, 0) - f(ev_min_soc, 25), 0) / max(f(ev_daily_use, 17), 1), 1)`
- `sensor.ev_solar_headroom` (W):
  ```
  ev=f(duosida_power,0); grid=f(gx_grid_power_l1_2,0); bat=f(gx_dc_battery_power_2,0); pv=f(gx_pv_power_2,0)
  house=f(house_power_without_ev,500); share=f(victron_solar_battery_share,100)/100
  bat_target = share*max(pv*0.95 - house, 0)
  h = ev - grid + bat - bat_target
  headroom = round(clamp(h, 0, 3900 - house))       # min(h, 3900-house) then max 0
  ```
- `sensor.ev_solar_headroom_5_min_mean`: statistics mean, max_age 5 min, sampling_size 1000, `keep_last_sample: true`, precision 0.
- `sensor.ev_solar_today` (kWh):
  ```
  left = plan attr pv_left_kwh (0 if no plan sensor)
  sun_h = max((next_setting_ts - now)/3600, 0) if sun up else 0
  house = f(house_power_without_ev_60_min_mean, 600)/1000
  need = max(f(ev_house_battery_reserve,60) - f(battery_charge,0), 0)/100*16
  value = round(max(left - house/0.95*sun_h - need, 0), 1) if sun_h > 0 else 0
  ```
- `sensor.ev_solar_tomorrow` (kWh):
  ```
  pv = f(vrm_production_tomorrow,0)*f(pv_scale,1); cons = f(vrm_consumption_tomorrow,0)*f(cons_scale,1)
  r=next_rising_ts; s=next_setting_ts; day_h = ((s-r) if s>r else (s+86400-r))/3600
  need = max(f(ev_house_battery_reserve,60) - 30, 0)/100*16       # assumes house battery at 30 % at sunrise
  value = round(max(pv - cons*day_h/24 - need, 0), 1)
  ```
- `house_energy_without_ev`: integration, left method, kWh, round 3, `max_sub_interval` 5 min. Feeds the `house_energy_without_ev_daily` utility meter (daily).

## 2.1 Automation `1795200000002`: EV charger controller

`mode: queued`, `max: 3`, `max_exceeded: silent`. No conditions.

**Triggers:**
| id | Trigger |
|---|---|
| `tick` | time_pattern seconds `/30` |
| `change` | state of `input_select.ev_charge_mode`, `input_boolean.ev_trip_mode`, `input_boolean.ev_grid_charge_tonight`, `input_boolean.ev_dry_run`, `input_number.ev_target_soc` (any change, including attributes) |
| `session_start` | `switch.yard_duosida_mode3_32a_charging` off → on |
| `session_stop` | same switch on → off |
| `ev_status` | any state change of `sensor.yard_duosida_mode3_32a_status` |

### Variables
```
dry      = ev_dry_run == on
mode_sel = state(ev_charge_mode)
status   = state(duosida_status)
connected= (status in ['charging','suspended_evse','suspended_ev'] or mx30_plugged_in == on) and mx30_tracker == 'home'
running  = duosida_charging_switch == on
run_min  = round((now - switch.last_changed).minutes, 1)       # 0 if entity missing; time in CURRENT switch state
ev_w     = f(duosida_power, 0); grid_w = f(gx_grid_power_l1_2, 0); bat_w = f(gx_dc_battery_power_2, 0)
volt     = max(f(duosida_voltage, 230), 200)
amps_now = int(state(number.duosida_max_current), default 0)
amps_age_min = round((now - number.max_current.last_changed).minutes, 1)   # 99 if missing
max_a    = int(state(ev_max_amps), default 25)
soc_est  = f(ev_car_soc_estimate, 0)
departure_ts = f(ev_trip_departure.timestamp, 0)
trip     = ev_trip_mode == on and departure_ts > now_ts
target   = 100 if trip else f(ev_target_soc, 80)
need_kwh = max(target - soc_est, 0)*0.36            # computed, unused
trip_start_ts:
   lo   = max(min(80, target) - soc_est, 0)*0.36
   hi   = max(target - max(soc_est, 80), 0)*0.36
   a_lo = min(max_a, f(ev_car_max_amps_low, max_a))
   a_hi = min(max_a, f(ev_car_max_amps_high, max_a*0.6))
   trip_start_ts = departure_ts - (lo/(a_lo*volt/1000) + hi/(a_hi*volt/1000))*3600 - 3600   # done 1 h before departure
night    = now.hour >= 21 or now.hour < 7
grid_reason (string, '' = none), first match wins:
   mode_sel startswith 'Now'          -> "Now mode" + (", house battery may help" if 'battery' in mode_sel)
   trip and now_ts >= trip_start_ts   -> "trip at {departure state[11:16]}"   (HH:MM; applies in Auto AND Solar only)
   mode_sel == 'Auto' and ev_grid_charge_tonight == on and night and soc_est < f(ev_grid_target_soc, 0)
                                      -> "night top-up to {int(ev_grid_target_soc)} %"
solar_ok = mode_sel in ['Auto','Solar only'] and sun == 'above_horizon'
head  = f(ev_solar_headroom, 0); head5 = f(ev_solar_headroom_5_min_mean, 0)
```

### Decision tree, in priority order
```
if mode_sel startswith 'Off':      'off'
elif not connected:                'unplugged'
elif soc_est >= target:            'stop' if running else 'full'
elif grid_reason:                  'grid_adjust' if running else 'grid_start'
elif solar_ok:
    if running:                    'stop' if head5 < 1100 and run_min >= 10 else 'solar_adjust'
    elif head5 >= 1600 and run_min >= 5: 'solar_start'     # run_min = minutes since the switch turned off
    else:                          'wait_sun'
else:                              'stop' if running else 'wait'
```

### Current target
```
grid_start/grid_adjust: max_a
solar_start:  clamp(int(head5/volt), 6, max_a)
solar_adjust: want = clamp(int(head/volt), 6, max_a)            # instantaneous headroom, not 5-min mean
              if want >= amps_now + 2:  min(want, amps_now + 3)  # ramp up max +3 A per change
              elif want <= amps_now - 2: want                     # drop straight down
              else: amps_now                                      # ±1 A deadband
otherwise: amps_now
amps_change = int(amps_target) != amps_now and int(amps_target) >= 6
              and (decision in ['grid_start','solar_start'] or amps_age_min >= f(ev_current_change_interval, 3))
want_grid_hold = decision in ['grid_start','grid_adjust'] and mode_sel != 'Now - grid + solar + battery'
```

### status_text
```
stop_why = f"target {int(target)} % reached" if soc_est >= target
           else ('not enough sun' if solar_ok else 'no sun, no grid charge planned')
```

| decision | text |
|---|---|
| off | "Off - HA leaves the charger alone (Plug & Charge on, no messages)" |
| unplugged | "Car not plugged in" |
| full | "At target {int target} %" |
| stop | "Stop - {stop_why}" |
| grid_start | "Start grid charge at {amps_target} A - {grid_reason}" |
| grid_adjust | "Grid charging {amps_target} A - {grid_reason}" |
| solar_start | "Start solar charge at {amps_target} A" |
| solar_adjust | "Solar charging {amps_target} A" |
| wait_sun | "Waiting for solar surplus" |
| wait | "Waiting - no sun, no grid charge planned" |

The prefix "DRY RUN - " is added if `dry` and the decision is one of stop, grid_start, grid_adjust, solar_start, solar_adjust.

### Actions, in order
1. **session_start:** set `ev_session_energy`, `ev_session_solar_energy`, `ev_session_grid_energy` and `ev_soc_reference_energy` to 0.
2. **tick with `ev_w > 50`:** integrate over a fixed 30 s:
   - `session += ev_w*30/3.6e6`
   - `solar += max(ev_w - max(grid_w, 0) - max(-bat_w, 0), 0)*30/3.6e6`. Battery discharge does not count as solar.
   - `grid += min(ev_w, max(grid_w, 0))*30/3.6e6`
   - Each value is rounded to 3 decimals.
   - This runs in dry run and in Off mode too.
3. **Status:** if `input_text.ev_controller_status != status_text[:255]`:
   - Set it.
   - Logbook (name "EV charger", entity `input_select.ev_charge_mode`): `"{status_text} (car ~{int soc_est} %, surplus {int head5} W)"`.
4. **Plan call:** if `trigger in [session_start, session_stop, ev_status, change]` and (`mode_sel in ['Now - grid + solar + battery', 'Off']` or `trigger == 'change'`):
   - Call `script.turn_on victron_solar_plan_ev {apply: true}` (fire-and-forget).
5. **Stop here if `dry`.**
6. **Plug & Charge:** if `trigger == change` and the trigger entity is `ev_charge_mode` or `ev_dry_run`, and the P&C switch state != desired:
   - Desired is on if `mode_sel` starts with 'Now' or 'Off', else off.
   - Call `switch.turn_on` or `switch.turn_off` on `switch.yard_duosida_mode3_32a_plug_and_charge`.
7. **Off reset:** if the same change condition holds and `mode_sel` starts with 'Off' and `amps_now != max_a`: set `number.yard_duosida_mode3_32a_max_current = max_a`.
8. **Grid hold flag:** if `(ev_grid_charging == on) != want_grid_hold`:
   - Set `input_boolean.ev_grid_charging` to want_grid_hold.
   - Call `script.turn_on` plan with apply=true.
9. **Stop here if `mode_sel` starts with 'Off'.**
10. **Act on the decision:**
    - `stop`: turn off the charging switch, then call the plan.
    - `grid_start` or `solar_start`:
      - If `amps_change`: set max_current to amps_target, then **delay 2 s**.
      - Turn on the charging switch.
      - Call the plan.
      - This repeats every 30 s while the switch stays off.
    - `grid_adjust` or `solar_adjust`: if `amps_change`, set max_current to amps_target.
    - full, unplugged, wait, wait_sun: nothing. An unplugged car with the switch on is not switched off.

## 2.2 Automation `1795200000003`: EV usage tracker

`mode: queued`.

**Triggers:**
- `soc`: any change of `sensor.yard_2019_mx_30_charge_level`.
- `day`: 23:55:00.
- `refresh`: any change of `sensor.yard_duosida_mode3_32a_status`, or the tracker → `home` held for 10 min.

**Branches:**
- **soc**, if the new state is numeric and > 0. The 0 % Mazda reports after every charge stop is ignored, and so are unavailable and unknown.
  ```
  new = float; old = f(ev_car_soc, 0)
  if 0 < old - new < 40: ev_soc_used_today = round(used + old - new, 1)     # drops ≥ 40 treated as glitch (not counted, but still stored)
  ev_car_soc = new
  ev_soc_reference_energy = f(ev_session_energy, 0)
  ```
- **refresh**, if mode != 'Off' and tracker == home and plugged_in != on and `(now - as_datetime(state(button.yard_2019_mx_30_refresh_status), default now-1h)).seconds > 900`:
  - Press `button.yard_2019_mx_30_refresh_status`.
  - The button's state is its last-pressed time, which gives a 15-min rate limit.
- **day:**
  - `ev_usage_history = (json if it starts with '[' else []) + [round(f(ev_soc_used_today, 0), 1)]`, keep the last 14.
  - Set `ev_soc_used_today = 0`.

## 2.3 Automation `1795200000004`: EV notifications

`mode: queued`.

**Triggers:**
| id | Trigger |
|---|---|
| `arrive` | tracker → home (no `for`) |
| `morning` | 10:00 |
| `evening` | 20:00 |
| `plugged` | `binary_sensor.yard_2019_mx_30_plugged_in` → on for 1 min |
| `session_end` | charging switch on → off for 2 min |
| `full_idle` | numeric_state soc_est above 94 for 2 h |
| `reset` | 08:00 |

**Condition:** `trigger == reset` or `mode != 'Off'`.

**Variables:**
- `soc = int(f(soc_est, 0))`
- `target = int(ev_target_soc, 80)`, `min_soc = int(ev_min_soc, 25)`
- `daily = max(f(ev_daily_use, 17), 1)`, `days_left = f(ev_days_left, 0)`
- `today_kwh = f(ev_solar_today, 0)`, `tomorrow_kwh = f(ev_solar_tomorrow, 0)`
- `solar_mode = mode in [Auto, Solar only]`
- `connected`: same as in the controller
- `trip`: same as in the controller

**Branches** (choose, first match):
1. **arrive or morning**, if `solar_mode` and not connected and `9 <= hour < 15` and `soc <= 65` and `today_kwh >= 5` and sun is up.
   - `ev_notify(tag='plug_sun', title='☀️ Plug in the MX-30', message="About {int(round(today_kwh))} kWh of solar for the car until sunset. Car {soc} % → about {int(min(soc + today_kwh/0.36, target))} %.")`
2. **evening (20:00):** call `weather.get_forecasts` (weather.home, daily) into `fc`.
   ```
   good_tomorrow = tomorrow_kwh >= 5
   days_to_sun = 1 if good_tomorrow else first offset d>=2 (local date diff) with condition in ['sunny','partlycloudy'], default 7
                 # forecast day 1 (tomorrow) is never taken from the weather; only tomorrow_kwh
   sun_day  = 'tomorrow' if d==1 else ('in a week or more' if d>=7 else weekday name (%A) of now+d days)
   soc_at_sun = soc - daily*(days_to_sun - 0.5)
   need_grid  = soc_at_sun < min_soc
   grid_target = min(int(ceil(max(min_soc + daily*(min(days_to_sun,3) - 0.5) + 5, soc + 5))), target)
   grid_kwh = round(max(grid_target - soc, 0)*0.36, 1)
   ```
   Sub-choose:
   - **a.** `need_grid` and (mode == Auto or mode starts with Now):
     - Set `ev_grid_target_soc = grid_target`.
     - Turn on `ev_grid_charge_tonight`.
     - Notify tag `evening`, title "🔌 MX-30 needs a top-up tonight", message: `"Car {soc} %, about {days_left:.1f} days of driving left, next good sun {sun_day}. {'Plugged in: it' if connected else 'Plug in tonight: it'} charges from the grid after 21:00 up to {grid_target} % (~{grid_kwh} kWh); the sun does the rest."`
   - **b.** `need_grid` (Solar only mode):
     - Notify tag `evening`, title "🔋 MX-30 running low", message: `"Car {soc} %, about {days_left:.1f} days left and no good sun until {sun_day}. EV optimizer mode is {mode_sel}, so it won't use the grid: switch to Auto or Now to top up tonight."`
     - Does not turn off `ev_grid_charge_tonight`.
   - **c.** `good_tomorrow` and `soc <= 65` and not connected:
     - Turn off tonight.
     - Notify tag `evening`, title "☀️ Sunny tomorrow", message: `"About {int(round(tomorrow_kwh))} kWh of solar for the car tomorrow. Car {soc} %: no need to plug in tonight, plug in when you're home around midday."`
   - **default:** turn off `ev_grid_charge_tonight`.
3. **plugged**, if connected and `solar_mode` and `soc < target` and not trip and `ev_grid_charge_tonight == off`:
   - Tag `plugged`, title "🔌 MX-30 plugged in".
   - Message, if sun is up and `today_kwh >= 2`: `"Charging on solar: about {int(round(today_kwh))} kWh for the car today, car {soc} % → about {int(min(soc+today_kwh/0.36, target))} %."`
   - Otherwise: `"Waiting for sun" + (": tomorrow about {int(round(tomorrow_kwh))} kWh for the car" if tomorrow_kwh >= 2 else ", little sun tomorrow") + ". About {days_left:.1f} days of driving left. Set EV optimizer mode to Now to charge right away."`
4. **session_end**, if `f(ev_session_energy) >= 0.5`:
   - Tag `session`, `once_per_day=false`, title "✅ MX-30 charging done".
   - Message: `"Car about {soc} % · {e:.1f} kWh · {int(round(s/e*100)) if e>0 else 0} % from solar."`
5. **full_idle**, if not trip:
   - Tag `full_idle`, title "🔋 MX-30 at {soc} %".
   - Message: `"The car has been at {soc} % for 2 hours. That's fine right before a trip; for everyday use {target} % is easier on the battery."`
6. **reset (08:00):** turn off `ev_grid_charge_tonight`.

## 2.4 Script `ev_notify(tag, title, message, once_per_day=true, urgent=false)`

`mode: queued`.

```
today = local date ISO; log = json(ev_notify_log) if startswith '{' else {}
targets = ev_notify_targets.replace(' ','').split(',') filtered by regex ^[a-z0-9_]+$
quiet = hour >= 22 or hour < 8
proceed iff len(targets) > 0 and (urgent or not quiet) and not (once_per_day and log.get(tag) == today)
for t in targets: notify.<t>(title, message, data={tag: 'ev_'+tag, group: 'ev'})  continue_on_error
ev_notify_log = json({k:v for k,v in log if v == today} | {tag: today})   # written even if once_per_day false
```
Messages suppressed in quiet hours are dropped, not queued. No caller passes `urgent`.

## 2.5 Automation `1795200000006`: EV car current learner

`mode: single`.

- **Trigger:** time_pattern minutes `/1`.
- **Conditions:**
  - The charging switch is on.
  - `(now - number.max_current.last_changed) >= 180 s`.
  - `f(duosida_current, 0) > 3`.

```
cur = f(duosida_current,0); lim = f(number.max_current,0); soc = f(soc_est,0)
ent = ev_car_max_amps_high if soc >= 80 else ev_car_max_amps_low
old = f(ent, 0)
new = cur if cur < lim - 2.5 else max(old, cur)      # car-limited -> store actual (may go down); else only ratchet up
if abs(new - old) >= 0.3: set ent = round(new, 1)
```

---

# PART 3 - CROSS-MODULE

| # | Direction | Data | Timing / trigger | Proposed contract |
|---|---|---|---|---|
| X1 | EV → Solar | `input_boolean.ev_grid_charging` (= want_grid_hold: grid_start/grid_adjust and mode ≠ "Now…+battery") | Controller flips it on any tick or event when it changes, then calls the plan immediately. The plan gives it 2nd priority (`ev_grid`): setpoint 30, min_soc = clamp(int(soc-3), 20, 95). The sunset handler also reads it: min_soc = max(20, int(soc-3)). | BatteryPermission(hold=True, floor=soc-3) |
| X2 | EV → Solar | EV connected, mode Auto/Solar only, soc_est < ev_target_soc → `ev_solar` | Read on every plan run. Plan mode `ev_solar` (5th priority, sun up only): no export (setpoint 30), min_soc = hold_ev, battery_goal = ev_house_battery_reserve unless balancing | EvDemand(wants_solar=True, target, soc) |
| X3 | EV → Solar | `ev_manual`: mode Now+battery or Off, switch on, and (power > 300 W or status charging) → `ev_free` | Plan 3rd priority: setpoint 30, min_soc 20 (battery may feed the car) | EvDemand(manual_charging=True, battery_allowed=True) |
| X4 | EV → Solar | EV power subtracted from house load (`house_power_without_ev`, its 60-min mean, fallback consumption - ev_power) | Each plan run | EvDemand.power_w / house_ex_ev |
| X5 | EV → Solar | `house_energy_without_ev_daily` used as cons_act | Calibration at 23:55 | - |
| X6 | Solar → EV | `input_number.victron_solar_battery_share` (written only when the sun is up, only if changed) | Each plan run → `sensor.ev_solar_headroom` → 5-min mean → controller every 30 s | EnergyBudget.battery_share |
| X7 | Solar → EV | `sensor.victron_solar_plan.pv_left_kwh` → `sensor.ev_solar_today` → notifications (plug_sun, plugged) | Each plan run | EnergyBudget.pv_left_kwh |
| X8 | Solar → EV | `input_number.ev_solar_budget` (= export_w in ev_solar mode, else 0) | Each applied plan run. **Nothing reads it**; the controller uses headroom instead | EnergyBudget.ev_solar_w (candidate) |
| X9 | Solar → EV | `victron_solar_pv_forecast_scale` and `consumption_forecast_scale` → `sensor.ev_solar_tomorrow` → 20:00 grid-tonight decision and plugged message | Nightly 23:55 | EnergyBudget.tomorrow_kwh |
| X10 | Shared setting | `input_number.ev_house_battery_reserve` | Plan battery_goal (when ev_solar and not balancing). ev_solar_today needs max(reserve - house SoC, 0)*0.16 kWh; ev_solar_tomorrow needs max(reserve - 30, 0)*0.16 kWh | config |
| X11 | Shared input | House battery SoC (`gx_device_dc_battery_charge_2`) | ev_solar_today | - |
| X12 | EV → Solar trigger | Controller calls `script.turn_on victron_solar_plan_ev` (async) on: (a) any `change` trigger; (b) session_start, session_stop or ev_status when mode is Now+battery or Off; (c) every ev_grid_charging flip; (d) every `stop` decision; (e) every grid_start or solar_start decision (repeats every 30 s until the switch reports on). Dry run: (a) and (b) still fire, (c)-(e) do not. | Plan queue max 3; extra calls are dropped with a warning (no max_exceeded: silent on the script) | event bus |
| X13 | Solar → EV (implicit) | Sun state: controller `solar_ok`, plan `sun_up` | - | - |
| X14 | Solar automation → EV | Sunset with ev_grid on keeps the hold. The `full` branch ending a balancing charge writes 20 % regardless of the EV hold | sunset, full | - |

Headroom physics: the charger is on the MultiPlus AC-out, so the inverter AC cap applies. The YAML uses 3900 W in the headroom sensor and 4000 W in the plan.

---

# Hardcoded constants

| Value | Meaning | Where |
|---|---|---|
| 20 % | reserve_soc / ESS min SoC floor | automation and plan |
| 30 W | normal grid setpoint (slight import) | automation and plan |
| 3000 W | balancing grid-charge setpoint | sunset |
| 5 days | balance_days: plan balancing (goal 100 %, margin ×1.25) at ≥ 5; sunset grid charge at ≥ 6 and SoC < 99 | |
| 98.8 % / 30 min, 99 % / 30 min stable / 2 h | full detection | automation |
| -2 h from sunrise | predawn plan | |
| 15 min, 5 min | replan, tick | |
| 23:55 | calibration, EV day roll | |
| 7 entries, clamp [0.5, 3], 2 decimals, h[1] > 1 / h[3] > 1 | forecast scales | calibration |
| 0.1 kWh, hour ≥ 12 | MPPT reset detection | calibration |
| 16 kWh | house battery capacity | plan, ev_solar_today/tomorrow (written as `16`) |
| 4000 W, /0.95 → 4.21 kW | inverter max and clip threshold (DC) | plan |
| 3900 W | AC-out cap for EV headroom | headroom sensor |
| 6.5 kW | array peak cap | plan |
| 0.83 | day_frac | plan |
| 100 W | export step | plan |
| 1.2, 1.2, ×1.25 | fill_margin, clip_margin, balancing multiplier | plan |
| 3 %, 5 % rounding, 95 % cap, 0.5 h | hold_gap, hold_min rounding, hold cap, deficit horizon | plan |
| 0.95 | inverter efficiency (PV DC → AC, house AC → DC) | everywhere |
| 0.2π-0.8π | trust window for real PV peak | plan |
| 0.05 | min (1+cos θ) for the forecast peak | plan |
| 8 kWh | k_weight full weight at 8 kWh of forecast so far; needs fc_so_far > 1 | plan |
| 0.5 / 3 | k_today clamp | plan |
| 0.36 kWh per % | car energy at the wall per 1 % SoC | estimate, trip, notifications |
| 6 A min, max_a (25 default), +3 A max ramp, ±2 A deadband | charging current | controller |
| 1600 W / 5 min | solar start threshold / min time switch off | controller |
| 1100 W / 10 min | solar stop threshold / min run | controller |
| 30 s | tick and energy integration dt | controller |
| 50 W | min EV power to integrate | controller |
| 2 s | delay between set current and switch on | controller |
| 3 min | default current change interval | controller |
| 200 V floor, 230 V default | voltage | controller |
| 21:00-07:00 | night grid window | controller |
| 80 % split, 0.6×max_a default high amps, 1 h before departure | trip planner | controller, learner |
| 300 W | ev_manual power threshold | plan |
| 40 % | max credible SoC drop per reading | usage tracker |
| 14 days, ≥ 3 entries, 17 %/day default | daily use | |
| 15 min (900 s), 10 min home | Mazda refresh | usage tracker |
| 9 ≤ hour < 15, soc ≤ 65, ≥ 5 kWh | plug_sun reminder | notifications |
| 10:00, 20:00, 08:00 | morning, evening, reset | notifications |
| ≥ 5 kWh tomorrow = good; sunny/partlycloudy; search from day 2, default 7; min(days, 3) - 0.5; +5 % margins | evening logic | notifications |
| ≥ 2 kWh | plugged message threshold | notifications |
| 0.5 kWh | min session for the summary | notifications |
| > 94 % for 2 h | full_idle | notifications |
| 22:00-08:00 | quiet hours | ev_notify |
| 180 s, > 3 A, 2.5 A, 0.3 A | learner | |
| 30 % | assumed house SoC at sunrise | ev_solar_tomorrow |
| 600 W, 500 W | house power fallbacks | ev_solar_today, headroom / plan |

---

# Quirks and workarounds in the YAML

1. **Mazda 0 % readings:** after a charge stop, the charge_level sensor reports 0 for a few minutes. Values ≤ 0 or non-numeric are ignored. Drops ≥ 40 are stored but not counted as usage.
2. **SoC estimate:** last real Mazda SoC + (session energy - energy at that reading)/0.36. The reference resets whenever a real reading arrives.
3. **Charger status is not a plug indicator:** "connected" = status in {charging, suspended_evse, suspended_ev} OR the Mazda plugged_in binary sensor, AND the car tracker is home. Any other charger status (for example available or preparing) does not count as plugged in. The Mazda cloud refresh button is pressed to update plugged_in: on charger status changes and 10 min after arrival, rate-limited to 15 min, skipped if already plugged in or in Off mode.
4. **MPPT yield_today reset (~21:20):** at the 23:55 calibration, if yield_today < 0.1 and yield_yesterday changed today after 12:00, the yesterday value is used as today's yield.
5. **Utility meter validity:** cons_act counts only if `last_reset` is exactly 00:00 local, which rejects a partial day after a meter reset or restart.
6. **"SOC below min" grid-charge avoidance:** every hold min_soc sits ≥ 3 % below the current SoC (`hold_gap`), so the ESS never sees SoC < min SoC and starts grid charging. hold_min also adds the 30-min deficit and rounds down to 5 %. All holds are capped at 95.
7. **Charger stores the current limit as a setting** (flash wear and slowness), so changes are rate-limited by `ev_current_change_interval`, except on start decisions.
8. **Plug & Charge:** set only on a mode or dry-run change, never on ticks. On in Now and Off (the wallbox starts by itself on plug-in, so no HA start is needed). Off in Auto and Solar only (HA starts it). In Off mode HA resets the current to max_a and does nothing else.
   - The YAML has no explicit handling of wallbox P&C timeouts. The only related measures are the 2 s delay after setting the current before switch.on, the 30 s retry of switch.on while the decision stays start, and `max_exceeded: silent`. If the "Plug & Charge wallbox timeouts" quirk the caller mentioned exists, it is not encoded here; it may live in the Duosida integration.
9. **Anti-flap:** solar start needs the switch off for ≥ 5 min (`run_min` is time in the current switch state) and 5-min mean headroom ≥ 1600 W. Solar stop needs ≥ 10 min running and the 5-min mean < 1100 W.
10. **Headroom counts the EV's own draw** (`ev - grid + bat - bat_target`), so it means "total available for the EV", not extra on top.
11. **Forecast blending:** a too-low forecast is the costly error, so the plan takes max(forecast, curve) for pv_left and max(fc peak, real-PV-implied peak).
12. **Plan at night still writes:** `night` mode writes 30 W / 20 %. It does nothing during balancing.
13. Balancing is cleared at predawn whether or not 99 % was reached.

---

# Bugs and inconsistencies

- **B1. `ev_hold` is dead code.** No plan_mode branch produces it, but the event text, hold_min_soc and the choose branch all reference it. "Now - grid + solar" goes through ev_grid instead.
- **B2. Plan `ev_solar` ignores trip mode.** It compares soc_est with `ev_target_soc`, while the controller uses 100 in trip mode. With trip on and the car above the daily target, the plan exports while the controller wants solar. The plan also says ev_solar whenever the car is plugged in below target, even if the controller is in `wait_sun` (head5 < 1600). The surplus then goes to the battery or is curtailed and is not exported.
- **B3. Mode text and plan_mode can disagree.** The text checks `after_sunset` before ev_solar or export. Pre-dawn `night` shows "Normal ESS". `after_sunset or not sun_up` reduces to `not sun_up`.
- **B4. `ev_solar_budget` is write-only, and stale.** Nothing reads it. It is not reset at sunset (sunset does not run the plan) or during balancing (the plan stops before writing).
- **B5. `battery_share` and `clip_estimate` update only while the sun is up.** Share therefore stays at the last daytime value overnight and during the first predawn run. That is harmless because solar_ok needs the sun.
- **B6. Full-charge branch overrides the EV grid hold.** When a balancing charge ends, `apply(30, 20)` is written directly and the plan is not called. If ev_grid_charging is on, the house battery may feed the car until the next plan call.
- **B7. Sunset EV hold has no 95 % cap**, unlike hold_grid (`max(20, int(soc-3))`).
- **B8. Session counters reset on every switch off→on**, including solar stop/start cycles. Three consequences:
  - The `session` summary (once_per_day false) is sent once per segment and covers only the last segment.
  - `ev_soc_reference_energy` is reset to 0 along with session energy. If the Mazda cloud did not deliver a new real SoC between segments, the energy of the previous segment drops out of the SoC estimate (it falls back to the last real reading).
- **B9. Energy integration assumes exactly 30 s per tick.** Queued or delayed runs, the 2 s delay and restarts make it inaccurate. Use the real dt in Python.
- **B10. Dry run is only partial.** EV dry run still runs the plan calls and the energy counters, and `ev_grid_charging` is never updated in dry run (it stays stale). Victron dry run still toggles export_mode and writes budget, share and clip. The apply logbook repeats on every run in dry run.
- **B11. Start actions repeat every 30 s.** grid_start or solar_start re-issue switch.on and a plan call on every tick until the switch reports on. If the charger refuses, for example because the car is full or not responding, this loops forever.
- **B12. `unplugged` with the switch on does nothing.** The charging switch is not turned off.
- **B13. Evening "running low" (Solar only) leaves `ev_grid_charge_tonight` unchanged.** It is harmless because only Auto reads it, and 08:00 clears it. In the evening `need_grid` branch for Now modes, the tonight flag is set but irrelevant, because Now always grid-charges.
- **B14. Evening `days_to_sun` never uses the weather forecast for tomorrow.** It searches from offset 2. If tomorrow_kwh < 5 but the weather says sunny tomorrow, that day is still skipped.
- **B15. Notifications in quiet hours are lost**, for example a night grid session ending at 03:00 or full_idle at night. `full_idle` does not re-fire.
- **B16. `trip_start_ts` uses the live charger voltage** (`max(V, 200)`, default 230). When idle this may read 0, which floors to 200 and makes the start time too early. Grid charging for a trip also runs in "Solar only" mode (grid_reason trip is not limited to Auto). `need_kwh` is unused.
- **B17. Learner ratchets up only** when the car is not car-limited. A one-off high reading sticks. The 80 % split uses the estimate, not the real SoC.
- **B18. Headroom cap 3900 vs inverter_max_w 4000**: the constants are inconsistent. ev_solar_tomorrow hardcodes a sunrise SoC of 30 % and capacity 16. ev_solar_today does not raise its need to 100 % on balancing days, while the plan's battery_goal does.
- **B19. Plan queue overflow.** `victron_solar_plan_ev` is queued max 3 without `max_exceeded: silent`. Controller bursts (change + flip + start in the same run) can exceed it and log warnings.
- **B20. Consumption scale is not used by the plan.** It only affects ev_solar_tomorrow. cons_act excludes the EV but the VRM consumption forecast may include it, so the scale may be biased low.
- **B21. No 95 % upper bound on the min_soc write at the predawn/plan boundary.** Not a real problem, because holds are capped and reserve is 20.
- **B22. Unset `victron_last_full_charge`** gives a timestamp of 0, so days_since_full is about 20 000. Balancing is permanently on until the first full charge, and a 3000 W grid charge runs every sunset.