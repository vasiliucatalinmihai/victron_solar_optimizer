"""EvLegacyImport: memory import (once, read-only) and control seeding only when not restored."""

from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.victron_solar_optimizer.ev.domain.models.ev_memory import EvMemory
from custom_components.victron_solar_optimizer.ev.migration.ev_legacy_import import EvLegacyImport as L
from custom_components.victron_solar_optimizer.shared.migration.legacy_helper_importer import (
    LegacyHelperImporter,
)
from custom_components.victron_solar_optimizer.shared.services.control_registry import ControlRegistry
from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from tests.fakes.builders import TZ
from tests.fakes.fake_hass import FakeHass

NOW = datetime(2026, 11, 29, 20, 0, tzinfo=TZ)


def hass_with_helpers() -> FakeHass:
    hass = FakeHass()
    for eid, state in {
        "input_number.ev_car_max_amps_low": "16.1", "input_number.ev_car_max_amps_high": "12.9",
        "input_text.ev_usage_history": "[3.0, 0.0, 12.5]", "input_number.ev_car_soc": "75.0",
        "input_number.ev_soc_used_today": "4.0", "input_number.ev_session_energy": "3.2",
        "input_number.ev_soc_reference_energy": "1.4",
        "input_select.ev_charge_mode": "Now - grid + solar + battery", "input_number.ev_target_soc": "90.0",
        "input_number.ev_min_soc": "25.0", "input_number.ev_max_amps": "40",
        "input_number.ev_grid_target_soc": "67.0", "input_number.ev_current_change_interval": "3.0",
        "input_boolean.ev_trip_mode": "on", "input_datetime.ev_trip_departure": "2026-11-30 10:30:00",
        "input_boolean.ev_dry_run": "off",
    }.items():
        hass.states.set(eid, state, at=NOW - timedelta(hours=2))
    return hass


class TestEvLegacyImport:
    def test_memory_import(self) -> None:
        hass = hass_with_helpers()
        reader = StateReader(hass)
        values = LegacyHelperImporter(reader, TZ).read(L.HELPERS)
        m = L.apply(EvMemory(), values, reader.last_changed(L.CAR_SOC))
        assert (m.amps_low, m.amps_high, m.usage_history) == (16.1, 12.9, [3.0, 0.0, 12.5])
        assert m.last_real_soc == 75.0 and m.last_real_soc_at == NOW - timedelta(hours=2)
        assert round(m.kwh_since_soc, 3) == 1.8 and m.used_today_pct == 4.0 and m.migrated
        assert hass.services.calls == []                                   # read-only

    def test_not_learned_and_missing(self) -> None:
        m = L.apply(EvMemory(), {"amps_low": 3.0, "last_real_soc": 0.0}, None)
        assert m.amps_low is None and m.last_real_soc is None and m.migrated

    def test_control_seeds(self) -> None:
        values = LegacyHelperImporter(StateReader(hass_with_helpers()), TZ).read(L.CONTROL_HELPERS)
        seeds = L.control_seeds(values)
        assert seeds == {"charge_mode": "now_battery", "target_soc": 90.0, "min_soc": 25.0,
                         "max_amps": 32.0, "grid_target_soc": 67.0, "current_change_interval": 3.0,
                         "trip_mode": True, "trip_departure": datetime(2026, 11, 30, 10, 30, tzinfo=TZ)}
        assert "ev_dry_run" not in seeds

    def test_seed_only_unrestored(self) -> None:
        reg = ControlRegistry()
        reg.register("charge_mode", "auto")
        reg.register("target_soc", 80)
        reg.set("target_soc", 85, restored=True)
        assert L.seed(reg, {"charge_mode": "now_battery", "target_soc": 90.0}) == ["charge_mode"]
        assert (reg.get("charge_mode"), reg.get("target_soc")) == ("now_battery", 85)
