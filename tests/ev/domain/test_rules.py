"""Hysteresis, rate limiter, current adjuster, command planner and the start retry guard."""

from __future__ import annotations

from datetime import timedelta

from custom_components.victron_solar_optimizer.ev.domain.models.charge_action import ChargeAction as A
from custom_components.victron_solar_optimizer.ev.domain.models.charge_decision import ChargeDecision
from custom_components.victron_solar_optimizer.ev.domain.models.charger_command import ChargerCommand as C
from custom_components.victron_solar_optimizer.ev.domain.models.decision_kind import DecisionKind as K
from custom_components.victron_solar_optimizer.ev.domain.rules.command_planner import CommandPlanner
from custom_components.victron_solar_optimizer.ev.domain.rules.current_adjuster import CurrentAdjuster
from custom_components.victron_solar_optimizer.ev.domain.rules.hysteresis import Hysteresis
from custom_components.victron_solar_optimizer.ev.domain.rules.rate_limiter import RateLimiter
from custom_components.victron_solar_optimizer.ev.domain.rules.start_retry_guard import StartRetryGuard
from tests.ev.ev_builders import T0, snapshot

MIN = timedelta(minutes=1)


class TestHysteresis:
    def test_start(self) -> None:
        h = Hysteresis()
        assert h.should_start(1600, 5 * MIN)
        assert not h.should_start(1599.9, 60 * MIN)
        assert h.should_start(5000, 5 * MIN - timedelta(seconds=2))      # 4.97 min rounds to 5.0
        assert not h.should_start(5000, 5 * MIN - timedelta(seconds=4))  # 4.93 min -> 4.9

    def test_stop(self) -> None:
        h = Hysteresis()
        assert h.should_stop(1099, 10 * MIN)
        assert not h.should_stop(1100, 60 * MIN)
        assert not h.should_stop(0, 10 * MIN - timedelta(seconds=4))


class TestRateLimiter:
    def test_interval_except_start(self) -> None:
        r = RateLimiter()
        assert not r.allow(T0, T0 - 2 * MIN, 3 * MIN, is_start=False)
        assert r.allow(T0, T0 - 3 * MIN, 3 * MIN, is_start=False)
        assert r.allow(T0, T0 - 3 * MIN + timedelta(seconds=1), 3 * MIN, is_start=False)  # YAML rounding
        assert not r.allow(T0, T0 - 3 * MIN + timedelta(seconds=4), 3 * MIN, is_start=False)
        assert r.allow(T0, T0 - timedelta(seconds=1), 3 * MIN, is_start=True)
        assert r.allow(T0, None, 3 * MIN, is_start=False)


class TestCurrentAdjuster:
    a = CurrentAdjuster()

    def test_start_value(self) -> None:
        assert self.a.solar_start(1600, 230, 1, 6, 25) == 6
        assert self.a.solar_start(3000, 230, 1, 6, 25) == 13
        assert self.a.solar_start(10000, 230, 1, 6, 25) == 25
        assert self.a.solar_start(-100, 230, 1, 6, 25) == 6

    def test_ramp_deadband_drop(self) -> None:
        assert self.a.adjust(10, 230 * 20, 230, 1, 6, 25) == 13   # +3 max ramp
        assert self.a.adjust(10, 230 * 12, 230, 1, 6, 25) == 12   # +2 allowed
        assert self.a.adjust(10, 230 * 11, 230, 1, 6, 25) == 10   # +1 deadband
        assert self.a.adjust(10, 230 * 9, 230, 1, 6, 25) == 10    # -1 deadband
        assert self.a.adjust(10, 230 * 8, 230, 1, 6, 25) == 8     # -2 straight down
        assert self.a.adjust(20, 0, 230, 1, 6, 25) == 6           # straight down to min

    def test_phases_and_clamp(self) -> None:
        assert self.a.adjust(6, 3 * 230 * 9, 230, 3, 6, 16) == 9
        assert self.a.adjust(30, 230 * 30, 230, 1, 6, 16) == 16   # limit above max -> max
        assert self.a.target_amps(10, 230 * 20, 230, 1, max_a=25) == 13


class TestCommandPlanner:
    p = CommandPlanner()
    I = 3 * MIN

    def dec(self, action: A, amps: int | None, kind: K = K.SOLAR) -> ChargeDecision:
        return ChargeDecision(kind, action, amps, "x")

    def test_start_sets_current_then_switches_on(self) -> None:
        snap = snapshot(limit_a=10, limit_changed_at=T0)
        assert self.p.commands(self.dec(A.START, 7), snap, self.I, T0) == [C.set_current(7), C.switch(True)]
        assert self.p.commands(self.dec(A.START, 10), snap, self.I, T0) == [C.switch(True)]

    def test_adjust_rate_limited(self) -> None:
        young = snapshot(switch_on=True, limit_a=10, limit_changed_at=T0 - 2 * MIN)
        assert self.p.commands(self.dec(A.ADJUST, 13), young, self.I, T0) == []
        old = snapshot(switch_on=True, limit_a=10, limit_changed_at=T0 - 3 * MIN)
        assert self.p.commands(self.dec(A.ADJUST, 13), old, self.I, T0) == [C.set_current(13)]

    def test_stop_only_when_on(self) -> None:
        assert self.p.commands(self.dec(A.STOP, None), snapshot(switch_on=True), self.I, T0) == [C.switch(False)]
        assert self.p.commands(self.dec(A.STOP, None), snapshot(switch_on=False), self.I, T0) == []

    def test_none_and_below_min(self) -> None:
        assert self.p.commands(self.dec(A.NONE, None), snapshot(), self.I, T0) == []
        assert self.p.commands(self.dec(A.ADJUST, 5), snapshot(switch_on=True), self.I, T0) == []

    def test_describe(self) -> None:
        assert C.set_current(16).describe() == "set_current=16"
        assert C.switch(True).describe() == "switch=on"
        assert C.autostart(False).describe() == "autostart=off"


class TestStartRetryGuard:
    def test_three_attempts_then_fault_once(self) -> None:
        g = StartRetryGuard()
        for i in range(3):
            g.observe(T0 + i * MIN, switch_on=False, wants_start=True)
            assert g.allow(T0 + i * MIN)
            g.record_attempt(T0 + i * MIN)
            assert i == 2 or not g.allow(T0 + i * MIN + timedelta(seconds=24))  # spacing 25 s
        assert g.faulted and not g.allow(T0)
        assert g.take_new_fault() and not g.take_new_fault()

    def test_switch_on_or_no_start_resets(self) -> None:
        g = StartRetryGuard()
        g.record_attempt(T0)
        g.record_attempt(T0)
        g.observe(T0, switch_on=True, wants_start=True)
        assert g.attempts == 0
        for _ in range(3):
            g.record_attempt(T0)
        g.observe(T0, switch_on=False, wants_start=False)
        assert not g.faulted

    def test_fault_retried_after_30_min(self) -> None:
        g = StartRetryGuard()
        for _ in range(3):
            g.record_attempt(T0)
        g.observe(T0 + 29 * MIN, switch_on=False, wants_start=True)
        assert g.faulted
        g.observe(T0 + 30 * MIN, switch_on=False, wants_start=True)
        assert not g.faulted and g.allow(T0 + 30 * MIN)
