# Solar dev: requests for shared code (not made; worked around inside solar/)

## R1. `SystemCapabilities` as a pure model
- What: move the `SystemCapabilities` dataclass from `shared/victron/system_capabilities.py`
  (which imports `homeassistant` for the reader) to `shared/models/system_capabilities.py`;
  keep `SystemCapabilitiesReader` where it is and import the dataclass from there.
- Why: `solar/domain` may only import `shared.models`/`shared.contracts`, so the planner cannot
  take `SystemCapabilities`. Workaround: `solar/domain/models/system_limits.py`
  (`SystemLimits(battery_kwh, inverter_max_w)`, built by `SolarModule` from the capabilities with
  the 16 kWh / 4000 W fallbacks).
- Proposed API: `from ...shared.models.system_capabilities import SystemCapabilities` (same fields).

## R2. Module tuning file outside `*/domain`
- What: let the purity test allow `solar.solar_tuning` (and `ev.ev_tuning`) for the module's own
  domain, or document that the tuning dataclass lives in `*/domain/`.
- Why: architecture 3.0 puts `SolarTuning` in `solar/solar_tuning.py`, but domain code needs it
  and may only import `solar.domain`. Workaround: definition in `solar/domain/solar_tuning.py`,
  `solar/solar_tuning.py` re-exports it.

## R3. Shared `Scheduler` abstraction
- What: a pure `shared/services/scheduler.py` (`every`, `at_minutes`, `daily`, `sunrise`, `sunset`,
  `later`, `track_states`, `spawn`) with an HA implementation, and `SignalRecorder` built on it.
- Why: `SignalRecorder` takes `hass` and imports HA, so controllers using it cannot be unit-tested
  without HA. Workaround: `solar/controllers/scheduler.py` (ABC) + `ha_scheduler.py`; the
  SignalController samples via `track_states` + `every` instead of `SignalRecorder`. EV could reuse it.

## R4. Per-MPPT yields in `PowerFlowReader`
- What: `PowerFlowReader.mppt_yields() -> list[(today_kwh, yesterday_kwh, yesterday_changed_at)]`
  paired per solar-charger device.
- Why: the 21:20 reset rule is per MPPT (spec 1.4). Workaround: `SolarStateReader.mppt_yields()`
  pairs `yield_today` / `yield_yesterday` entity ids by name (`yield_yesterday` -> `yield_today`),
  falling back to the sorted index.

## R5. (EV / contract) meaning of `EvDemand.wants_solar`
- What: confirm that `wants_solar` is True only while the car can actually take surplus, or add a
  field such as `solar_waiting: bool` (EV in `wait_sun`).
- Why: spec B2 second half: in `ev_solar` mode Solar does not export (setpoint 30 W); if the car is
  plugged in below target but the EV controller waits for 1600 W headroom, the surplus goes to the
  battery or is curtailed. Solar keeps YAML parity (wants_solar -> ev_solar) and relies on EV for
  the trip target (B2 first half, `effective_target_soc_pct`).
