"""Replays the YAML EV controller history through the Python policy and compares the decisions.

For every 30 s tick (the YAML ticks at :00 / :30) the states at the tick feed the real
``EvStateReader``; the controls come from the YAML input_* helpers, the SoC estimate and the
headroom (instantaneous and 5-min mean) from the YAML sensors, so the comparison isolates the
decision logic. The YAML decision is the first ``input_text.ev_controller_status`` write within 1.5 s
after the tick (the tick's own run writes it before the 2 s start delay; a later write in that
window comes from an event-triggered re-run), else the status in effect at the tick (unchanged).
Charger commands are compared only while the charger switch and current limit are available
(YAML calls on an unavailable charger leave no state change in the recorder): current changes
within 3 s, switch changes within 6 s (after the 2 s delay) of the tick.
"""

from __future__ import annotations

import bisect
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

from custom_components.victron_solar_optimizer.ev.domain.models.charge_decision import ChargeDecision
from custom_components.victron_solar_optimizer.ev.domain.models.charge_mode import ChargeMode
from custom_components.victron_solar_optimizer.ev.domain.models.ev_controls import EvControls
from custom_components.victron_solar_optimizer.ev.domain.models.ev_snapshot import EvSnapshot
from custom_components.victron_solar_optimizer.ev.domain.models.policy_input import PolicyInput
from custom_components.victron_solar_optimizer.ev.domain.planning.headroom_calculator import HeadroomCalculator
from custom_components.victron_solar_optimizer.ev.domain.planning.trip_planner import TripPlanner
from custom_components.victron_solar_optimizer.ev.domain.policies.policy_factory import PolicyFactory
from custom_components.victron_solar_optimizer.ev.domain.rules.command_planner import CommandPlanner
from custom_components.victron_solar_optimizer.ev.services.ev_state_reader import EvStateReader
from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from custom_components.victron_solar_optimizer.shared.victron.power_flow_reader import PowerFlowReader
from tests.ev.ev_fakes import CERBO, SETTINGS
from tests.fakes.builders import TZ
from tests.fakes.fake_clock import FakeClock
from tests.fakes.fake_hass import FakeHass
from tests.ev.replay.ev_replay_source import EvReplaySource

FIXTURES = Path(__file__).resolve().parents[2] / "replay" / "fixtures"
STATUS = "input_text.ev_controller_status"
_AMPS = re.compile(r"(-?\d+) A")


def parse_status(text: str | None) -> tuple[str, int | None] | None:
    """YAML status_text -> (decision label, amps); None if not a controller status."""
    if not text:
        return None
    t = text.removeprefix("DRY RUN - ")
    m = _AMPS.search(t)
    amps = int(m.group(1)) if m else None
    for prefix, label in (("Car not plugged in", "unplugged"), ("At target", "full"),
                          ("Stop - ", "stop"), ("Start grid charge", "grid_start"),
                          ("Grid charging", "grid_adjust"), ("Start solar charge", "solar_start"),
                          ("Solar charging", "solar_adjust"), ("Waiting for solar surplus", "wait_sun"),
                          ("Waiting - ", "wait"), ("Off - ", "off")):
        if t.startswith(prefix):
            return label, amps
    return None


@dataclass
class TickResult:
    t: datetime
    yaml: tuple[str, int | None]
    ours: tuple[str, int | None]
    mode: str
    reason: str
    yaml_text: str
    cmds_ours: list[str]
    cmds_yaml: list[str]

    @property
    def agree(self) -> bool:
        return self.yaml == self.ours


@dataclass
class ReplayReport:
    results: list[TickResult] = field(default_factory=list)
    headroom_checked: int = 0
    headroom_close: int = 0

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def agreed(self) -> int:
        return sum(r.agree for r in self.results)

    def mismatches(self) -> list[TickResult]:
        return [r for r in self.results if not r.agree]

    def summary(self) -> Counter[tuple[tuple[str, int | None], tuple[str, int | None]]]:
        return Counter((r.yaml, r.ours) for r in self.mismatches())


