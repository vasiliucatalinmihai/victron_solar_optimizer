"""Replays two real days of the YAML installation through the Solar PlanEngine and compares the writes.

For every 15-min slot while the sun is up where the YAML produced a plan event, the inputs are
rebuilt from the recorder fixture (see solar_replay_harness) and our (setpoint, min SoC) is compared
with the YAML's. A difference is accepted only when it is in ALLOWED (intended bug fix, with the
reason) or classified automatically:
- B18: our plan uses the BMS capacity (15.92 kWh) instead of the hardcoded 16 kWh; the slot
  matches when run with the YAML's 16 kWh / 4000 W;
- B2: the car is in trip mode, EV's effective target (100 %) changes wants_solar.
Results on the fixtures (2026-11-30): 2026-11-22 29/29 slots, 2026-11-29 35/35 slots; no
allow-listed slot differences. Off-slot (EV-triggered) YAML plans: 67/67 and 15/16, the one
difference is a same-second race in the YAML (allow-listed below).
"""

from __future__ import annotations

from datetime import datetime

import pytest

from custom_components.victron_solar_optimizer.solar.domain.models.plan_mode import PlanMode
from tests.solar.replay.solar_replay_harness import LEGACY_LIMITS, Slot, SolarReplay

pytestmark = pytest.mark.replay

DAYS = ("2026-11-22.jsonl.gz", "2026-11-29.jsonl.gz")

# (fixture, local HH:MM:SS) -> why our plan intentionally differs from the YAML
ALLOWED: dict[tuple[str, str], str] = {}
ALLOWED_EVENTS: dict[tuple[str, str], str] = {
    ("2026-11-29.jsonl.gz", "14:15:39"): (
        "same-second race in the YAML: its first plan run read input_boolean.ev_grid_charging just "
        "before the EV controller turned it off (mode -> Now + battery); the second YAML plan of "
        "the same second wrote ev_free 30 W / 20 %, which is what we plan"),
}
MIN_SLOT_AGREEMENT = 0.95
MIN_EVENT_AGREEMENT = 0.9


@pytest.fixture(scope="module", params=DAYS)
def replay(request: pytest.FixtureRequest) -> SolarReplay:
    return SolarReplay(request.param)


@pytest.fixture(scope="module")
def slots(replay: SolarReplay) -> list[Slot]:
    return replay.compare()


def _name(replay: SolarReplay) -> str:
    return replay.source._path.name  # noqa: SLF001 - fixture file name for the allow-list


def _explained(replay: SolarReplay, slot: Slot) -> str | None:
    key = (_name(replay), slot.at.strftime("%H:%M:%S"))
    if key in ALLOWED:
        return ALLOWED[key]
    if slot.legacy_matches:
        return "B18: real battery capacity instead of 16 kWh"
    if slot.trip_target_differs and slot.yaml_target_mode:
        return "B2: trip mode target 100 % (EV effective_target_soc_pct)"
    return None


class TestSolarReplay:
    def test_fixture_has_daylight_slots(self, replay: SolarReplay, slots: list[Slot]) -> None:
        assert replay.sun.duration.total_seconds() > 8 * 3600
        assert len(slots) >= 25

    def test_setpoint_and_min_soc_agree_with_yaml(self, replay: SolarReplay, slots: list[Slot]) -> None:
        unexplained = [
            f"{s.at:%H:%M} yaml {s.yaml.setpoint_w}/{s.yaml.min_soc} ({s.yaml.text}) "
            f"ours {s.ours.mode.value} {s.ours.setpoint_w}/{s.ours.min_soc_pct}"
            for s in slots if not s.matches and _explained(replay, s) is None
        ]
        agreement = sum(s.matches for s in slots) / len(slots)
        assert unexplained == []
        assert agreement >= MIN_SLOT_AGREEMENT

    def test_forecast_factor_k_matches_yaml(self, slots: list[Slot], replay: SolarReplay) -> None:
        for s in slots:
            k = replay.evaluate(s.at).ctx.metrics.k
            assert k == pytest.approx(float(s.yaml.attrs["forecast_factor"]), abs=0.011), s.at

    def test_battery_share_close_to_yaml(self, slots: list[Slot], replay: SolarReplay) -> None:
        """Share differs slightly (sun times from sun.sun transitions, 15.92 vs 16 kWh)."""
        close = 0
        for s in slots:
            share = replay.evaluate(s.at, LEGACY_LIMITS).ctx.metrics.share * 100
            close += abs(share - float(s.yaml.attrs["battery_share"])) <= 6
        assert close / len(slots) >= 0.9

    def test_modes_seen(self, slots: list[Slot]) -> None:
        modes = {s.ours.mode for s in slots}
        assert PlanMode.NORMAL in modes
        assert modes & {PlanMode.EXPORT, PlanMode.EV_GRID}

    def test_off_slot_yaml_plans_agree(self, replay: SolarReplay) -> None:
        """EV-triggered YAML plans (any second) with YAML-identical inputs (16 kWh, no trip fix)."""
        total = ok = 0
        bad: list[str] = []
        for p in replay._plans:  # noqa: SLF001
            if not replay.sun.contains(p.at) or (p.at.second == 0 and p.at.minute % 15 == 0):
                continue
            total += 1
            ours = replay.evaluate(p.at, LEGACY_LIMITS, trip_fix=False).plan
            if ours.targets() == (p.setpoint_w, p.min_soc):
                ok += 1
            elif (_name(replay), p.at.strftime("%H:%M:%S")) not in ALLOWED_EVENTS:
                bad.append(f"{p.at:%H:%M:%S} yaml {p.setpoint_w}/{p.min_soc} ours {ours.targets()}")
        assert bad == []
        if total:
            assert ok / total >= MIN_EVENT_AGREEMENT


def test_allow_list_keys_are_well_formed() -> None:
    for name, hhmmss in (*ALLOWED, *ALLOWED_EVENTS):
        assert name in DAYS
        datetime.strptime(hhmmss, "%H:%M:%S")
