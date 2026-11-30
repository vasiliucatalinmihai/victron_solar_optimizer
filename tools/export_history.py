"""Exports Home Assistant recorder history (SQLite) for some entities to a JSONL replay fixture.

Usage (run on a COPY of the database, read-only):
    python3 tools/export_history.py --db home-assistant_v2.db \
        --entity sensor.gx_device_pv_power_2 --entity sensor.yard_duosida_mode3_32a_power \
        --start 2026-11-20T00:00:00+02:00 --end 2026-11-21T00:00:00+02:00 \
        --out tests/replay/fixtures/2026-11-20.jsonl

Output lines: {"t", "entity_id", "state", "attributes", "last_changed"} with UTC ISO timestamps,
sorted by time. The state of each entity in effect at ``start`` is included (stamped at ``start``)
so a replay starts with a complete picture. Needs recorder schema with ``states_meta`` (HA >= 2023.4).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class HistoryExporter:
    """Exports Home Assistant recorder history (SQLite) for some entities to a JSONL replay fixture."""

    _ROWS_SQL = """
        SELECT sm.entity_id, s.state, s.last_updated_ts, s.last_changed_ts, sa.shared_attrs
        FROM states s
        JOIN states_meta sm ON sm.metadata_id = s.metadata_id
        LEFT JOIN state_attributes sa ON sa.attributes_id = s.attributes_id
        WHERE sm.entity_id = ? AND s.last_updated_ts >= ? AND s.last_updated_ts < ?
        ORDER BY s.last_updated_ts
    """
    _INITIAL_SQL = """
        SELECT sm.entity_id, s.state, s.last_updated_ts, s.last_changed_ts, sa.shared_attrs
        FROM states s
        JOIN states_meta sm ON sm.metadata_id = s.metadata_id
        LEFT JOIN state_attributes sa ON sa.attributes_id = s.attributes_id
        WHERE sm.entity_id = ? AND s.last_updated_ts < ?
        ORDER BY s.last_updated_ts DESC LIMIT 1
    """

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)

    def rows(self, entity_ids: Sequence[str], start: datetime, end: datetime) -> list[dict[str, Any]]:
        """All exported rows, sorted by time."""
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("start and end must be timezone-aware")
        t0, t1 = start.timestamp(), end.timestamp()
        out: list[dict[str, Any]] = []
        with self._connect() as conn:
            for entity_id in entity_ids:
                initial = conn.execute(self._INITIAL_SQL, (entity_id, t0)).fetchone()
                if initial is not None:
                    out.append(self._row(initial, stamp=t0))
                out.extend(self._row(r) for r in conn.execute(self._ROWS_SQL, (entity_id, t0, t1)))
        out.sort(key=lambda r: (r["t"], r["entity_id"]))
        return out

    def export(self, entity_ids: Sequence[str], start: datetime, end: datetime, out_path: Path | str) -> int:
        """Write the JSONL fixture; returns the number of lines."""
        rows = self.rows(entity_ids, start, end)
        path = Path(out_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return len(rows)

    def _connect(self) -> sqlite3.Connection:
        if not self._db_path.exists():
            raise FileNotFoundError(self._db_path)
        return sqlite3.connect(f"file:{self._db_path}?mode=ro", uri=True)

    @staticmethod
    def _row(r: tuple[Any, ...], stamp: float | None = None) -> dict[str, Any]:
        entity_id, state, updated, changed, attrs = r
        def iso(ts: float | None) -> str | None:
            return datetime.fromtimestamp(ts, UTC).isoformat() if ts is not None else None
        return {
            "t": iso(stamp if stamp is not None else updated),
            "entity_id": entity_id,
            "state": state,
            "attributes": json.loads(attrs) if attrs else {},
            "last_changed": iso(changed if changed is not None else updated),
        }


class ExportCli:
    """Command line front end for HistoryExporter."""

    def run(self, argv: Sequence[str] | None = None) -> int:
        args = self._parser().parse_args(argv)
        entity_ids = list(args.entity or [])
        if args.entities_file:
            entity_ids += [ln.strip() for ln in Path(args.entities_file).read_text().splitlines()
                           if ln.strip() and not ln.startswith("#")]
        if not entity_ids:
            raise SystemExit("no entity ids given (--entity or --entities-file)")
        count = HistoryExporter(args.db).export(
            entity_ids, datetime.fromisoformat(args.start), datetime.fromisoformat(args.end), args.out
        )
        print(f"wrote {count} states to {args.out}")
        return 0

    @staticmethod
    def _parser() -> argparse.ArgumentParser:
        p = argparse.ArgumentParser(description="Export HA recorder history to a JSONL replay fixture")
        p.add_argument("--db", required=True, help="path to home-assistant_v2.db (use a copy)")
        p.add_argument("--entity", action="append", help="entity id (repeatable)")
        p.add_argument("--entities-file", help="file with one entity id per line")
        p.add_argument("--start", required=True, help="ISO datetime with offset")
        p.add_argument("--end", required=True, help="ISO datetime with offset")
        p.add_argument("--out", required=True, help="output .jsonl path")
        return p


if __name__ == "__main__":
    raise SystemExit(ExportCli().run())
