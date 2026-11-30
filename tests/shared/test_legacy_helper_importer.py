"""LegacyHelperImporter: parsers, skips missing/unavailable/unparsable, read-only."""

from __future__ import annotations

from datetime import datetime

from custom_components.victron_solar_optimizer.shared.migration.legacy_helper import LegacyHelper
from custom_components.victron_solar_optimizer.shared.migration.legacy_helper_importer import LegacyHelperImporter
from custom_components.victron_solar_optimizer.shared.migration.legacy_parser import LegacyParser as LP
from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from tests.fakes.builders import TZ
from tests.fakes.fake_hass import FakeHass


class TestLegacyHelperImporter:
    def test_reads_and_parses(self) -> None:
        hass = FakeHass()
        hass.states.set("input_number.scale", "1.23")
        hass.states.set("input_number.amps", "16.7")
        hass.states.set("input_text.hist", "[1, 2.5, 3]")
        hass.states.set("input_datetime.full", "2026-11-20 14:05:00")
        hass.states.set("input_select.mode", "Solar only")
        hass.states.set("input_text.bad", "{not json")
        hass.states.set("input_number.gone", "unavailable")
        helpers = [
            LegacyHelper("input_number.scale", "pv_scale", LP.FLOAT),
            LegacyHelper("input_number.amps", "amps", LP.INT),
            LegacyHelper("input_text.hist", "history", LP.JSON_LIST),
            LegacyHelper("input_datetime.full", "last_full", LP.DATETIME),
            LegacyHelper("input_select.mode", "mode", LP.STATE),
            LegacyHelper("input_text.bad", "bad", LP.JSON_LIST),
            LegacyHelper("input_number.gone", "gone", LP.FLOAT),
            LegacyHelper("input_number.missing", "missing", LP.FLOAT),
        ]
        values = LegacyHelperImporter(StateReader(hass), TZ).read(helpers)
        assert values == {
            "pv_scale": 1.23,
            "amps": 16,
            "history": [1, 2.5, 3],
            "last_full": datetime(2026, 11, 20, 14, 5, tzinfo=TZ),
            "mode": "Solar only",
        }
        assert hass.services.calls == []

    def test_json_list_rejects_objects(self) -> None:
        hass = FakeHass()
        hass.states.set("input_text.obj", '{"a": 1}')
        assert LegacyHelperImporter(StateReader(hass)).read(
            [LegacyHelper("input_text.obj", "x", LP.JSON_LIST)]) == {}
