# Architecture and implementation plan: victron_solar_optimizer (SOLAR and EV modules)

I read everything the brief pointed to: `__init__.py`, `app.py`, the shared bus, context, entities, config and victron code, every solar/ev stub, `tests/`, `docs/settings.md` and `pyproject.toml`. Two things in the current code shape this plan. Both must be handled in Phase 0, before the two devs start:

- **Test-import trap.** The package root `custom_components/victron_solar_optimizer/__init__.py` imports `.app`, which imports `homeassistant`. Any test that imports a domain module (for example `...solar.domain.planning...`) runs that root `__init__` first. So domain tests cannot run without HA installed. The fix is in section 5.
- **Startup order.** `OptimizerApp.async_start()` starts the modules before it forwards the platforms. Entities, including restored user controls, are added after the controllers are already running. Controllers must therefore wait for restore (section 3.0).

---

## 1. Contracts (`shared/contracts/`): pure dataclasses, no HA imports, one class per file

All of them are `@dataclass(frozen=True, slots=True)`. Datetimes are timezone-aware, power is in W, energy in kWh, SoC in % (0–100). Every contract has `published_at: datetime = field(compare=False)` so that equality compares content only, and a classmethod giving the default to use when the publishing module is disabled or its message is stale.

### 1.1 `battery_request.py`: `class BatteryRequest(StrEnum)`, what EV asks of the house battery
`NONE` · `PROTECT` (the car is grid-charging, so keep the house battery out: X1) · `USE` (the car is charging manually, so the battery may help: X3)

### 1.2 `ev_demand.py`: EV to Solar. Published by `ev/controllers/demand_publisher.py`
EV publishes it on every 30 s EV tick (this doubles as a heartbeat) and immediately after any control change, session start or stop, or decision change.
```python
@dataclass(frozen=True, slots=True)
class EvDemand:
    published_at: datetime = field(compare=False)
    dry_run: bool                    # EV shadow mode: intents below are hypothetical
    connected: bool                  # plugged (charger status or car) AND car home
    charging: bool                   # charger power > 300 W
    power_w: float                   # live charger power (X4)
    included_in_house_load: bool     # CONF_CHARGER_ON_AC_OUT -> Cerbo consumption contains EV (X4/X5)
    energy_today_kwh: float          # EV energy since local midnight, real-dt integrated (X5 daily calibration)
    battery_request: BatteryRequest  # X1 (PROTECT) / X3 (USE)
    wants_solar: bool                # X2: connected & mode in {auto, solar_only} & soc_est < effective_target
    soc_pct: float | None            # estimated car SoC
    effective_target_soc_pct: float  # 100 when trip active, else target (X2 bug fix)
    energy_needed_kwh: float         # (target - soc) * capacity / 100, >= 0
    max_power_w: float               # max_amps * V * phases
    charge_start: datetime | None    # planned trip / grid start
    deadline: datetime | None        # trip departure
    reason: str = field(default="", compare=False)  # e.g. "session started"; Solar shows it in its replan log

    @classmethod
    def absent(cls, now: datetime) -> EvDemand: ...  # not connected, 0 W, NONE, wants_solar False
    def is_fresh(self, now: datetime, max_age: timedelta = timedelta(minutes=3)) -> bool: ...
    def plan_key(self) -> tuple[object, ...]:  # fields whose change triggers a Solar re-plan (X12)
        return (self.connected, self.charging, self.battery_request, self.wants_solar,
                self.effective_target_soc_pct, self.charge_start, self.deadline, self.dry_run)
```

### 1.3 `energy_budget.py`: Solar to EV. Published by `solar/controllers/budget_publisher.py`
Solar publishes it after every plan: every 15 min, on every re-plan, and once at night (from 23:55 calibration, sunset and predawn) so the forecasts are fresh for 20:00.
```python
@dataclass(frozen=True, slots=True)
class EnergyBudget:
    published_at: datetime = field(compare=False)
    valid_until: datetime            # published_at + 30 min; stale -> EV falls back to meter
    plan_mode: str                   # PlanMode value, for EV status explanation only
    battery_share: float             # 0..1, fraction of surplus the house battery still needs (X6)
    house_soc_pct: float             # X11
    ev_day_battery_goal_pct: float   # X10: house battery reserve for EV days (Solar owns the control)
    pv_left_today_kwh: float         # corrected forecast, remaining today (X7)
    surplus_left_today_kwh: float    # pv_left - house_left - battery_need, >= 0
    pv_tomorrow_kwh: float | None    # x pv_scale (X9)
    consumption_tomorrow_kwh: float | None   # x consumption_scale, EV excluded (X9)
    surplus_tomorrow_kwh: float | None
    planned_export_w: float          # display only; replaces the stale ev_solar_budget (X8 is dropped as a control input)

    @classmethod
    def from_meter(cls, now: datetime, house_soc_pct: float) -> EnergyBudget: ...  # share=1.0, forecasts None
    def is_fresh(self, now: datetime) -> bool: ...
```

### 1.4 `battery_permission.py` (+ `permission_reason.py` StrEnum): Solar to EV
Solar's `Economics` produces it in the same plan cycle. It is published right after `EnergyBudget`, and every time Solar re-plans because of an `EvDemand.plan_key()` change.
```python
class PermissionReason(StrEnum):
    SOLAR_DISABLED; NO_REQUEST; HOLD_DURING_GRID_CHARGE; USER_MANUAL_CHARGE;
    TOMORROW_SURPLUS_EXPORTED; INSUFFICIENT_SURPLUS_TOMORROW; RESERVE_REACHED; NOT_PROFITABLE

@dataclass(frozen=True, slots=True)
class BatteryPermission:
    published_at: datetime = field(compare=False)
    answers: BatteryRequest          # which request this decides
    allowed: bool
    max_discharge_w: float           # 0 if not allowed; else inverter_max - house (>= 0)
    floor_soc_pct: float             # house SoC the car may drain down to (soc-3 hold / reserve / tariff floor)
    reason: PermissionReason
    explanation: str                 # human text, also shown in both status sensors
    value_per_kwh: float | None      # import*eta - export, RON/kWh (tariff mode)
    expected_export_tomorrow_kwh: float | None
    policy: str                      # "hold" | "tariff" (Solar select)

    @classmethod
    def denied(cls, now: datetime, reason: PermissionReason = PermissionReason.SOLAR_DISABLED) -> BatteryPermission: ...
```
How Solar maps the permission to plan modes:
- `PROTECT` and not allowed → `ev_grid` (setpoint 30, min SoC `clamp(int(soc-3),20,95)`).
- `PROTECT` and allowed (tariff) → `ev_free` with `min_soc=floor_soc_pct`.
- `USE` → `ev_free` (min 20). In `hold` policy `USE` is always allowed, which gives parity.

No separate `ReplanRequested` event is needed: a change in `EvDemand.plan_key()` is the trigger, and `reason` explains it. That keeps the contract surface to three messages.

### 1.5 Coupling map

