"""Replay of two real days: the Python policy vs what the YAML EV controller decided and did.

Every 30 s tick of the charging periods (YAML status not "unplugged", +-10 min) runs the policy on
the recorded states (see replay_harness.py) and compares (decision, target amps) with the YAML
status written by that tick, and the planned charger commands with the charger state changes the
tick caused. Every difference must be listed below with its reason; the lists must stay exact
(a fixed difference must be removed from the list).

INTENDED = a deliberate behaviour change (bug fix). ARTIFACT = the recording cannot show what the
YAML saw or did (state change within ~1 s of the tick, YAML event-triggered re-run, HA restart,
user / charger writes, a YAML call the charger ignored).
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC

import pytest

from tests.ev.replay.replay_harness import FIXTURES, EvReplay, ReplayReport

TRACKER = "INTENDED: car tracker unavailable (car cloud outage) counts as home, so B12 does not stop a real charge"

DECISION_ALLOW: dict[str, dict[str, str]] = {
    "2026-11-29": {},
    "2026-11-22": {
        "11:50:00": TRACKER, "11:50:30": TRACKER, "11:51:00": TRACKER,
        "11:51:30": TRACKER, "11:52:00": TRACKER, "11:52:30": TRACKER,
        "13:12:00": "ARTIFACT: charger entities came back 1 s before the tick (HA restart at 13:11:59)",
        "13:26:30": "ARTIFACT: charger became unavailable 1 s before the tick",
        "13:34:30": "ARTIFACT: HA start-up; charger back at 13:34:17, YAML status lagged until 13:34:45",
        "14:02:00": "ARTIFACT: charger switched itself off 1 s after the tick; the event re-run wrote the status",
        "19:03:30": "ARTIFACT: charger status available -> charging 0.1 s after the tick",
        "19:36:30": "ARTIFACT: charging switch flapping on/off within 2 s of the tick",
    },
}

COMMAND_ALLOW: dict[str, dict[str, str]] = {
    "2026-11-29": {
        "09:39:30": "ARTIFACT: YAML event re-run after switch-on set 9 A (ours: next early tick)",
        "10:16:00": "ARTIFACT: YAML event re-run after switch-on set 9 A (ours: next early tick)",
        "12:20:00": "ARTIFACT: user moved the charger current slider (32 -> 25 A)",
    },
    "2026-11-22": {
        "14:02:00": "ARTIFACT: the charger switched itself off",
        "14:02:30": "ARTIFACT: YAML switch.turn_on refused by the charger (no state change recorded)",
        "19:03:30": "ARTIFACT: charger status flapped at the tick; YAML event re-run switched on",
        "19:46:00": "ARTIFACT: YAML applied the same 25 A reset one tick later (19:46:30)",
    },
}

DAYS = sorted(DECISION_ALLOW)


@pytest.fixture(scope="module")
def reports() -> dict[str, ReplayReport]:
    return {day: EvReplay(FIXTURES / f"{day}.jsonl.gz").run() for day in DAYS}


def _utc(report: ReplayReport, which: str) -> set[str]:
    if which == "decision":
        rows = report.mismatches()
    else:
        rows = [r for r in report.results if r.cmds_ours != r.cmds_yaml]
    return {r.t.astimezone(UTC).strftime("%H:%M:%S") for r in rows}


@pytest.mark.replay
class TestEvReplay:
    @pytest.mark.parametrize("day", DAYS)
    def test_decisions_agree_for_the_large_majority(self, reports: dict[str, ReplayReport], day: str) -> None:
        rep = reports[day]
        assert rep.total > 500
        assert rep.agreed / rep.total >= 0.98, rep.summary()

    @pytest.mark.parametrize("day", DAYS)
    def test_every_decision_difference_is_allow_listed(self, reports: dict[str, ReplayReport], day: str) -> None:
        assert _utc(reports[day], "decision") == set(DECISION_ALLOW[day])

    @pytest.mark.parametrize("day", DAYS)
    def test_every_command_difference_is_allow_listed(self, reports: dict[str, ReplayReport], day: str) -> None:
        rep = reports[day]
        assert sum(1 for r in rep.results if r.cmds_yaml) >= 5        # the comparison is not empty
        assert _utc(rep, "command") == set(COMMAND_ALLOW[day])

    def test_replay_covers_every_decision_kind(self, reports: dict[str, ReplayReport]) -> None:
        seen = Counter(r.ours[0] for rep in reports.values() for r in rep.results)
        for label in ("unplugged", "full", "stop", "grid_start", "grid_adjust", "solar_start",
                      "solar_adjust", "wait_sun"):
            assert seen[label] > 0, label

    @pytest.mark.parametrize("day", DAYS)
    def test_headroom_calculator_matches_yaml_sensor(self, reports: dict[str, ReplayReport], day: str) -> None:
        rep = reports[day]
        assert rep.headroom_checked > 300
        assert rep.headroom_close / rep.headroom_checked >= 0.99
