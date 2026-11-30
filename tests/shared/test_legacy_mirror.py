"""LegacyMirror: in dry run the controls follow the YAML helpers; never with dry run off."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from custom_components.victron_solar_optimizer.ev.migration.ev_legacy_import import EvLegacyImport
from custom_components.victron_solar_optimizer.shared.migration.legacy_helper_importer import LegacyHelperImporter
from custom_components.victron_solar_optimizer.shared.migration.legacy_mirror import LegacyMirror
from custom_components.victron_solar_optimizer.shared.services.control_registry import ControlRegistry
from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from tests.fakes.builders import TZ
from tests.fakes.fake_hass import FakeHass


def setup(dry_run: bool = True) -> tuple[FakeHass, ControlRegistry, LegacyMirror]:
    hass = FakeHass()
    reg = ControlRegistry()
    for key, default in (("ev_dry_run", dry_run), ("charge_mode", "now_battery"), ("target_soc", 90.0),
                         ("trip_mode", True), ("grid_target_soc", 67.0)):
        reg.register(key, default)
        reg.mark_restored(key)
    mirror = LegacyMirror(LegacyHelperImporter(StateReader(hass), TZ), EvLegacyImport.MIRROR_HELPERS,
                          EvLegacyImport.control_seeds, reg, lambda: bool(reg.get("ev_dry_run")), "ev")
    return hass, reg, mirror


class TestLegacyMirror:
    def test_follows_helpers_in_dry_run(self) -> None:
        hass, reg, mirror = setup()
        hass.states.set("input_select.ev_charge_mode", "Auto")
        hass.states.set("input_boolean.ev_trip_mode", "off")
        hass.states.set("input_number.ev_target_soc", "80.0")
        assert sorted(mirror.sync()) == ["charge_mode", "target_soc", "trip_mode"]
        assert (reg.get("charge_mode"), reg.get("trip_mode"), reg.get("target_soc")) == ("auto", False, 80.0)
        assert mirror.sync() == []                                   # nothing changed

    def test_grid_target_not_mirrored(self) -> None:
        hass, reg, mirror = setup()
        hass.states.set("input_number.ev_grid_target_soc", "42")
        mirror.sync()
        assert reg.get("grid_target_soc") == 67.0
        assert "input_number.ev_grid_target_soc" not in mirror.entity_ids

    def test_nothing_with_dry_run_off(self) -> None:
        hass, reg, mirror = setup(dry_run=False)
        hass.states.set("input_select.ev_charge_mode", "Auto")
        assert mirror.sync() == [] and reg.get("charge_mode") == "now_battery"

    def test_unknown_keys_and_unavailable_helpers_skipped(self) -> None:
        hass, reg, _ = setup()

        def convert(_values: Mapping[str, Any]) -> dict[str, Any]:
            return {"not_registered": 1}

        mirror = LegacyMirror(LegacyHelperImporter(StateReader(hass), TZ), EvLegacyImport.MIRROR_HELPERS,
                              convert, reg, lambda: True, "ev")
        hass.states.set("input_select.ev_charge_mode", "unavailable")
        assert mirror.sync() == []


class TestScheduledNotOverwritten:
    def test_scheduled_mode_kept_other_settings_follow(self) -> None:
        seeds = EvLegacyImport.mirror_seeds({"charge_mode": "Auto", "target_soc": 80.0}, "scheduled")
        assert seeds == {"target_soc": 80.0}
        assert EvLegacyImport.mirror_seeds({"charge_mode": "Auto"}, "now_grid") == {"charge_mode": "auto"}