| # | Field |
|---|---|
| X1 | `EvDemand.battery_request == PROTECT` → `ev_grid`. The sunset handler also keeps the hold when the latest fresh demand is PROTECT |
| X2 | `EvDemand.wants_solar` (computed with `effective_target_soc_pct`, fixing the trip-target bug) → `ev_solar`, goal `EnergyBudget.ev_day_battery_goal_pct` |
| X3 | `EvDemand.battery_request == USE` (EV sets it only when charging >300 W in now_battery/off) → `ev_free` |
| X4 | `EvDemand.power_w` × `included_in_house_load` → Solar's house-without-EV live value and 60-min mean |
| X5 | `EvDemand.energy_today_kwh` → subtracted from the house daily energy at 23:55 |
| X6 | `EnergyBudget.battery_share` |
| X7 | `EnergyBudget.pv_left_today_kwh` / `surplus_left_today_kwh` |
| X8 | removed as a control. `EnergyBudget.planned_export_w` is for display only |
| X9 | `EnergyBudget.pv_tomorrow_kwh`, `consumption_tomorrow_kwh`, `surplus_tomorrow_kwh` |
| X10 | `EnergyBudget.ev_day_battery_goal_pct` (Solar owns the number entity) |
| X11 | `EnergyBudget.house_soc_pct`. EV can also read the Cerbo directly through `PowerFlowReader` |
| X12 | `EvDemand.plan_key()` change → Solar re-plan, debounced 2 s |
| Tariff | `BatteryPermission` (policy select `hold`/`tariff`, with `explanation`) |

### 1.6 Bus semantics (lead changes `shared/bus/message_bus.py`)
- **Synchronous, in the HA event loop.** `latest()` is the cache.
- **Re-entrancy guard (new).** If `publish()` is called from inside a handler, the message is queued and delivered after the current dispatch finishes. This prevents EvDemand → plan → EnergyBudget → … recursion.
- **Handlers never do I/O.** They cache the message and/or schedule work. Solar uses `homeassistant.helpers.debounce.Debouncer(cooldown=2 s)`; EV schedules an early tick, also debounced.
- **Start order** stays solar, then ev (`ModuleFactory._MODULES`). Each consumer reads `bus.latest(T)` once at start, then subscribes. Each publisher publishes once at its first real tick.
- **When the other module is disabled or stale**, the consumer substitutes the default:
  - Solar uses `EvDemand.absent()` if there is no demand or it is older than 3 min. This gives "Solar-only: plan ignores the car" automatically.
  - EV uses `BusBudgetProvider`, which falls back to `MeterBudgetProvider` when there is no `EnergyBudget` or `valid_until` has passed. It uses `BatteryPermission.denied(SOLAR_DISABLED)` when there is no permission. EV-only mode is the same code path with nothing on the bus.
- **Shadow rule.** A live (non-dry-run) Solar ignores the intent fields (`battery_request`, `wants_solar`) of a dry-run `EvDemand`, and treats them as `NONE`/`False`. Measured fields (`power_w`, `connected`, `energy_today_kwh`) are always used.

---

## 2. Shared layer (all lead-owned, Phase 0)

### 2.1 `shared/services/state_reader.py`: `StateReader(hass)`
The existing stubs `SolarStateReader(StateReader)` and `EvStateReader(StateReader)` stay subclasses. The base class provides:
- `float(entity_id: str | None, default: float | None = None) -> float | None`: unknown, unavailable, None or non-numeric all return `default`.
- `power_w(entity_id, default=None)`: converts kW to W using the `unit_of_measurement` attribute.
- `energy_kwh(entity_id, default=None)`: converts Wh to kWh.
- `int(...)`, `bool(entity_id, default=None)`: on, true, home and plugged count as True.
- `text(entity_id, default=None)`, `enum(entity_id, enum_cls: type[E], default: E) -> E`.
- `attr(entity_id, name, default=None)`, `sum_power_w(ids: Iterable[str]) -> float | None`. `sum_power_w` returns None if every part is unavailable and sums the available parts otherwise.
- `is_available(entity_id) -> bool`, `age(entity_id, now) -> timedelta | None` (from `last_reported`, falling back to `last_updated`), `last_changed(entity_id) -> datetime | None`.

### 2.2 Clock
- `shared/services/clock.py`: `class Clock(ABC)` with `now() -> datetime`, `today() -> date`, `sun_window(day: date) -> TimeWindow`, `is_sun_up(at: datetime) -> bool`.
- `shared/services/ha_clock.py`: `HaClock(hass)` implements it with `dt_util.now()` and `homeassistant.helpers.sun.get_astral_event_date`.
- `tests/fakes/fake_clock.py`: `FakeClock(now, sunrise, sunset)` with `advance(timedelta)`.
- Domain code never calls the Clock. It receives `now` and `TimeWindow` as arguments.

### 2.3 `shared/models/` (pure)
- `tariff.py`: `Tariff(import_per_kwh: float, export_per_kwh: float, currency: str)`, with `spread()` returning import minus export.
- `time_window.py`: `TimeWindow(start, end)` with `contains(t)`, `duration`, `fraction_elapsed(t)`, `shifted(start_delta, end_delta)`.
- `power_flow.py`: `PowerFlow(at, pv_w, grid_w, battery_w, battery_soc_pct, consumption_w)`. Sign conventions are documented: grid > 0 is import, battery > 0 is charging.
- `rolling_mean.py`: `TimeWeightedMean(window: timedelta)` with `add(at: datetime, value: float)`, `mean(now) -> float | None` and `clear()`. It uses step-hold semantics, which is what the HA statistics sensor uses, and replaces the PV 15/60 min, house 60 min and headroom 5 min statistics sensors.
- `energy_integrator.py`: `EnergyIntegrator(max_gap: timedelta = 120 s)` with `add(at, power_w) -> float` (returns kWh added in this step), `total_kwh`, `reset(at)` and `restore(total_kwh, last_at, last_w)`. It uses the real dt with a left-Riemann sum; gaps longer than `max_gap` are skipped and logged. This fixes the fixed-30 s dt bug.
- `quiet_hours.py`: `QuietHours(start=time(22), end=time(8))` with `is_quiet(at)` and `next_end(at) -> datetime`.
- `notification.py`: `Notification(tag: str, title: str, message: str, once_per_day: bool = True, expires_at: datetime | None = None, data: dict = {})`.

### 2.4 Services (HA adapters)
- `shared/services/tariff_provider.py`: `TariffProvider(reader: StateReader, settings: EntrySettings, currency: str)` with `current() -> Tariff`. An entity price wins when it is available; otherwise the fixed price is used.
- `shared/services/storage_service.py`: `StorageService(hass, entry_id)` with `section(name: str, version: int = 1) -> StorageSection`. Each section is its own `Store` file, `f"{DOMAIN}.{entry_id}.{name}"`, so solar and ev never write the same file.
- `shared/services/storage_section.py`: `StorageSection` with `async_load() -> dict[str, Any]`, `data` (property), `set(key, value)` (which calls `async_delay_save` with a 30 s delay), `async_flush()` (called from module `async_stop`), and `async_remove()`.
  - Modules wrap a section in a typed repository, for example `SolarMemoryRepository(section)` that loads into a `SolarMemory` dataclass and saves it with to_dict/from_dict.
- `shared/services/notify_service.py`: `NotifyService(hass, targets: list[str], clock: Clock, section: StorageSection, quiet: QuietHours)`.
  - `async_send(n: Notification, now) -> SendResult` returns one of `SENT`, `QUEUED` or `SUPPRESSED_DUPLICATE`.
  - Once per day per tag: a `{tag: date}` log is persisted, so it survives restarts.
  - Quiet hours queue instead of dropping. The queue is persisted, collapsed by tag (latest wins), and flushed at `quiet.next_end` through `async_track_point_in_time`. Expired items (`expires_at`) are dropped.
  - `start()` / `stop()`. Calls `notify.<target>` for each target.
- `shared/services/signal_recorder.py`: `SignalRecorder(hass, entity_ids, value_fn: Callable[[], float | None], sinks: list[TimeWeightedMean])` with `start()`, `stop()` and `sample_now()`. It samples on state change of the given entities plus a 30 s safety interval.
- `shared/services/control_registry.py`: `ControlRegistry`, one per module. It is the bridge between restored entities and controllers:
  - `register(key, default)`, `set(key, value, *, restored=False)`, `get(key)`.
  - `listen(cb: Callable[[str, Any], None]) -> unsub`, `all_restored -> bool`.
  - `async_wait_restored(timeout=60 s)`.
