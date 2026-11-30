"""Contracts: frozen + slots, defaults (absent/denied/from_meter), equality ignores published_at."""

from __future__ import annotations

import dataclasses
from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.shared.contracts.battery_permission import BatteryPermission
from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest
from custom_components.victron_solar_optimizer.shared.contracts.energy_budget import EnergyBudget
from custom_components.victron_solar_optimizer.shared.contracts.ev_demand import EvDemand
from custom_components.victron_solar_optimizer.shared.contracts.permission_reason import PermissionReason
from tests.fakes.builders import T0, budget, ev_demand, permission

CONTRACTS = (EvDemand, EnergyBudget, BatteryPermission)


class TestContractShape:
    @pytest.mark.parametrize("cls", CONTRACTS)
    def test_frozen_slots_and_published_at_not_compared(self, cls: type) -> None:
        params = cls.__dataclass_params__  # type: ignore[attr-defined]
        assert params.frozen
        assert hasattr(cls, "__slots__")
        published = {f.name: f for f in dataclasses.fields(cls)}["published_at"]
        assert published.compare is False

    @pytest.mark.parametrize("build", (ev_demand, budget, permission))
    def test_equality_ignores_published_at(self, build) -> None:  # noqa: ANN001
        a = build()
        b = dataclasses.replace(a, published_at=T0 + timedelta(minutes=5))
        assert a == b
        with pytest.raises(dataclasses.FrozenInstanceError):
            a.published_at = T0  # type: ignore[misc]

    def test_enum_values_are_strings(self) -> None:
        assert BatteryRequest.PROTECT == "protect"
        assert PermissionReason.SOLAR_DISABLED == "solar_disabled"


class TestEvDemand:
    def test_absent(self) -> None:
        d = EvDemand.absent(T0)
        assert not d.connected and not d.charging and d.power_w == 0
        assert d.battery_request is BatteryRequest.NONE and not d.wants_solar
        assert d.published_at == T0

    def test_is_fresh(self) -> None:
        d = ev_demand()
        assert d.is_fresh(T0 + timedelta(minutes=3))
        assert not d.is_fresh(T0 + timedelta(minutes=3, seconds=1))
        assert d.is_fresh(T0 + timedelta(minutes=9), max_age=timedelta(minutes=10))

    def test_plan_key_ignores_measurements(self) -> None:
        a = ev_demand(power_w=100)
        assert a.plan_key() == ev_demand(power_w=4000, energy_today_kwh=3).plan_key()
        assert a.plan_key() != ev_demand(battery_request=BatteryRequest.PROTECT).plan_key()
        assert a.plan_key() != ev_demand(dry_run=True).plan_key()

    def test_reason_not_compared(self) -> None:
        assert ev_demand(reason="x") == ev_demand(reason="y")

    def test_without_intents_keeps_measurements(self) -> None:
        d = ev_demand(dry_run=True, battery_request=BatteryRequest.PROTECT, wants_solar=True, power_w=3000)
        s = d.without_intents()
        assert s.battery_request is BatteryRequest.NONE and not s.wants_solar
        assert s.power_w == 3000 and s.connected and s.dry_run


class TestEnergyBudget:
    def test_from_meter(self) -> None:
        b = EnergyBudget.from_meter(T0, 55.0)
        assert b.battery_share == 1.0 and b.house_soc_pct == 55.0
        assert b.pv_tomorrow_kwh is None and b.surplus_tomorrow_kwh is None
        assert b.is_meter_fallback and b.is_fresh(T0)

    def test_is_fresh_until_valid_until(self) -> None:
        b = budget()
        assert b.is_fresh(T0 + timedelta(minutes=30))
        assert not b.is_fresh(T0 + timedelta(minutes=31))
        assert not b.is_meter_fallback


class TestBatteryPermission:
    def test_denied_default(self) -> None:
        p = BatteryPermission.denied(T0)
        assert not p.allowed and p.max_discharge_w == 0
        assert p.reason is PermissionReason.SOLAR_DISABLED and p.policy == "hold"
        assert "solar disabled" in p.explanation

    def test_denied_with_reason(self) -> None:
        assert BatteryPermission.denied(T0, PermissionReason.NOT_PROFITABLE).reason is PermissionReason.NOT_PROFITABLE

    def test_is_fresh(self) -> None:
        p = permission()
        assert p.is_fresh(T0 + timedelta(minutes=30)) and not p.is_fresh(T0 + timedelta(hours=1))
