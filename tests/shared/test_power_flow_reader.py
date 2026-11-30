"""PowerFlowReader: phase sums, MPPT sums, missing values."""

from __future__ import annotations

from datetime import timedelta

from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from custom_components.victron_solar_optimizer.shared.victron.cerbo_entity_map import CerboEntityMap
from custom_components.victron_solar_optimizer.shared.victron.cerbo_entity_role import CerboEntityRole as R
from custom_components.victron_solar_optimizer.shared.victron.power_flow_reader import PowerFlowReader
from tests.fakes.builders import T0
from tests.fakes.fake_hass import FakeHass


def setup() -> tuple[FakeHass, PowerFlowReader]:
    cerbo = CerboEntityMap(portal_id="abc", entities={
        R.GRID_POWER_L1: ("sensor.g1",), R.GRID_POWER_L2: ("sensor.g2",), R.GRID_POWER_L3: ("sensor.g3",),
        R.CONSUMPTION_L1: ("sensor.c1",), R.PV_POWER: ("sensor.pv",), R.BATTERY_SOC: ("sensor.soc",),
        R.BATTERY_POWER: ("sensor.bat",),
        R.MPPT_YIELD_TODAY: ("sensor.y1", "sensor.y2"),
        R.MPPT_YIELD_YESTERDAY: ("sensor.yy1", "sensor.yy2"),
    })
    hass = FakeHass()
    return hass, PowerFlowReader(StateReader(hass), cerbo)


class TestPowerFlowReader:
    def test_read_sums_phases(self) -> None:
        hass, pfr = setup()
        for eid, v in {"sensor.g1": 100, "sensor.g2": -50, "sensor.g3": "unavailable",
                       "sensor.c1": 900, "sensor.pv": 3000, "sensor.soc": 55, "sensor.bat": -400}.items():
            hass.states.set(eid, v)
        flow = pfr.read(T0)
        assert (flow.grid_w, flow.consumption_w, flow.pv_w) == (50, 900, 3000)
        assert flow.battery_soc_pct == 55 and flow.battery_w == -400
        assert flow.battery_discharge_w == 400 and flow.import_w == 50 and flow.export_w == 0
        assert flow.is_complete and flow.at == T0

    def test_unavailable_values_are_none(self) -> None:
        _, pfr = setup()
        flow = pfr.read(T0)
        assert flow.grid_w is None and flow.pv_w is None and not flow.is_complete

    def test_mppt_yields(self) -> None:
        hass, pfr = setup()
        hass.states.set("sensor.y1", 4.5, {"unit_of_measurement": "kWh"})
        hass.states.set("sensor.y2", 1500, {"unit_of_measurement": "Wh"})
        hass.states.set("sensor.yy1", 7, at=T0)
        hass.states.set("sensor.yy2", 3, at=T0 + timedelta(hours=1))
        assert pfr.mppt_yield_today_kwh() == 6.0
        assert pfr.mppt_yield_yesterday_kwh() == 10
        assert pfr.mppt_yield_yesterday_changed_at() == T0 + timedelta(hours=1)