- `shared/victron/power_flow_reader.py`: `PowerFlowReader(reader: StateReader, cerbo: CerboEntityMap)` with `read(now) -> PowerFlow`. It sums L1–L3 and reads the MPPT yields: `mppt_yield_today_kwh()` and `mppt_yield_yesterday_kwh()`.

### 2.5 Generic entities (`shared/entities/`) both modules reuse
- `setting_spec.py`: `NumberSpec(key, default, min, max, step, unit, mode, entity_category)`, `SelectSpec(key, options: tuple[str, ...], default)`, `ToggleSpec(key, default)`.
- `setting_number.py`: `SettingNumber(OptimizerEntity, RestoreNumber)` with constructor `(entry_id, device_info, spec, registry)`. It restores into `registry.set(..., restored=True)`.
- `setting_select.py`: `SettingSelect(OptimizerEntity, SelectEntity, RestoreEntity)`.
- `setting_switch.py`: `SettingSwitch(OptimizerEntity, SwitchEntity, RestoreEntity)`.
- `setting_datetime.py`: `SettingDateTime(OptimizerEntity, DateTimeEntity, RestoreEntity)`.
- `status_sensor_base.py`: `StatusSensorBase(OptimizerEntity, SensorEntity)` with `update_status(state, attributes: dict)`. It calls `async_write_ha_state` and is not polled.
- `action_button.py`: `ActionButton(OptimizerEntity, ButtonEntity)` with constructor `(…, key, on_press: Callable[[], Awaitable[None]])`.
- The module entity stubs become thin subclasses with a class-level spec, for example `class TargetSocNumber(SettingNumber): SPEC = NumberSpec("target_soc", 80, 20, 100, 1, "%")`.

### 2.6 Migration (shared mechanism)
- `shared/migration/legacy_helper.py`: `LegacyHelper(entity_id: str, field: str, parser: LegacyParser)`. The parser is one of `FLOAT`, `INT`, `JSON_LIST`, `DATETIME` or `STATE`.
- `shared/migration/legacy_helper_importer.py`: `LegacyHelperImporter(reader: StateReader)` with `read(helpers: Sequence[LegacyHelper]) -> dict[str, Any]`. It is read-only and skips missing or unavailable helpers.

### 2.7 `ModuleContext` gains fields, and `app.py` composes them
New fields: `clock: Clock`, `reader: StateReader`, `power_flow: PowerFlowReader`, `storage: StorageService`, `notify: NotifyService`, `tariff: TariffProvider`, `capabilities: SystemCapabilities` (read once at start with the `CONF_INVERTER_MAX_W` override).

Changes in `app.py`:
- Build these shared services.
- Load the notify section.
- Add a `button.py` platform file (same delegation as the other platform files).
- Call `notify.stop()` and flush storage on `async_stop`.

Composition interpretation: `app.py` composes the app-level graph. Each `XxxModule.__init__` is the sub-root for its own internals, because it receives only `ModuleContext`. This keeps `app.py` from becoming a shared, conflict-prone file. Confirm with the user (section 7).

**Where the statistics live, without breaking independence**
- Solar owns the PV 15/60 min, house-without-EV 60 min and house daily energy means and integrators.
- House-without-EV is computed as `consumption_w - (demand.power_w if demand.included_in_house_load else 0)`, using `latest(EvDemand)` or `absent()`.
- EV owns the 5-min headroom mean and its session integrators.
- The helpers are shared; the instances belong to each module.

---

## 3. Per-module design

### 3.0 Rules common to both modules
- **Domain** (`*/domain/**`) is pure Python and imports only stdlib, `shared/contracts` and `shared/models`. A new AST test enforces this.
- **Services** are HA adapters. **Controllers** handle scheduling (`async_track_time_interval`, `async_track_sunrise/sunset`, `async_track_time_change`, `async_track_state_change_event`, `async_at_started`). **Entities** are thin.
- **Lifecycle.** `async_start()` loads memory, runs the one-time migration, registers controls and subscribes to the bus. The first real tick waits for `async_at_started(hass)` and `registry.async_wait_restored()`.
- **Fail safe on dry run.** Until restore completes, dry run is treated as ON (fail-safe).
- **Dry-run switch.** Key `solar_dry_run` / `ev_dry_run`, default ON, restored. In dry run, every write goes through one gateway (`VictronService` / `ChargerService`). That gateway logs and records `would_write` in the status sensor attributes, and never calls services. This fixes the partial dry run.
- **Tuning constants.** Each module keeps its tuning numbers in a module-local frozen dataclass so nobody edits `const.py`: `solar/solar_tuning.py` with `SolarTuning`, and `ev/ev_tuning.py` with `EvTuning`. The values are the ones in `docs/settings.md`.

### 3.1 SOLAR (owner: Solar dev; all of `solar/**` and `tests/solar/**`)

**domain/models**
- `plan_mode.py`: `PlanMode(StrEnum)` with BALANCING, EV_GRID, EV_FREE, NIGHT, EV_SOLAR, EXPORT, NORMAL. The dead `ev_hold` mode is removed and the docstring updated.
- `solar_snapshot.py`: `SolarSnapshot(now, flow: PowerFlow, pv_mean15_w, pv_mean60_w, house_no_ev_w, house_no_ev_mean60_w, sun: TimeWindow, mppt_yield_today_kwh)`.
- `solar_forecast.py` (new): `SolarForecast(pv_today_kwh, pv_remaining_kwh, consumption_remaining_kwh, pv_tomorrow_kwh, consumption_tomorrow_kwh)`, raw values.
- `battery_plan.py`: `BatteryPlan(mode, setpoint_w: int, min_soc_pct: int, battery_goal_pct, battery_share, export_w, reason: str, inputs: dict[str, float | str])`.
- `solar_controls.py` (new): `SolarControls(dry_run, ev_day_reserve_pct, ev_battery_policy: EvBatteryPolicy)`.
- `ev_battery_policy.py` (new): `EvBatteryPolicy(StrEnum)` with HOLD and TARIFF.
- `day_record.py` (new): `DayRecord(day, pv_actual, pv_forecast, cons_actual, cons_forecast)`.
- `solar_memory.py` (new): `SolarMemory(pv_scale=1.0, consumption_scale=1.0, history: list[DayRecord], last_full_charge: datetime | None, balancing_active: bool, house_energy_today_kwh, house_energy_day, array_peak_kw, migrated: bool)`.

**domain/planning**
- `sun_curve_model.py` (new): `SunCurveModel(tuning)` with `remaining_kwh(now, sun, forecast_kwh, scale, k)` and `clip_estimate_kwh(...)`. The clip estimate covers PV above inverter_max/0.95.
- `forecast_corrector.py`: `ForecastCorrector(model)` with `correct(raw: SolarForecast, memory, snapshot) -> SolarForecast`. It applies the scales and k-blending with the measured PV means.
- `battery_share_calculator.py` (new): `share(soc, goal_pct, capacity_kwh, surplus_remaining_kwh) -> float`.
- `plan_rule.py` (new ABC): `PlanRule.applies(ctx: PlanContext) -> bool` and `build(ctx) -> BatteryPlan`.
- `plan_context.py` (new): `PlanContext(snapshot, forecast, ev: EvDemand, permission: BatteryPermission, controls, memory, caps: SystemCapabilities, tariff: Tariff)`.
- `rules/` (new, one file each): `balancing_rule.py`, `ev_grid_rule.py`, `ev_free_rule.py`, `night_rule.py`, `ev_solar_rule.py`, `export_rule.py` (export_w floored to 100 W), `normal_rule.py`.
- `battery_planner.py`: `BatteryPlanner(rules: Sequence[PlanRule])` with `plan(ctx) -> BatteryPlan`. It takes the first rule that applies, in the priority order from the spec.
- `economics.py`: `Economics(tuning)` with `decide(ev: EvDemand, forecast, snapshot, caps, tariff, policy, reserve_soc) -> BatteryPermission`.
  - `HOLD` policy: PROTECT is denied, with floor `clamp(int(soc-3),20,95)`. USE is allowed with floor 20. NONE gives `NO_REQUEST`.
  - `TARIFF` policy: PROTECT is allowed when all of the following hold:
    - `value_per_kwh = import*eta_rt - export > 0`, and
    - `expected_export_tomorrow_kwh = surplus_tomorrow - refill_need >= battery_kwh_available * 1.2`, and
    - the floor is at least `reserve_soc` plus the overnight house need until sunrise.

    The explanation text includes all of these numbers.

