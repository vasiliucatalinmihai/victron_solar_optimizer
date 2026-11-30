"""ReplaySource and HistoryExporter round trip on a tiny recorder-schema SQLite database."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from tests.fakes.fake_hass import FakeHass
from tests.replay.replay_source import ReplaySource
from tools.export_history import HistoryExporter

T = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)


class RecorderDbBuilder:
    """Creates the minimal recorder tables HistoryExporter reads."""

    def __init__(self, path: Path) -> None:
        self._conn = sqlite3.connect(path)
        self._conn.executescript("""
            CREATE TABLE states_meta (metadata_id INTEGER PRIMARY KEY, entity_id TEXT);
            CREATE TABLE state_attributes (attributes_id INTEGER PRIMARY KEY, shared_attrs TEXT);
            CREATE TABLE states (state_id INTEGER PRIMARY KEY, metadata_id INTEGER, state TEXT,
                attributes_id INTEGER, last_updated_ts REAL, last_changed_ts REAL);
        """)
        self._meta: dict[str, int] = {}

    def add(self, entity_id: str, state: str, at: datetime, attrs: dict | None = None) -> None:
        if entity_id not in self._meta:
            cur = self._conn.execute("INSERT INTO states_meta (entity_id) VALUES (?)", (entity_id,))
            self._meta[entity_id] = int(cur.lastrowid or 0)
        attr_id = None
        if attrs:
            attr_id = self._conn.execute("INSERT INTO state_attributes (shared_attrs) VALUES (?)",
                                         (json.dumps(attrs),)).lastrowid
        self._conn.execute(
            "INSERT INTO states (metadata_id, state, attributes_id, last_updated_ts, last_changed_ts)"
            " VALUES (?, ?, ?, ?, ?)", (self._meta[entity_id], state, attr_id, at.timestamp(), None))

    def close(self) -> None:
        self._conn.commit()
        self._conn.close()


class TestReplayTools:
    def test_export_then_replay(self, tmp_path: Path) -> None:
        db = tmp_path / "ha.db"
        b = RecorderDbBuilder(db)
        b.add("sensor.pv", "100", T - timedelta(hours=1), {"unit_of_measurement": "W"})
        b.add("sensor.pv", "2000", T + timedelta(minutes=5), {"unit_of_measurement": "W"})
        b.add("sensor.ev", "1.5", T + timedelta(minutes=10), {"unit_of_measurement": "kW"})
        b.add("sensor.pv", "9999", T + timedelta(hours=5))
        b.add("sensor.other", "1", T + timedelta(minutes=1))
        b.close()

        out = tmp_path / "fx.jsonl"
        n = HistoryExporter(db).export(["sensor.pv", "sensor.ev"], T, T + timedelta(hours=1), out)
        assert n == 3  # initial pv at T, pv at +5, ev at +10

        src = ReplaySource(out)
        assert src.entity_ids == ["sensor.ev", "sensor.pv"]
        assert src.states_at(T)["sensor.pv"].state == "100"
        assert "sensor.ev" not in src.states_at(T + timedelta(minutes=9))

        hass = FakeHass()
        hass.states.replace_all(src.states_at(T + timedelta(minutes=10)).values())
        reader = StateReader(hass)
        assert reader.power_w("sensor.pv") == 2000 and reader.power_w("sensor.ev") == 1500

        ticks = list(src.ticks(timedelta(minutes=5)))
        assert ticks[0] == T and ticks[-1] == T + timedelta(minutes=10) and len(ticks) == 3
