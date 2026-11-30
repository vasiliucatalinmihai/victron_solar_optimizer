"""Replays a recorder history fixture (JSONL from tools/export_history.py) as point-in-time states.

Each line: ``{"t": ISO datetime, "entity_id": str, "state": str, "attributes": {...}}`` (optional
``"last_changed"``). ``states_at(t)`` returns the latest state of every entity at or before ``t`` as
``FakeState`` objects, so ``FakeHass().states.replace_all(source.states_at(t).values())`` feeds a
real ``StateReader``.
"""

from __future__ import annotations

import gzip

import bisect
import json
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

from tests.fakes.fake_state import FakeState


class ReplaySource:
    """Replays a recorder history fixture (JSONL) as point-in-time states."""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._times: dict[str, list[datetime]] = {}
        self._states: dict[str, list[FakeState]] = {}
        self._load()

    @property
    def entity_ids(self) -> list[str]:
        return sorted(self._states)

    @property
    def start(self) -> datetime:
        return min(times[0] for times in self._times.values())

    @property
    def end(self) -> datetime:
        return max(times[-1] for times in self._times.values())

    def states_at(self, t: datetime) -> dict[str, FakeState]:
        """Latest state of every entity at or before ``t`` (entities not yet seen are absent)."""
        result: dict[str, FakeState] = {}
        for entity_id, times in self._times.items():
            i = bisect.bisect_right(times, t)
            if i:
                result[entity_id] = self._states[entity_id][i - 1]
        return result

    def history(self, entity_id: str) -> list[FakeState]:
        return list(self._states.get(entity_id, []))

    def ticks(self, step: timedelta, start: datetime | None = None,
              end: datetime | None = None) -> Iterator[datetime]:
        """Evenly spaced instants from ``start`` (default: first sample) to ``end`` inclusive."""
        if step <= timedelta(0):
            raise ValueError("step must be positive")
        t = start or self.start
        stop = end or self.end
        while t <= stop:
            yield t
            t += step

    def _load(self) -> None:
        rows: list[FakeState] = []
        opener = gzip.open if self._path.suffix == ".gz" else open
        with opener(self._path, "rt", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                raw = json.loads(line)
                t = datetime.fromisoformat(raw["t"])
                changed = raw.get("last_changed")
                rows.append(FakeState(
                    entity_id=raw["entity_id"],
                    state=str(raw["state"]),
                    attributes=dict(raw.get("attributes") or {}),
                    last_changed=datetime.fromisoformat(changed) if changed else t,
                    last_updated=t,
                    last_reported=t,
                ))
        rows.sort(key=lambda s: (s.entity_id, s.last_updated))
        for st in rows:
            self._times.setdefault(st.entity_id, []).append(st.last_updated)  # type: ignore[arg-type]
            self._states.setdefault(st.entity_id, []).append(st)