**domain/learning**
- `pv_calibration.py`: `PvCalibration(tuning)` with `record(memory, day_record) -> SolarMemory` (7-day window) and `scales(history) -> tuple[float, float]`, clamped to 0.5–3.
- `full_charge_detector.py` (new): `FullChargeDetector` with `observe(now, soc) -> datetime | None`. Rules: ≥98.8 % for 30 min, or ≥99 % stable for 30 min and ≥2 h since the last full charge.
- `balancing_policy.py` (new): `BalancingPolicy` with `at_sunset(now, soc, last_full, ev) -> SunsetAction`. It gives balancing at 3000 W if ≥6 days since the last full charge and SoC < 99; otherwise normal, with the EV hold respected.

**services**
- `solar_state_reader.py`: `SolarStateReader(hass, power_flow: PowerFlowReader, clock)` with `snapshot(means, ev_demand) -> SolarSnapshot`.
- `forecast_service.py`: `ForecastService(hass, reader, settings)`.
  - `read() -> SolarForecast` resolves the VRM device sensors through the entity registry.
  - `async_weather_daily(days=2)` calls the `weather.get_forecasts` service.
- `victron_service.py`: `VictronService(hass, cerbo, reader)`.
  - `async_apply(plan, dry_run) -> WriteResult` writes the AC power setpoint and ESS min SoC through `number.set_value`, only when the target differs from the current state.
  - In dry run it returns `would_write` instead of writing.

**controllers**
- `battery_controller.py`: `BatteryController(clock, reader, forecast, planner, economics, victron, publisher, controls: ControlRegistry, memory_repo, caps, tariff_provider, means)`.
  - `start()`: 15-min interval, gated to the window (sunrise-2h, sunset), plus night plans at sunset.
  - `async_replan(reason: str)` (debounced) and `stop()`.
  - `last_plan`, `last_permission`, `last_write`.
  - It subscribes to `EvDemand` through the publisher and re-plans when `plan_key()` changes.
- `budget_publisher.py`: `BudgetPublisher(bus, clock)` with `publish(plan, forecast, snapshot, controls)`, `publish_permission(p)`, `on_demand(cb) -> unsub` and `latest_demand(now) -> EvDemand` (with fallback and the shadow rule).
- `automation_controller.py` (new): `SolarAutomationController(clock, reader, detector, balancing_policy, calibration, memory_repo, battery_controller)`.
  - Sunset handler, predawn handler (clears balancing), and full-charge check every minute.
  - The full-charge check only records `last_full_charge`, clears balancing and calls `async_replan`. It never writes normal directly, which fixes the bug where the full branch overrode the EV hold.
  - 23:55 calibration, and the MPPT 21:20 fallback to `yield_yesterday`.
- `signal_controller.py` (new): owns the `SignalRecorder`s and the `TimeWeightedMean`s (pv15, pv60, house60), plus the house daily `EnergyIntegrator`. The integrator is persisted and rolls over at midnight.

**entities** (keys; translation keys equal the keys)

| Platform | Key | Default / restore | Replaces |
|---|---|---|---|
| switch | `solar_dry_run` | ON, restore | solar dry-run input_boolean |
| number | `ev_day_battery_reserve` | 60 %, restore | `input_number.ev_house_battery_reserve` |
| select | `ev_battery_policy` | `hold`, restore | new (tariff) |
| sensor | `battery_plan` | state = mode; attributes: setpoint, min_soc, goal, share, export_w, reason, inputs, would_write, last_write, next_plan, ev_demand, permission, replan_log (last 10) | plan/status helpers |
| sensor | `energy_budget` | kWh pv_left; attributes are the budget fields | |
| sensor | `forecast_calibration` (diagnostic) | pv_scale; attributes: consumption_scale, history | the scale input_numbers and history input_text |
| sensor | `last_full_charge` (timestamp, diagnostic) | from memory | `input_datetime.victron_last_full_charge` |
| button | `solar_replan` | | |

**migration**: `solar/migration/solar_legacy_import.py`, with `SolarLegacyImport.HELPERS: tuple[LegacyHelper, ...]` and `apply(memory, values) -> SolarMemory`. It covers the pv and consumption scales, the forecast history JSON and the last full charge. It runs once (`memory.migrated`).

**Stub changes**: `solar_snapshot`, `battery_plan` and `plan_mode` are kept with fields. `budget_sensor.py` is renamed in place to `EnergyBudgetSensor(StatusSensorBase)`. The new files are listed above.

### 3.2 EV (owner: EV dev; all of `ev/**` and `tests/ev/**`)

**domain/models**
- `charge_mode.py`: AUTO="auto", SOLAR_ONLY="solar_only", NOW_GRID="now_grid", NOW_BATTERY="now_battery", OFF="off".
- `charger_status.py` (new): CHARGING, SUSPENDED_EVSE, SUSPENDED_EV, IDLE, FAULT, UNKNOWN, with `from_raw(str)`.
- `ev_snapshot.py`: `EvSnapshot(now, status, power_w, current_a, voltage_v, switch_on, limit_a, limit_min_a, limit_max_a, autostart_on, car_soc_raw, car_soc_at, plugged_in, home, flow: PowerFlow, sun_up, phases)`. Voltage falls back to 230 V when it is 0 or None, which fixes the early trip start.
- `ev_controls.py` (new): `EvControls(mode, target_soc, min_soc, max_amps, trip_enabled, trip_departure, grid_charge_tonight, grid_target_soc, change_interval_min, dry_run)`.
- `charge_decision.py`: `ChargeDecision(kind: DecisionKind, target_amps: int | None, switch_on: bool | None, reason: str, want_grid_hold: bool)`.
- `decision_kind.py` (new): OFF, UNPLUGGED, FULL, GRID, SOLAR, WAIT.
- `charger_command.py`: `ChargerCommand(kind: CommandKind, value: float | bool | None)`. `CommandKind` (new file) is SET_CURRENT, SWITCH, AUTOSTART.
- `budget_view.py` (new): `BudgetView(budget: EnergyBudget, permission: BatteryPermission, source: str)`.
- `charge_session.py` (new): `ChargeSession(started_at, total_kwh, solar_kwh, grid_kwh, battery_kwh, soc_at_start)`.
- `trip_plan.py` (new).
- `ev_memory.py` (new): `EvMemory(amps_low, amps_high, usage_history, last_real_soc, last_real_soc_at, session_kwh_at_soc, session: ChargeSession | None, energy_today_kwh, energy_day, last_refresh_at, timers, migrated)`.
- `policy_input.py` (new): `PolicyInput(snapshot, controls, budget: BudgetView, soc_est, trip: TripPlan | None, headroom5_w, switch_off_since, running_since, now)`.

