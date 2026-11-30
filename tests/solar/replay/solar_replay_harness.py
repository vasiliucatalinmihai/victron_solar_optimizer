"""Rebuilds Solar plan inputs from a recorder fixture of the YAML installation and runs the PlanEngine.

Entity ids are the ones of this installation (gx_device_*_2, the YAML helpers and statistics
sensors). The YAML statistics sensors (PV 15/60-min means, house-without-EV and its 60-min mean)
are used as SignalMeans, so the replay compares the planner itself. The sun window comes from the
``sun.sun`` state transitions of the fixture.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest
from custom_components.victron_solar_optimizer.shared.contracts.ev_demand import EvDemand
from custom_components.victron_solar_optimizer.shared.models.tariff import Tariff
from custom_components.victron_solar_optimizer.shared.models.time_window import TimeWindow
from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from custom_components.victron_solar_optimizer.shared.victron.cerbo_entity_map import CerboEntityMap
from custom_components.victron_solar_optimizer.shared.victron.cerbo_entity_role import CerboEntityRole as R
from custom_components.victron_solar_optimizer.shared.victron.power_flow_reader import PowerFlowReader
from custom_components.victron_solar_optimizer.solar.domain.models.battery_plan import BatteryPlan
from custom_components.victron_solar_optimizer.solar.domain.models.signal_means import SignalMeans
from custom_components.victron_solar_optimizer.solar.domain.models.solar_controls import SolarControls
from custom_components.victron_solar_optimizer.solar.domain.models.solar_forecast import SolarForecast
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.models.system_limits import SystemLimits
from custom_components.victron_solar_optimizer.solar.domain.planning.plan_engine import PlanEngine, PlanResult
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING
from custom_components.victron_solar_optimizer.solar.services.solar_state_reader import SolarStateReader
from custom_components.victron_solar_optimizer.solar.services.vrm_entity_resolver import VrmEntityResolver
from tests.fakes.fake_clock import FakeClock
from tests.fakes.fake_hass import FakeHass
from tests.replay.replay_source import ReplaySource

FIXTURES = Path(__file__).resolve().parents[2] / "replay" / "fixtures"
PLAN_SENSOR = "sensor.victron_solar_plan"
MPPT = ("sensor.smartsolar_mppt_ve_can_250_70_rev2_id_1", "sensor.smartsolar_mppt_ve_can_250_70_rev2")

CERBO = CerboEntityMap(portal_id="replay", entities={
    R.BATTERY_SOC: ("sensor.gx_device_dc_battery_charge_2",),
    R.PV_POWER: ("sensor.gx_device_pv_power_2",),
    R.CONSUMPTION_L1: ("sensor.gx_device_consumption_power_l1_2",),
    R.GRID_POWER_L1: ("sensor.gx_device_grid_power_l1_2",),
    R.BATTERY_POWER: ("sensor.gx_device_dc_battery_power_2",),
    R.AC_POWER_SETPOINT: ("number.gx_device_ac_power_setpoint_2",),
    R.ESS_MIN_SOC: ("number.gx_device_ess_min_soc_limit_2",),
    R.MPPT_YIELD_TODAY: tuple(f"{m}_yield_today_2" for m in MPPT),
    R.MPPT_YIELD_YESTERDAY: tuple(f"{m}_yield_yesterday_2" for m in MPPT),
})
LEGACY_LIMITS = SystemLimits(16.0, 4000.0)
CONNECTED_STATUS = ("charging", "suspended_evse", "suspended_ev")


@dataclass(frozen=True, slots=True)
class YamlPlan:
    """What the YAML plan event said at one slot."""

    at: datetime
    text: str
    setpoint_w: int
    min_soc: int
    attrs: dict


@dataclass(frozen=True, slots=True)
class Slot:
    """One compared 15-min slot."""

    at: datetime
    yaml: YamlPlan
    ours: BatteryPlan
    legacy: BatteryPlan          # same inputs with the YAML's 16 kWh / 4000 W (B18 classification)
    yaml_target_mode: bool       # wants_solar exactly as the YAML computed it (no trip fix)
    trip_target_differs: bool    # B2: trip mode changes wants_solar

    @property
    def matches(self) -> bool:
        return self.ours.targets() == (self.yaml.setpoint_w, self.yaml.min_soc)

    @property
    def legacy_matches(self) -> bool:
        return self.legacy.targets() == (self.yaml.setpoint_w, self.yaml.min_soc)


class SolarReplay:
    """Rebuilds Solar plan inputs from a recorder fixture and runs the PlanEngine per 15-min slot."""

    def __init__(self, name: str) -> None:
        self.source = ReplaySource(FIXTURES / name)
        self.sun = self._sun_window()
        self._engine = PlanEngine(DEFAULT_TUNING)
        self._hass = FakeHass()
        self._clock = FakeClock(self.sun.start)
        self._reader = StateReader(self._hass)  # type: ignore[arg-type]
        self._solar_reader = SolarStateReader(self._hass, PowerFlowReader(self._reader, CERBO),  # type: ignore[arg-type]
                                              self._clock)
        self._plans = self._yaml_plans()
        self._vrm = VrmEntityResolver().resolve((e, None) for e in self.source.entity_ids)
        self.capacity_kwh = self._bms_capacity()

    # --- fixture facts -------------------------------------------------------------------------
    def _sun_window(self) -> TimeWindow:
        rise = sett = None
        prev = None
        for st in self.source.history("sun.sun"):
            if prev is not None and st.state != prev:
                if st.state == "above_horizon" and rise is None:
                    rise = st.last_changed
                elif st.state == "below_horizon" and rise is not None and sett is None:
                    sett = st.last_changed
            prev = st.state
        assert rise is not None and sett is not None, "fixture has no sunrise/sunset"
        return TimeWindow(rise.astimezone(_tz()), sett.astimezone(_tz()))

    def _yaml_plans(self) -> list[YamlPlan]:
        plans: dict[str, YamlPlan] = {}
        for st in self.source.history(PLAN_SENSOR):
            updated = st.attributes.get("updated")
            if not updated or updated in plans:
                continue
            a = st.attributes
            text = st.state
            if text.startswith("Export"):
                setpoint = -int(a.get("export_w", 0))
            elif text.startswith("Grid balancing"):
                setpoint = 3000
            else:
                setpoint = 30
            plans[updated] = YamlPlan(datetime.fromisoformat(updated), text, setpoint,
                                      int(a.get("hold_min_soc", 20)), dict(a))
        return sorted(plans.values(), key=lambda p: p.at)

    def _bms_capacity(self) -> float:
        """Capacity as SystemCapabilitiesReader deduces it (Ah x nominal V x SoH)."""
        states = self.source.states_at(self.sun.start)
        ah = float(states["sensor.can_bus_bms_battery_id_512_installed_capacity_2"].state)
        max_v = float(states["sensor.can_bus_bms_battery_id_512_maximum_allowed_charging_voltage_2"].state)
        soh = float(states["sensor.can_bus_bms_battery_id_512_state_of_health_2"].state)
        nominal = round(round(max_v / 3.6) * 3.2, 1)
        return round(ah * nominal * soh / 100 / 1000, 2)

    def yaml_plan_at(self, slot: datetime, within: timedelta = timedelta(seconds=10)) -> YamlPlan | None:
        for p in self._plans:
            if slot <= p.at <= slot + within:
                return p
        return None

    def slots(self) -> list[datetime]:
        start = self.sun.start.replace(minute=(self.sun.start.minute // 15) * 15, second=0,
                                       microsecond=0) + timedelta(minutes=15)
        return list(self.source.ticks(timedelta(minutes=15), start, self.sun.end - timedelta(seconds=1)))

    # --- inputs --------------------------------------------------------------------------------
    def load(self, t: datetime) -> None:
        self._hass.states.replace_all(self.source.states_at(t).values())
        self._clock.set(t)

    def means(self) -> SignalMeans:
        r = self._reader
        return SignalMeans(r.float("sensor.victron_pv_power_15_min_mean"),
                           r.float("sensor.victron_pv_power_60_min_mean"),
                           r.float("sensor.house_power_without_ev"),
                           r.float("sensor.house_power_without_ev_60_min_mean"))

    def forecast(self) -> SolarForecast:
        return SolarForecast(**{f: self._reader.energy_kwh(self._vrm.get(f)) for f in VrmEntityResolver.SUFFIXES})

    def memory(self) -> SolarMemory:
        r = self._reader
        ts = r.attr_float("input_datetime.victron_last_full_charge", "timestamp")
        last_full = datetime.fromtimestamp(ts, _tz()) if ts else None
        return SolarMemory(pv_scale=r.float("input_number.victron_solar_pv_forecast_scale", 1.0) or 1.0,
                           last_full_charge=last_full,
                           balancing_active=bool(r.bool("input_boolean.victron_solar_grid_charge", False)),
                           migrated=True)

    def controls(self) -> SolarControls:
        return SolarControls(dry_run=True,
                             ev_day_reserve_pct=self._reader.float("input_number.ev_house_battery_reserve", 60.0) or 60.0)

    def demand(self, t: datetime, trip_fix: bool = True) -> EvDemand:
        """EvDemand as the EV module would publish it, rebuilt from the YAML EV entities."""
        r = self._reader
        status = r.text("sensor.yard_duosida_mode3_32a_status", "") or ""
        connected = ((status in CONNECTED_STATUS or r.text("binary_sensor.yard_2019_mx_30_plugged_in") == "on")
                     and r.text("device_tracker.yard_2019_mx_30_device_tracker") == "home")
        mode = r.text("input_select.ev_charge_mode", "") or ""
        power = r.float("sensor.yard_duosida_mode3_32a_power", 0.0) or 0.0
        soc_est = r.float("sensor.ev_car_soc_estimate", 100.0)
        target = r.float("input_number.ev_target_soc", 80.0) or 80.0
        dep = r.attr_float("input_datetime.ev_trip_departure", "timestamp", 0.0) or 0.0
        trip = r.text("input_boolean.ev_trip_mode") == "on" and dep > t.timestamp()
        effective = 100.0 if (trip and trip_fix) else target
        wants_solar = connected and mode in ("Auto", "Solar only") and (soc_est or 0) < effective
        manual = (mode in ("Now - grid + solar + battery", "Off")
                  and r.text("switch.yard_duosida_mode3_32a_charging") == "on"
                  and (power > 300 or status == "charging"))
        if r.text("input_boolean.ev_grid_charging") == "on":
            request = BatteryRequest.PROTECT
        elif manual:
            request = BatteryRequest.USE
        else:
            request = BatteryRequest.NONE
        return EvDemand(published_at=t, dry_run=False, connected=connected, charging=power > 300,
                        power_w=power, included_in_house_load=True, energy_today_kwh=0.0,
                        battery_request=request, wants_solar=wants_solar, soc_pct=soc_est,
                        effective_target_soc_pct=effective, energy_needed_kwh=0.0, max_power_w=0.0,
                        charge_start=None, deadline=None, reason="replay")

    def evaluate(self, t: datetime, limits: SystemLimits | None = None, trip_fix: bool = True) -> PlanResult:
        self.load(t)
        snapshot = self._solar_reader.snapshot(self.means(), t)
        snapshot = replace(snapshot, sun=self.sun)
        limits = limits or SystemLimits(self.capacity_kwh, 4000.0)
        return self._engine.evaluate(snapshot, self.forecast(), self.demand(t, trip_fix),
                                     self.controls(), self.memory(), limits,
                                     Tariff(1.4, 0.3, "RON"))

    def compare(self) -> list[Slot]:
        result: list[Slot] = []
        for t in self.slots():
            yaml = self.yaml_plan_at(t)
            if yaml is None:
                continue
            ours = self.evaluate(t).plan
            legacy = self.evaluate(t, LEGACY_LIMITS).plan
            yaml_way = self.evaluate(t, LEGACY_LIMITS, trip_fix=False).plan
            result.append(Slot(t, yaml, ours, legacy,
                               yaml_way.targets() == (yaml.setpoint_w, yaml.min_soc),
                               self.demand(t, True).wants_solar != self.demand(t, False).wants_solar))
        return result


def _tz():  # noqa: ANN202
    from tests.fakes.builders import TZ

    return TZ
