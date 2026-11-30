"""SolarLegacyImport: read-only one-time import of the YAML helpers (values from the 11-29 fixture)."""

from __future__ import annotations

from datetime import date, datetime

from custom_components.victron_solar_optimizer.shared.migration.legacy_helper_importer import LegacyHelperImporter
from custom_components.victron_solar_optimizer.shared.services.control_registry import ControlRegistry
from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.migration.solar_legacy_import import SolarLegacyImport
from tests.fakes.builders import TZ
from tests.fakes.fake_hass import FakeHass

HISTORY = ("[[12.0,8.8,14.5,24.7],[12.5,10.8,21.1,23.2],[21.5,13.2,27.4,22.9],[18.1,9.6,19.9,25.8],"
           "[2.7,2.5,14.9,32.9],[1.4,2.0,14.1,26.9],[4.1,1.9,15.0,26.9]]")
TODAY = date(2026, 11, 30)


def hass_with_helpers() -> FakeHass:
    hass = FakeHass()
    hass.states.set("input_number.victron_solar_pv_forecast_scale", "1.64")
    hass.states.set("input_number.victron_solar_consumption_forecast_scale", "0.71")
    hass.states.set("input_text.victron_solar_forecast_history", HISTORY)
    hass.states.set("input_datetime.victron_last_full_charge", "2026-11-29 13:05:41")
    hass.states.set("input_number.ev_house_battery_reserve", "65.0")
    return hass


def values(hass: FakeHass) -> dict:
    return LegacyHelperImporter(StateReader(hass), TZ).read(SolarLegacyImport.HELPERS)  # type: ignore[arg-type]


class TestImport:
    def test_imports_everything(self) -> None:
        hass = hass_with_helpers()
        result = SolarLegacyImport().apply(SolarMemory(), values(hass), TODAY)
        mem = result.memory
        assert mem.migrated and mem.pv_scale == 1.64 and mem.consumption_scale == 0.71
        assert mem.last_full_charge == datetime(2026, 11, 29, 13, 5, 41, tzinfo=TZ)
        assert len(mem.history) == 7 and mem.history[-1].day == date(2026, 11, 29)
        assert mem.history[0].as_legacy() == [12.0, 8.8, 14.5, 24.7]
        assert result.ev_day_reserve_seed == 65.0
        assert hass.services.calls == []                                   # read-only

    def test_runs_once(self) -> None:
        done = SolarMemory(pv_scale=1.2, migrated=True)
        result = SolarLegacyImport().apply(done, values(hass_with_helpers()), TODAY)
        assert result.memory is done and result.ev_day_reserve_seed is None

    def test_missing_helpers_keep_defaults(self) -> None:
        """B22: no last full charge helper -> stays unknown (no forced balancing)."""
        result = SolarLegacyImport().apply(SolarMemory(), values(FakeHass()), TODAY)
        assert result.memory.migrated and result.memory.last_full_charge is None
        assert result.memory.pv_scale == 1.0 and result.ev_day_reserve_seed is None

    def test_scales_clamped_and_bad_history_rows_skipped(self) -> None:
        raw = {"pv_scale": 7.0, "consumption_scale": 0.1, "history": [[1, 2, 3, 4], "x", [1]]}
        mem = SolarLegacyImport().apply(SolarMemory(), raw, TODAY).memory
        assert (mem.pv_scale, mem.consumption_scale, len(mem.history)) == (3.0, 0.5, 1)

    def test_epoch_full_charge_ignored(self) -> None:
        raw = {"last_full_charge": datetime(1970, 1, 1, tzinfo=TZ)}
        assert SolarLegacyImport().apply(SolarMemory(), raw, TODAY).memory.last_full_charge is None

    def test_seed_only_if_unrestored(self) -> None:
        reg = ControlRegistry()
        reg.register("ev_day_battery_reserve", 60)
        reg.set("ev_day_battery_reserve", 70, restored=True)
        assert not reg.seed_if_unrestored("ev_day_battery_reserve", 65.0)
        fresh = ControlRegistry()
        fresh.register("ev_day_battery_reserve", 60)
        fresh.mark_restored("ev_day_battery_reserve")
        assert fresh.seed_if_unrestored("ev_day_battery_reserve", 65.0)
        assert fresh.get("ev_day_battery_reserve") == 65.0


class TestMirrorValues:
    def test_reserve_clamped_into_the_number(self) -> None:
        from custom_components.victron_solar_optimizer.shared.entities.setting_spec import NumberSpec
        spec = NumberSpec("ev_day_battery_reserve", 60, 30, 100, 5, "%")
        mv = SolarLegacyImport.mirror_values
        assert mv({"ev_day_reserve": 70.0}, spec) == {"ev_day_battery_reserve": 70.0}
        assert mv({"ev_day_reserve": 10.0}, spec) == {"ev_day_battery_reserve": 30.0}
        assert mv({}, spec) == {} and mv({"ev_day_reserve": "x"}, spec) == {}
        assert [h.entity_id for h in SolarLegacyImport.MIRROR_HELPERS] == [
            "input_number.ev_house_battery_reserve"]