**domain/policies**
- `ChargePolicy` (template method): `decide(inp) -> ChargeDecision` applies the shared order off → unplugged (issues switch off if the switch is on, which fixes that bug) → full/target → `_grid(inp)` → `_solar(inp)` → wait.
- Each mode subclass overrides `_grid` and `_solar`.
- `PolicyFactory.for_mode(mode) -> ChargePolicy`.

**domain/rules**
- `hysteresis.py`: `Hysteresis(tuning)` with `should_start(head5_w, off_for)` (≥1600 W and off ≥5 min) and `should_stop(head5_w, ran_for)` (<1100 W and ran ≥10 min). The docstring must be updated, because the stub's numbers differ from the spec.
- `rate_limiter.py`: `RateLimiter` with `allow(now, last_change_at, interval, is_start) -> bool`.
- `current_adjuster.py` (new): `target_amps(current_a, headroom_w, volts, phases, min_a=6, max_a)`, with a +3 A ramp and a ±2 A deadband.

**domain/planning**
- `headroom_calculator.py` (new): `headroom_w(flow, ev_w, share, battery_allowed_w, house_w, inverter_cap_w)`. Formula: `ev - grid + bat - share*max(pv*0.95 - house, 0)`, clamped to 0..(inverter-100-house). With the meter fallback, share is 1 and battery discharge is subtracted.
- `trip_planner.py`: `TripPlanner(tuning)` with `plan(soc, departure, amps_low, amps_high, volts, phases, capacity_kwh) -> TripPlan`.
- `soc_estimator.py` (new): `estimate(last_real_soc, kwh_since, capacity_kwh)`. It ignores 0 % readings.
- `evening_advisor.py` (new): `EveningAdvisor` with `advise(soc, avg_use_pct, solar_tomorrow_kwh | None, weather, controls) -> EveningAdvice(grid_tonight, grid_target, message)`.

**domain/learning**
- `CarCurrentLearner` with `observe(now, limit_a, current_a, soc, limit_since) -> tuple[float, float]`.
- `UsageTracker` with `on_soc(now, soc, charging)` and `rollover(day) -> list[float]` (14 days, default 17 %/day).

**domain/session** (new): `session_accountant.py`, `SessionAccountant` with `add(kwh, solar_w_avail, power_w, battery_allowed) -> ChargeSession`.

**budget**
- `EnergyBudgetProvider(ABC)` with `current(now) -> BudgetView`.
- `MeterBudgetProvider(power_flow, clock)`.
- `BusBudgetProvider(bus, fallback: MeterBudgetProvider)`.

**services**
- `ev_state_reader.py`: `EvStateReader(hass, settings, power_flow, clock)` with `snapshot() -> EvSnapshot`.
- `charger_service.py`: `ChargerService(hass, settings)`.
  - `async_apply(cmds, dry_run) -> ApplyResult` waits 2 s between setting the current and switching on.
  - Retries are bounded: 3 attempts, then FAULT status plus a notification. This fixes the endless start-retry loop.
  - `async_set_autostart`.
- `car_service.py`: `CarService(hass, settings)` with `async_refresh(now)` (at most every 15 min) and `last_refresh`.

**controllers**
- `ev_controller.py`: `EvController(clock, reader, budget, policies, charger, session, demand, car, controls, memory_repo, tuning)`.
  - Runs every 30 s, plus early ticks (debounced) on charger or car state change and on control change.
  - Owns the 5-min headroom mean and the start/stop timers.
  - Plug&Charge is handled only on mode or dry-run change. Off mode resets the current to max_a and then stays hands-off.
  - Runs the learner every minute while charging.
- `session_controller.py`: `SessionController(clock, memory_repo)`.
  - `on_tick(snapshot, budget, decision)` uses the real-dt integrator. Sessions are persisted, which fixes the reset on restart.
  - Also keeps `energy_today_kwh`.
- `demand_publisher.py`: `DemandPublisher(bus, clock, settings)` with `publish(snapshot, controls, decision, session, soc_est, trip, reason)`. It builds `battery_request` and `wants_solar`.
- `notification_controller.py`: `NotificationController(notify: NotifyService, clock, advisor, budget, controls, weather_fn)`.
  - Tags: `plug_sun`, `evening_plan` (20:00; sets `grid_charge_tonight` and `grid_target_soc` through the registry), `plugged`, `session_summary`, `full_idle`, `charger_fault`.
- `car_controller.py` (new): refresh triggers (charger status change; 10 min after arriving home), usage tracker midnight rollover, and SoC estimate upkeep.

**entities**