class EvReplay:
    """Runs the policy over one fixture day (see module doc)."""

    TICK_WRITE_WINDOW = timedelta(seconds=1.5)   # the tick's own status write lands within ~0.5 s

    def __init__(self, path: Path, step: timedelta = timedelta(seconds=30)) -> None:
        self.source = EvReplaySource(path)
        self.step = step
        self.hass = FakeHass()
        self.clock = FakeClock(self.source.start)
        self.plain = StateReader(self.hass)
        self.reader = EvStateReader(self.hass, SETTINGS, PowerFlowReader(self.plain, CERBO), self.clock)
        self.policies = PolicyFactory()
        self.planner = TripPlanner()
        self.headroom = HeadroomCalculator()
        self.commands = CommandPlanner()
        self._status_history = self.source.history(STATUS)
        self._status_times = [s.last_updated for s in self._status_history]
        self._writes = [(s.last_updated, s.entity_id, s.state)
                        for eid in (SETTINGS.charger_switch, SETTINGS.charger_max_current)
                        for s in self.source.history(eid)]

    # --- inputs --------------------------------------------------------------------------------
    def controls(self) -> EvControls:
        r = self.plain
        dep_raw = r.text("input_datetime.ev_trip_departure")
        departure = None
        if dep_raw:
            departure = datetime.fromisoformat(dep_raw)
            departure = departure.replace(tzinfo=TZ) if departure.tzinfo is None else departure
        return EvControls(
            mode=ChargeMode.from_legacy(r.text("input_select.ev_charge_mode")) or ChargeMode.AUTO,
            target_soc=r.float("input_number.ev_target_soc", 80.0) or 80.0,
            min_soc=r.float("input_number.ev_min_soc", 25.0) or 25.0,
            max_amps=r.int("input_number.ev_max_amps", 25) or 25,
            trip_enabled=bool(r.bool("input_boolean.ev_trip_mode", False)),
            trip_departure=departure,
            grid_charge_tonight=bool(r.bool("input_boolean.ev_grid_charge_tonight", False)),
            grid_target_soc=r.float("input_number.ev_grid_target_soc", 0.0) or 0.0,
            change_interval_min=r.float("input_number.ev_current_change_interval", 3.0) or 3.0,
            dry_run=bool(r.bool("input_boolean.ev_dry_run", False)),
        )

    def snapshot(self, t: datetime) -> EvSnapshot:
        snap = self.reader.snapshot(t)
        return replace(snap, sun_up=self.plain.text("sun.sun") == "above_horizon")

    def yaml_headroom(self) -> float | None:
        return self.plain.float("sensor.ev_solar_headroom")

    def our_headroom(self, snap: EvSnapshot) -> float:
        """HeadroomCalculator with the YAML inputs (share helper, house template, 4000 W inverter)."""
        share = (self.plain.float("input_number.victron_solar_battery_share", 100.0) or 0.0) / 100
        house = self.plain.float("sensor.house_power_without_ev", 500.0)
        return self.headroom.headroom_w(snap.flow, snap.power_w, share, house or 0.0, 4000.0)

    # --- run -----------------------------------------------------------------------------------
    def decide(self, t: datetime) -> tuple[ChargeDecision, EvSnapshot, EvControls, PolicyInput]:
        self.hass.states.replace_all(self.source.states_at(t).values())
        self.clock.set(t)
        controls = self.controls()
        snap = self.snapshot(t)
        soc = self.plain.float("sensor.ev_car_soc_estimate", 0.0)
        trip = None
        if controls.trip_active(t) and controls.trip_departure is not None:
            max_a = min(max(controls.max_amps, snap.limit_min_a), snap.limit_max_a)
            trip = self.planner.plan(soc or 0.0, controls.trip_departure,
                                     self.plain.float("input_number.ev_car_max_amps_low"),
                                     self.plain.float("input_number.ev_car_max_amps_high"),
                                     max_a, snap.volts, snap.phases, SETTINGS.capacity_kwh)
        inp = PolicyInput(now=t, snapshot=snap, controls=controls, budget=None, soc_est=soc, trip=trip,
                          headroom_w=self.plain.float("sensor.ev_solar_headroom", 0.0) or 0.0,
                          headroom5_w=self.plain.float("sensor.ev_solar_headroom_5_min_mean", 0.0) or 0.0)
        return self.policies.for_mode(controls.mode).decide(inp), snap, controls, inp

    def yaml_writes(self, t: datetime) -> list[str]:
        """Charger state changes caused by the tick's run (current <= 3 s, switch <= 6 s)."""
        out = []
        for at, eid, state in sorted(self._writes):
            if eid == SETTINGS.charger_switch and t < at <= t + timedelta(seconds=6):
                if state in ("on", "off"):
                    out.append(f"switch={state}")
            elif eid == SETTINGS.charger_max_current and t < at <= t + timedelta(seconds=3):
                    try:
                        out.append(f"set_current={int(float(state))}")
                    except ValueError:
                        continue
        return out

    def charging_ticks(self, margin: int = 20) -> list[tuple[datetime, str, tuple[str, int | None]]]:
        """Ticks of the charging periods: the YAML status is not "unplugged", +- ``margin`` ticks
        (10 min) so the plug-in / unplug transitions are included."""
        start = self.source.start.replace(second=0, microsecond=0)
        ticks = []
        for t in self.source.ticks(self.step, start=start):
            text = self.yaml_status(t)
            parsed = parse_status(text)
            if parsed is not None:
                ticks.append((t, text or "", parsed))
        active = [i for i, (_, _, p) in enumerate(ticks) if p[0] != "unplugged"]
        keep: set[int] = set()
        for i in active:
            keep.update(range(max(i - margin, 0), min(i + margin + 1, len(ticks))))
        return [ticks[i] for i in sorted(keep)]

    def run(self) -> ReplayReport:
        report = ReplayReport()
        for t, yaml_text, parsed in self.charging_ticks():
            decision, snap, controls, _ = self.decide(t)
            hy = self.yaml_headroom()
            if hy is not None and snap.flow.is_complete:
                report.headroom_checked += 1
                report.headroom_close += abs(self.our_headroom(snap) - hy) <= 50
            interval = timedelta(minutes=controls.change_interval_min)
            available = (self.plain.text(SETTINGS.charger_switch) in ("on", "off")
                         and snap.limit_a is not None)
            ours_cmds = ([] if controls.mode is ChargeMode.OFF or controls.dry_run or not available
                         else [c.describe() for c in self.commands.commands(decision, snap, interval, t)])
            yaml_cmds = self.yaml_writes(t) if available else []
            report.results.append(TickResult(
                t=t, yaml=parsed, ours=(decision.legacy_label, self._amps(decision, snap)),
                mode=controls.mode.value, reason=decision.reason, yaml_text=yaml_text or "",
                cmds_ours=ours_cmds, cmds_yaml=yaml_cmds))
        return report

    def yaml_status(self, t: datetime) -> str | None:
        """First status write in (t, t + 1.5 s], else the status in effect at t."""
        i = bisect.bisect_right(self._status_times, t)
        history = self._status_history
        if i < len(history) and history[i].last_updated <= t + self.TICK_WRITE_WINDOW:
            return history[i].state
        return history[i - 1].state if i else None

    @staticmethod
    def _amps(decision: ChargeDecision, snap: EvSnapshot) -> int | None:
        """Amps as the YAML status shows them (GRID / SOLAR: target; others: none)."""
        if decision.legacy_label in ("grid_start", "grid_adjust", "solar_start", "solar_adjust"):
            return decision.target_amps
        return None
