# EV dev requests for shared / lead-owned code

Each request has a local workaround inside `ev/`, so nothing is blocked.

## R1. Purity test: allow `ev.ev_tuning` (and `solar.solar_tuning`) in domain imports
- **What:** add the module tuning file to the allowed internal imports of `tests/contracts/test_domain_purity.py`
  for its own module (e.g. `ev/domain` may import `ev.ev_tuning`).
- **Why:** architecture 3.0 puts the tuning dataclass in `ev/ev_tuning.py`, but the purity test lets
  `ev/domain` import only stdlib, `shared.contracts`, `shared.models`, `const` and `ev.domain`.
- **Workaround:** the dataclass lives in `ev/domain/tuning.py`; `ev/ev_tuning.py` re-exports it and holds
  the documentation table. If R1 is accepted the two files can swap roles; no API change.

## R2. Pure `SystemCapabilities` dataclass
- **What:** move the `SystemCapabilities` dataclass out of `shared/victron/system_capabilities.py`
  (which imports `homeassistant`) into a pure file, e.g. `shared/victron/system_capabilities_model.py`,
  re-exported from the old path.
- **Why:** tests cannot import it without HA, so EV cannot type its inputs with it in pure code.
- **Workaround:** `EvModule` passes `context.capabilities.inverter_max_w` (an int) into `EvController`;
  the domain only sees a number.

## R3. Shared HA-free scheduler interface
- **What:** a shared `Scheduler` ABC (every / daily / on_change / later / spawn / at_started) with an
  HA implementation, in `shared/services/`.
- **Why:** it lets controllers of both modules be tested without HA (Solar will need the same).
- **Workaround:** `ev/controllers/scheduler.py` (ABC) and `ev/services/ha_scheduler.py` (HA helpers).

## R4. Shared weather forecast reader
- **What:** a shared `WeatherService.async_daily(entity_id) -> list[(date, condition)]` around
  `weather.get_forecasts`.
- **Why:** the Solar `ForecastService` owns the weather call; EV needs the same for the 20:00 evening
  advice (B14 fix uses the weather for tomorrow when the Solar budget has no tomorrow kWh).
- **Workaround:** `ev/services/weather_reader.py` calls the service itself (`CONF_WEATHER_ENTITY`).

## R5. EnergyBudget: "solar for the car" semantics (documentation only)
- **What:** document in `energy_budget.py` that `surplus_left_today_kwh` / `surplus_tomorrow_kwh`
  are the YAML `ev_solar_today` / `ev_solar_tomorrow` (PV left minus house minus battery need).
- **Why:** EV uses exactly these two fields for the plug-sun, plugged and evening messages.
- **Workaround:** none needed; EV reads those fields (0 / None on the meter fallback).

## R6. Translation: `sensor.ev_status` attribute names (optional)
- **What:** optionally add `state_attributes` translations for `ev_status` (reason, target_amps,
  headroom_w, headroom_5min_w, budget_source, permission, would_write, timers).
- **Why:** nicer UI labels; not required for function.
- **Workaround:** attributes are shown with their raw keys.