| Platform | Key | Default | Replaces |
|---|---|---|---|
| select | `charge_mode` | auto | `input_select.ev_charge_mode` |
| number | `target_soc` | 80 % | input_number target |
| number | `min_soc` | 25 % | |
| number | `max_amps` | 25 A (max taken from the charger number's `max` attribute) | |
| number | `grid_target_soc` | 80 % | grid top-up target |
| number | `current_change_interval` | 3 min | |
| switch | `trip_mode` | off | trip input_boolean |
| switch | `grid_charge_tonight` | off | input_boolean |
| switch | `ev_dry_run` | **ON** | EV dry run |
| datetime | `trip_departure` | restore | input_datetime |
| sensor | `ev_status` | state = DecisionKind; attributes: reason, target_amps, headroom, budget source, permission explanation, would_write, timers | |
| sensor | `ev_session` | kWh; attributes: solar/grid/battery shares, started_at | |
| sensor | `ev_trip` | timestamp of trip start; attributes: finish, energy | |
| sensor | `car_soc_estimate` | % | |
| sensor | `ev_usage` (diagnostic) | %/day; attributes: history | usage input_text |
| sensor | `car_learned_current` (diagnostic) | amps_low; attributes: amps_high | the max_amps_low/high helpers |
| button | `car_refresh` | | |

All settings entities restore their state. Learned values live in storage, not in entity state.

**migration**: `ev/migration/ev_legacy_import.py`, `EvLegacyImport.HELPERS` covers amps low/high, usage history, last SoC and its timestamp. It also seeds controls from the input_* helpers, but only when no restore state exists.

---

## 4. Migration flow
In `Module.async_start()`, after `memory_repo.async_load()`:
1. If `not memory.migrated`, read the module's `HELPERS` through `LegacyHelperImporter` (read-only).
2. Merge the values into memory, set `migrated=True` and save.
3. Log every value that was imported.
4. For controls, `registry.seed_if_unrestored(key, value)` is applied after `async_wait_restored`.

The exact legacy entity ids come from the YAML. Each dev fills in the `HELPERS` tuple for their module.

---

## 5. Testing
- **Fix the test-import trap.** In `tests/conftest.py`, register stub packages before any import: `types.ModuleType("custom_components")` and `types.ModuleType("custom_components.victron_solar_optimizer")` with `__path__=[PKG]`, put them in `sys.modules`, and add the repo root to `sys.path`. Domain, contract and shared-model tests then run without HA, because the root `__init__.py` never executes.
- **Layout**
  - `tests/fakes/`: `fake_clock.py`, `builders.py` (`flow()`, `solar_snapshot()`, `ev_snapshot()`, `ev_demand()`, `budget()`), `fake_bus_recorder.py`.
  - `tests/shared/`: bus re-entrancy, `TimeWeightedMean`, `EnergyIntegrator` gaps, `QuietHours`, `Tariff`.
  - `tests/solar/domain/`: one test file per rule, planner priority, economics (hold/tariff), calibration, full-charge detector, balancing.
  - `tests/ev/domain/`: each policy branch, hysteresis, rate limiter, adjuster, headroom, trip planner (including voltage 0), learner, usage, SoC estimator, session accountant, evening advisor.
  - `tests/contracts/`: keep `test_module_independence.py`. Add `test_domain_purity.py`, which fails if `solar/domain`, `ev/domain`, `shared/contracts` or `shared/models` import `homeassistant`. Add `test_contract_defaults.py`, which checks that the contracts are frozen, `absent()`/`denied()`/`from_meter()` exist, and equality ignores `published_at`.
  - `tests/ha/` (optional, `@pytest.mark.ha`, needs `pytest-homeassistant-custom-component` as a `[project.optional-dependencies] ha` extra): setup-entry smoke tests in solar-only, EV-only and both modes, plus "dry run never calls number.set_value / switch.turn_on".
- **Replay**
  - `tools/export_history.py` (`HistoryExporter`, lead-owned) dumps recorder history for a list of entity ids to `tests/replay/fixtures/<date>.jsonl`, one line per state: `{t, entity_id, state, attributes}`.
  - `tests/replay/replay_source.py` (lead-owned) provides `ReplaySource(path)` with `states_at(t)` and `ticks(step)`.
  - Each dev writes their own `tests/solar/replay/test_solar_replay.py` and `tests/ev/replay/test_ev_replay.py`. These build snapshots from the fixture, run the domain with `FakeClock`, and compare against what the YAML did (setpoint/min SoC writes, charger switch/current changes). The output is a mismatch report. Agreement thresholds are asserted, and known bug-fix differences are allow-listed explicitly.

---

## 6. Work split and file ownership

**Phase 0: lead, before the devs start (about 2 days)**
1. `shared/contracts/*` (5 files), the `MessageBus` re-entrancy queue, `shared/models/*`, the `shared/services/*` listed in section 2, `shared/victron/power_flow_reader.py`, `shared/entities/setting_*`, `status_sensor_base.py`, `action_button.py`, `shared/migration/*`.
2. Extend `ModuleContext`. Update `app.py` and add `button.py`. Make the `OptimizerModule` docstring note "first tick after restore".
3. Write all entity translation keys from the section 3 tables into `strings.json` and `translations/en.json` up front. The lead owns these files; devs only request edits.
4. `tests/conftest.py` stub, `tests/fakes/*`, the new contract tests, and the `ReplaySource` and exporter.
5. Skeletons that compile: `SolarModule` and `EvModule` with empty `ControlRegistry` and memory repository wiring. That gives the devs a running HA install from day 1.

**Phase 1 (parallel)**

SOLAR dev owns `solar/**`, `tests/solar/**` and the Solar section of `docs/settings.md`:
- S1: models and tuning.
- S2: SunCurveModel, ForecastCorrector, BatteryShare and tests.
- S3: PlanRules, BatteryPlanner and tests.
- S4: Economics (hold, then tariff) and tests.
- S5: calibration, full-charge detector, balancing and tests.
- S6: services (reader, forecast, victron gateway).
- S7: signal controller, BatteryController, BudgetPublisher, automation controller.
- S8: entities and `SolarModule` wiring.
- S9: migration.
- S10: replay.

EV dev owns `ev/**`, `tests/ev/**` and the EV section of `docs/settings.md`:
- E1: models and tuning.
- E2: rules, headroom, adjuster and tests.
- E3: policies and factory with the full decision-tree tests.
- E4: trip planner, SoC estimator, learner, usage, session accountant.
- E5: budget providers (meter first, so EV-only works stand-alone).
- E6: services (reader, charger gateway with bounded retries, car).
- E7: EvController, SessionController, DemandPublisher, CarController.
- E8: EveningAdvisor and NotificationController.
- E9: entities and `EvModule` wiring.
- E10: migration.
- E11: replay.

Neither dev touches `shared/**`, `app.py`, `const.py`, `strings.json` or `translations/`. If they need a change there, they ask the lead.

**Phase 2: integration (lead with both devs)**
1. Contract round-trip test with both modules on the bus and fakes: EvDemand PROTECT → plan ev_grid → permission denied → EV status shows the explanation.
2. HA smoke tests in the three enable combinations.
3. Deploy to HA in shadow mode next to the YAML for 7 days or more, and compare the `battery_plan` and `ev_status` attributes against the YAML helpers daily.
4. Cut over one module at a time: disable that module's YAML automations, then turn its dry run OFF. EV first is the lower-risk order.
5. Switch `ev_battery_policy` to `tariff` only after the hold mode has been checked against the YAML.

---

## 7. Risks and open questions for the user
1. **Parity vs bug fixes.** The plan fixes the bugs listed in the brief and keeps everything else at parity, with the replay allow-list documenting each intended difference. Confirm.
2. **Tariff default.** I propose `ev_battery_policy=hold` (parity) as the default and `tariff` as opt-in. The tariff rule needs the user to confirm the round-trip efficiency (about 0.9) and the margin (1.2).
3. **Composition rule.** Is it acceptable that each `XxxModule.__init__` composes its own internals? The alternative is that `app.py` composes everything, which puts both devs in the same file.
4. **Shadow coupling.** Is "a live Solar ignores dry-run EV intents" the desired behaviour?
5. **EV-only headroom.** Should the car take only exported power (battery priority, share=1), or also the power the battery would otherwise absorb?
6. **AC-out wiring.** Is EV power always inside the Cerbo consumption (because of a grid meter), or only when the charger is on AC-out? Does the (inverter − 100 − house) clamp only apply when the charger is on AC-out?
7. **Notification scope.** EV only, or Solar too (balancing, fault)? What language should the text use, and is the 22–08 queue then deliver behaviour acceptable?
8. **Entity ids.** The new ids (`select.victron_solar_optimizer_charge_mode`, and so on) break dashboards and scripts that use the input_* helpers. Should the helpers stay as mirrors for a while?
9. **Legacy helper ids.** The exact helper entity ids for migration are needed from the YAML.
10. **Test tooling.** Is the HA test extra (`pytest-homeassistant-custom-component`) acceptable on the dev machine? The domain tests do not need it.

### Critical Files for Implementation
- /home/catalin/Desktop/gs-a/victron_solar_optimizer/custom_components/victron_solar_optimizer/shared/contracts/ev_demand.py
- /home/catalin/Desktop/gs-a/victron_solar_optimizer/custom_components/victron_solar_optimizer/shared/contracts/energy_budget.py
- /home/catalin/Desktop/gs-a/victron_solar_optimizer/custom_components/victron_solar_optimizer/shared/contracts/battery_permission.py
- /home/catalin/Desktop/gs-a/victron_solar_optimizer/custom_components/victron_solar_optimizer/shared/bus/message_bus.py
- /home/catalin/Desktop/gs-a/victron_solar_optimizer/custom_components/victron_solar_optimizer/shared/module_context.py
- /home/catalin/Desktop/gs-a/victron_solar_optimizer/custom_components/victron_solar_optimizer/app.py
- /home/catalin/Desktop/gs-a/victron_solar_optimizer/tests/conftest.py
---

# Decisions taken after review (binding, override anything above)
- Fix the YAML bugs listed in docs/spec.md ("Bugs and inconsistencies"); otherwise parity with the spec.
- `ev_battery_policy` select: `hold` default, `tariff` opt-in (round-trip efficiency 0.9, margin 1.2).
- Each `XxxModule.__init__` composes its own internals; `app.py` composes only shared services.
- A live (non-dry-run) Solar ignores intent fields (battery_request, wants_solar) of a dry-run EvDemand; measured fields are always used.
- EV-only (meter budget): share = 1 (battery first; the car gets export only); battery never allowed.
- AC-out inverter clamp for EV headroom applies only when CONF_CHARGER_ON_AC_OUT is true; EV power is subtracted from Cerbo consumption only when included_in_house_load (= on AC-out).
- Notifications: EV only, English, quiet hours 22-08 queue (not drop).
- Dry-run switches default ON for both modules. Nothing may write to the Victron or charger while dry run is on.
- Cutover (disabling YAML, dashboards) is NOT part of this implementation.
- Python 3.13 target (HA 2026.11). Tests: `.venv/bin/pytest` from the repo root; domain tests must not need homeassistant installed.
- Legacy helper ids for migration (read-only): input_number.victron_solar_pv_forecast_scale, input_number.victron_solar_consumption_forecast_scale, input_text.victron_solar_forecast_history, input_datetime.victron_last_full_charge, input_number.ev_house_battery_reserve, input_number.ev_car_max_amps_low, input_number.ev_car_max_amps_high, input_text.ev_usage_history, input_number.ev_car_soc, input_select.ev_charge_mode, input_number.ev_target_soc, input_number.ev_min_soc, input_number.ev_max_amps, input_number.ev_grid_target_soc, input_number.ev_current_change_interval, input_boolean.ev_trip_mode, input_datetime.ev_trip_departure.

---

# Phase 0 delivered (lead, 2026-11-30): the public API the devs build on

All paths are relative to `custom_components/victron_solar_optimizer/`. "Pure" means it imports no `homeassistant` and is importable from tests.

## Contracts (`shared/contracts/`, pure, frozen + slots, `published_at` and `EvDemand.reason` excluded from `==`)
- `BatteryRequest(StrEnum)`: `NONE="none"`, `PROTECT="protect"`, `USE="use"`.
- `PermissionReason(StrEnum)`: `SOLAR_DISABLED`, `NO_REQUEST`, `HOLD_DURING_GRID_CHARGE`, `USER_MANUAL_CHARGE`, `TOMORROW_SURPLUS_EXPORTED`, `INSUFFICIENT_SURPLUS_TOMORROW`, `RESERVE_REACHED`, `NOT_PROFITABLE` (values are the lower-case names).
- `EvDemand(...)`: fields exactly as in section 1.2. `EvDemand.absent(now)`, `.is_fresh(now, max_age=EvDemand.MAX_AGE  # 3 min)`, `.plan_key() -> tuple`, **new** `.without_intents() -> EvDemand` (shadow rule helper: `battery_request=NONE`, `wants_solar=False`, measured fields kept).
- `EnergyBudget(...)`: fields as in 1.3. `EnergyBudget.VALIDITY = 30 min`. `EnergyBudget.from_meter(now, house_soc_pct)` (share 1.0, forecasts None, `plan_mode="meter"`, goal 60, `valid_until=now+30 min`), `.is_fresh(now)` (`now <= valid_until`), **new** property `.is_meter_fallback`.
- `BatteryPermission(...)`: fields as in 1.4. `BatteryPermission.denied(now, reason=SOLAR_DISABLED)` (`answers=NONE`, `floor_soc_pct=100`, `policy="hold"`), **new** `.is_fresh(now, max_age=30 min)`.

## Bus (`shared/bus/message_bus.py`)
`MessageBus.subscribe(T, handler) -> unsub` (idempotent), `.publish(msg)`, `.latest(T) -> T | None`, `.clear()`. A publish from inside a handler is queued and delivered after the current dispatch (FIFO). `latest()` is updated at publish time. A raising handler is logged and the others still run.

## Models (`shared/models/`, pure)
- `Tariff(import_per_kwh, export_per_kwh, currency).spread()`.
- `TimeWindow(start, end)`, half-open: `.duration`, `.contains(t)`, `.fraction_elapsed(t)`, `.remaining(t)`, `.shifted(start_delta=0, end_delta=0)`. Raises if `end < start`.
- `PowerFlow(at, pv_w, grid_w, battery_w, battery_soc_pct, consumption_w)`. **Deviation:** every value is `float | None` (None = Cerbo entity unavailable). The YAML defaults differ per use, so the caller applies its own. Helpers: `.is_complete`, `.import_w`, `.export_w`, `.battery_discharge_w` (each 0 when unknown).
- `TimeWeightedMean(window)`: `.add(at, value)`, `.mean(now) -> float | None`, `.latest()`, `.clear()`, `.sample_count`. Step-hold: the sample in effect at the window start is kept, so a constant signal keeps its mean. Out-of-order samples are ignored.
- `EnergyIntegrator(max_gap=120 s, name="energy")`: `.add(at, power_w) -> kWh added`, `.total_kwh`, `.last_at`, `.last_w`, `.reset(at) -> closed_total_kwh` (credits the open interval to the old period first), `.restore(total_kwh, last_at, last_w)`, `.to_dict()`, `.restore_from_dict(d)`.
- `QuietHours(start=time(22), end=time(8))`: `.is_quiet(at)`, `.next_end(at)` (keeps local wall time across DST).
- `Notification(tag, title, message, once_per_day=True, expires_at=None, data={})`: `.is_expired(now)`, `.to_dict()`, `.from_dict()`. The phone receives `data={"tag": tag, **data}`. The EV dev passes `data={"group": "ev"}` and tags such as `"ev_plug_sun"` for YAML parity.
- **New:** `SendResult(StrEnum)`: `SENT`, `QUEUED`, `SUPPRESSED_DUPLICATE`, `EXPIRED`, `NO_TARGETS`.
- **New:** `NotificationOutbox(quiet)`: the pure log and queue logic behind NotifyService (tested).

## Services
- `StateReader(hass)` (pure; it only uses `hass.states.get`): `.state(id)`, `.is_available(id)`, `.text(id, default=None)`, `.float(id, default=None)`, `.int(...)` (truncates), `.bool(id, default=None)` (on/true/home/plugged/plugged_in/connected/yes/1 are True; any other valid state is False), `.enum(id, EnumCls, default)`, `.power_w(id, default)` (W/kW/MW), `.energy_kwh(id, default)` (Wh/kWh/MWh), `.attr(id, name, default)`, **new** `.attr_float(id, name, default)`, `.sum_power_w(ids)`, **new** `.sum_energy_kwh(ids)`, `.last_changed(id)`, `.last_updated(id)`, `.age(id, now)`. Every id may be `None` (optional entity not configured), and the read then returns the default.
- `Clock` (ABC, pure): `.now()`, `.today()`, `.sun_window(day) -> TimeWindow`, `.is_sun_up(at)`. `HaClock(hass)` uses `dt_util.now()` and `get_astral_event_date`, cached per day. Polar day or night gives an empty window at midnight.
- `TariffProvider(reader, settings, currency).current() -> Tariff` (pure).
- `StorageService(hass, entry_id).section(name, version=1) -> StorageSection` (same name gives the same object) and `.async_flush_all()`. Store key: `victron_solar_optimizer.<entry_id>.<name>`. Section names in use: `notify` (app), `solar_memory`, `ev_memory`.
- `StorageSection(store, name, save_delay_s=30)` (pure; the store is injected): `await .async_load() -> dict`, `.data` (a copy), `.get(key, default)`, `.set(key, value)`, **new** `.replace(dict)`, `await .async_flush()` (writes only when dirty), `await .async_remove()`. Values must be JSON-native (datetimes as ISO strings).
- `NotifyService(hass, targets, clock, section, quiet=QuietHours())`: `await .async_send(n, now=None) -> SendResult`, `.queued`, `.targets`. **Deviation:** the lifecycle is `await async_start()` (it loads the section and flushes or schedules the queue) plus `stop()`. The app owns this; modules only call `async_send`. Targets are notify service names; an optional `notify.` prefix is stripped.
- `SignalRecorder(hass, clock, entity_ids, value_fn, sinks, interval=30 s)`: `.start()`, `.stop()`, `.sample_now() -> float | None`. **Deviation:** it takes `clock` as its second argument, to timestamp the samples.
- `ControlRegistry()` (pure): `.register(key, default)` (idempotent), `.get(key)`, `.set(key, value, *, restored=False)` (raises KeyError on an unknown key, and notifies listeners only on a change), **new** `.mark_restored(key)`, `.seed_if_unrestored(key, value) -> bool`, `.is_restored(key)`, `.all_restored`, `await .async_wait_restored(timeout=60) -> bool` (False on timeout; the defaults are kept), `.listen(cb(key, value)) -> unsub`, `.keys()`, `.default(key)`.
- `PowerFlowReader(reader, cerbo)` (pure): `.read(now) -> PowerFlow`, `.battery_soc_pct()`, `.mppt_yield_today_kwh()`, `.mppt_yield_yesterday_kwh()`, **new** `.mppt_yield_yesterday_changed_at()` (for the 21:20 reset rule), **new** `.mppt_max_power_today_w()`, `.cerbo`.

## Entities (`shared/entities/`)
- `setting_spec.py` (pure) holds four small spec dataclasses in one file, on purpose:
  - `NumberSpec(key, default, min, max, step=1, unit=None, mode="box", entity_category=None, icon=None, device_class=None)` with `.with_range(min, max)` (for a runtime max such as `max_amps`) and `.clamp(v)`.
  - `SelectSpec(key, options, default, entity_category=None, icon=None)`.
  - `ToggleSpec(key, default, entity_category=None, icon=None)`.
  - `DateTimeSpec(key, default=None, entity_category=None, icon=None)`.
  - `entity_category` is `"config"`, `"diagnostic"` or None.
- **New:** `ControlEntity(entry_id, device_info, key, default, registry, entity_category=None, icon=None)` is the common base. Its constructor registers the key. On add it restores into the registry (`restored=True`) or calls `mark_restored`, and from then on every registry change of its key writes the HA state.
- `SettingNumber(entry_id, device_info, NumberSpec, registry)` (RestoreNumber; it clamps), `SettingSelect(..., SelectSpec, registry)`, `SettingSwitch(..., ToggleSpec, registry)`, `SettingDateTime(..., DateTimeSpec, registry)` (stores a local aware datetime or None). Subclass them with a class-level spec, or use them directly.
- `StatusSensorBase(entry_id, device_info, key)`: `.update_status(state, attributes=None)` (call it from the event loop). It is not polled. Values set before the entity is added are kept. Subclasses set device_class, unit and entity_category as class attributes.
- `ActionButton(entry_id, device_info, key, on_press: async () -> None, entity_category=None)`.
- `OptimizerEntity` and `SystemInfoSensor` are unchanged (`system_info` unique id kept).

## Migration (`shared/migration/`, HA-free)
`LegacyParser(Enum)` (`FLOAT`, `INT`, `JSON_LIST`, `DATETIME`, `STATE`) with `.parse(raw, tz=None)`. It is in its own file, `legacy_parser.py`. `LegacyHelper(entity_id, field, parser)`. `LegacyHelperImporter(reader, tz=None).read(helpers) -> {field: value}`: read-only; it skips missing, unavailable and unparsable helpers. Pass `dt_util.get_default_time_zone()` as `tz`.

## App and module wiring
- `ModuleContext` adds `clock`, `reader`, `power_flow`, `storage`, `notify`, `tariff` and `capabilities` (read once, with the `CONF_INVERTER_MAX_W` override).
- `app.py` builds them, starts notify before the modules, and on stop does: unload platforms → modules `async_stop` (reverse order) → `notify.stop()` → `storage.async_flush_all()` → `bus.clear()`.
- `button.py` platform added. `ModuleFactory` order is still solar, then ev.
- `OptimizerModule` documents the lifecycle. The first real tick comes only after `async_at_started(hass)` and `await registry.async_wait_restored()`, and dry run is ON until then.
- Skeletons: `SolarModule` and `EvModule` each own a `ControlRegistry` and a `StorageSection` (`solar_memory` / `ev_memory`) and expose only `SettingSwitch(ToggleSpec("solar_dry_run" | "ev_dry_run", True, entity_category="config"))`. Platforms are `{SWITCH}`. Devs replace the internals but keep these keys. **Add `Platform.BUTTON` (and the others) to `platforms()` when you add those entities.**

## Translations
`strings.json` and `translations/en.json` (identical) contain names for every key in the 3.1 and 3.2 tables. They also contain state labels for:
- `select.charge_mode`: auto, solar_only, now_grid, now_battery, off.
- `select.ev_battery_policy`: hold, tariff.
- `sensor.battery_plan`: balancing, ev_grid, ev_free, night, ev_solar, export, normal.
- `sensor.ev_status`: off, unplugged, full, grid, solar, wait.

So **`PlanMode` and `DecisionKind` values must be those lower-case strings.** Ask the lead for any new key.

## Tests
- `tests/conftest.py` stubs the two packages, so pure code imports without HA. Only modules that import no `homeassistant` can be imported from tests.
- Fakes:
  - `tests/fakes/fake_clock.py` provides `FakeClock(now, sunrise=07:30, sunset=17:00)` with `.advance()` and `.set()`.
  - `fake_hass.py` provides `FakeHass` with `.states.set(id, state, attrs, at)` and `.services.calls`.
  - `fake_state.py`, `fake_store.py` and `fake_bus_recorder.py` (`FakeBusRecorder(bus, *types)` with `.messages(T)`, `.last(T)`, `.stop()`).
  - `builders.py` provides `flow()`, `ev_demand()`, `budget()` and `permission()` with keyword overrides, plus `T0` and `TZ` (Europe/Bucharest).
- `tests/replay/replay_source.py` provides `ReplaySource(path)` with `.states_at(t) -> {id: FakeState}` (feed it to `FakeHass().states.replace_all(...)`), `.ticks(step, start=None, end=None)`, `.history(id)`, `.entity_ids`, `.start` and `.end`.
- `tools/export_history.py` (`HistoryExporter(db).export(ids, start, end, out)` and its CLI) reads a copy of the recorder SQLite file read-only (`states_meta` schema) and writes JSONL lines `{t, entity_id, state, attributes, last_changed}`, including each entity's state at `start`.
- Contract tests: `test_module_independence.py`, `test_domain_purity.py` (AST; pure dirs may import only stdlib, `shared.contracts`, `shared.models`, `const` and their own domain package) and `test_contract_defaults.py`.
- pytest markers: `ha`, `replay`.

## Shadow-mode additions (2026-11-30)
- **LegacyMirror** (`shared/migration/legacy_mirror.py`): while a module's dry run is ON, its user controls follow the YAML helpers (EV: mode, target/min SoC, max amps, change interval, trip mode + departure; Solar: EV-day battery reserve). Synced after restore, on every helper change and when dry run is switched back ON. Computed values (night top-up target, grid tonight) are not mirrored. Dry run OFF: no mirroring.
- **Dry-run notifications**: DryRunNotifier only logs; the last 10 show in the (unrecorded) `dry_run_notifications` attribute of the EV status sensor. Dedup markers set by a logged-only session summary / full-idle message are forgotten when dry run turns OFF, so the first real one is sent.
- **Overnight load** (`solar/domain/learning/night_load_learner.py`): the sunrise outlook uses the current 60-min house load for 2 h, then the learned night load (EMA of measured nights, default 0.5 kW). Shown in `forecast_calibration.night_house_kw` and `battery_plan.outlook`.
- **Evening advisor smoothing**: tomorrow between 2.5 and 5 kWh counts in part (effective days `w + (1-w)·d`), so the top-up target no longer jumps from ~42 % to 90 % around 5 kWh.
