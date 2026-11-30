"""Scheduled mode: ready by a date and time at a chosen %, solar first, grid as the last resort."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from custom_components.victron_solar_optimizer.ev.domain.models.charge_action import ChargeAction as A
from custom_components.victron_solar_optimizer.ev.domain.models.charge_mode import ChargeMode as M
from custom_components.victron_solar_optimizer.ev.domain.models.decision_kind import DecisionKind as K
from custom_components.victron_solar_optimizer.ev.domain.planning.trip_planner import TripPlanner
from custom_components.victron_solar_optimizer.ev.domain.policies.policy_factory import PolicyFactory
from custom_components.victron_solar_optimizer.ev.domain.policies.scheduled_policy import ScheduledPolicy
from tests.ev.ev_builders import T0, controls, policy_input, snapshot, trip

F = PolicyFactory()
READY = T0 + timedelta(hours=10)
PLANNER = TripPlanner()


def sched(ready=READY, target=85.0, **kw):  # noqa: ANN001, ANN003, ANN201
    return controls(mode=M.SCHEDULED, schedule_ready_at=ready, schedule_target_soc=target, **kw)


def plan(soc: float = 50.0, ready=READY, target: float = 85.0):  # noqa: ANN001, ANN201
    return PLANNER.plan(soc, ready, 16.0, 12.0, 25, 230, 1, 36.0, target_soc=target)


def decide(now=T0, soc: float = 50.0, ctl=None, head5: float = 0.0, head: float = 0.0,  # noqa: ANN001, ANN201
           sun: bool = True, switch_on: bool = False, schedule=None, trip_plan=None):  # noqa: ANN001
    ctl = ctl or sched()
    snap = snapshot(now=now, sun_up=sun, switch_on=switch_on)
    sp = schedule if schedule is not None else (plan(soc) if ctl.schedule_active(now) else None)
    return F.for_mode(M.SCHEDULED).decide(policy_input(snap=snap, ctl=ctl, soc=soc, head=head,
                                                       head5=head5, schedule=sp, trip_plan=trip_plan,
                                                       now=now))


class TestControls:
    def test_target_and_behaviour(self) -> None:
        c = sched()
        assert isinstance(F.for_mode(M.SCHEDULED), ScheduledPolicy)
        assert c.schedule_active(T0) and c.effective_target(T0) == 85.0
        assert c.behaviour_mode(T0) is M.SCHEDULED
        after = READY + timedelta(minutes=1)
        assert not c.schedule_active(after) and c.effective_target(after) == 80.0
        assert c.behaviour_mode(after) is M.AUTO
        assert sched(ready=None).behaviour_mode(T0) is M.AUTO

    def test_trip_wins_the_target(self) -> None:
        c = sched(trip_enabled=True, trip_departure=READY)
        assert c.effective_target(T0) == 100.0

    def test_is_a_solar_mode_without_autostart(self) -> None:
        assert M.SCHEDULED.is_solar_mode and not M.SCHEDULED.wants_autostart and not M.SCHEDULED.is_now


class TestBeforeTheGridStart:
    def test_solar_start_with_enough_surplus(self) -> None:
        d = decide(head5=2500)
        assert (d.kind, d.action) == (K.SOLAR, A.START)
        assert "grid from" in d.reason and "85 % by" in d.reason

    def test_waits_for_sun_and_tells_when_the_grid_would_start(self) -> None:
        d = decide(head5=500)
        assert (d.kind, d.action) == (K.WAIT, A.NONE)
        start = plan().start_at.strftime("%a %H:%M")
        assert d.reason == (f"Waiting - solar first, grid from {start} if the sun is not enough "
                            f"(85 % by {READY.strftime('%a %H:%M')})")

    def test_no_night_top_up_while_scheduled(self) -> None:
        night = T0.replace(hour=22)
        c = sched(ready=night + timedelta(hours=20), grid_charge_tonight=True, grid_target_soc=90)
        d = decide(now=night, sun=False, ctl=c, schedule=plan(ready=night + timedelta(hours=20)))
        assert d.kind is K.WAIT and d.switch_on is None

    def test_stops_a_solar_charge_when_the_sun_goes(self) -> None:
        d = decide(head5=200, switch_on=True)
        assert (d.kind, d.action) == (K.WAIT, A.STOP)


class TestLastResortGrid:
    def test_grid_at_max_amps_when_the_start_has_come(self) -> None:
        p = plan()
        d = decide(now=p.start_at, schedule=replace(p))
        assert (d.kind, d.action, d.target_amps, d.want_grid_hold) == (K.GRID, A.START, 25, True)
        assert d.reason == f"Start grid charge at 25 A - ready by {READY.strftime('%a %H:%M')} at 85 %"

    def test_sun_moves_the_start_later(self) -> None:
        assert plan(soc=70).start_at > plan(soc=50).start_at

    def test_full_at_the_schedule_target(self) -> None:
        d = decide(soc=85)
        assert (d.kind, d.reason) == (K.FULL, "At target 85 %")

    def test_due_trip_wins(self) -> None:
        tp = trip(READY, T0 - timedelta(minutes=1))
        c = sched(trip_enabled=True, trip_departure=READY)
        d = decide(ctl=c, trip_plan=tp)
        assert d.kind is K.GRID and "trip at" in d.reason


class TestAfterTheReadyTime:
    def test_behaves_as_auto(self) -> None:
        after = READY + timedelta(hours=1)
        c = sched(grid_charge_tonight=True, grid_target_soc=90)
        night = after.replace(hour=23)
        d = decide(now=night, sun=False, ctl=replace(c, schedule_ready_at=after - timedelta(hours=1)))
        assert d.kind is K.GRID and "night top-up to 90 %" in d.reason
