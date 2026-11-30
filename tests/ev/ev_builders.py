"""EV test builders: snapshot, controls, policy input, budget view (keyword overrides)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from custom_components.victron_solar_optimizer.ev.domain.models.budget_view import BudgetView
from custom_components.victron_solar_optimizer.ev.domain.models.charge_mode import ChargeMode
from custom_components.victron_solar_optimizer.ev.domain.models.charger_status import ChargerStatus
from custom_components.victron_solar_optimizer.ev.domain.models.ev_controls import EvControls
from custom_components.victron_solar_optimizer.ev.domain.models.ev_snapshot import EvSnapshot
from custom_components.victron_solar_optimizer.ev.domain.models.policy_input import PolicyInput
from custom_components.victron_solar_optimizer.ev.domain.models.trip_plan import TripPlan
from custom_components.victron_solar_optimizer.shared.contracts.battery_permission import BatteryPermission
from custom_components.victron_solar_optimizer.shared.contracts.energy_budget import EnergyBudget
from tests.fakes.builders import T0, TZ, budget, flow

__all__ = ["T0", "TZ", "snapshot", "controls", "policy_input", "budget_view", "trip"]


def snapshot(**overrides: Any) -> EvSnapshot:
    """A plugged car at home, switch off for an hour, limit 10 A, sunny noon."""
    now = overrides.pop("now", T0)
    base = dict(
        now=now, status=ChargerStatus.SUSPENDED_EV, power_w=0.0, current_a=0.0, voltage_v=230.0,
        switch_on=False, limit_a=10, limit_min_a=6, limit_max_a=32, autostart_on=False,
        car_soc_raw=50.0, car_soc_at=now - timedelta(hours=1), plugged_in=True, home=True,
        flow=flow(at=now), sun_up=True, phases=1,
        switch_changed_at=now - timedelta(hours=1), limit_changed_at=now - timedelta(hours=1),
        on_ac_out=True,
    )
    base.update(overrides)
    return EvSnapshot(**base)


def controls(**overrides: Any) -> EvControls:
    base = EvControls(mode=ChargeMode.AUTO, target_soc=80, min_soc=25, max_amps=25, dry_run=False)
    return replace(base, **overrides)


def budget_view(meter: bool = False, now: datetime = T0, **overrides: Any) -> BudgetView:
    if meter:
        return BudgetView(EnergyBudget.from_meter(now, 60.0), BatteryPermission.denied(now), "meter")
    return BudgetView(budget(published_at=now, **overrides), BatteryPermission.denied(now), "solar")


def trip(departure: datetime, start_at: datetime) -> TripPlan:
    return TripPlan(departure=departure, start_at=start_at, finish_at=departure - timedelta(hours=1),
                    target_soc=100, energy_kwh=10, low_kwh=5, high_kwh=5, amps_low=16, amps_high=12,
                    hours=2)


def policy_input(snap: EvSnapshot | None = None, ctl: EvControls | None = None, soc: float | None = 50.0,
                 head: float = 0.0, head5: float = 0.0, trip_plan: TripPlan | None = None,
                 now: datetime | None = None, schedule: TripPlan | None = None) -> PolicyInput:
    snap = snap or snapshot()
    return PolicyInput(now=now or snap.now, snapshot=snap, controls=ctl or controls(),
                       budget=budget_view(), soc_est=soc, trip=trip_plan,
                       headroom_w=head, headroom5_w=head5, schedule=schedule)
