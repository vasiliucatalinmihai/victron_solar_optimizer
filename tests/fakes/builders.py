"""Test data builders with sensible defaults; override any field by keyword.

Usage: ``flow(pv_w=3000)``, ``ev_demand(connected=True, battery_request=BatteryRequest.PROTECT)``,
``budget(battery_share=0.4)``, ``permission(allowed=True)``. ``T0`` is a summer noon in local time.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from custom_components.victron_solar_optimizer.shared.contracts.battery_permission import BatteryPermission
from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest
from custom_components.victron_solar_optimizer.shared.contracts.energy_budget import EnergyBudget
from custom_components.victron_solar_optimizer.shared.contracts.ev_demand import EvDemand
from custom_components.victron_solar_optimizer.shared.contracts.permission_reason import PermissionReason
from custom_components.victron_solar_optimizer.shared.models.power_flow import PowerFlow

TZ = ZoneInfo("Europe/Bucharest")
T0 = datetime(2026, 6, 15, 12, 0, tzinfo=TZ)


class ContractBuilder:
    """Builds contracts and models with defaults (a plugged car at home, a sunny noon)."""

    @staticmethod
    def flow(**overrides: Any) -> PowerFlow:
        base = PowerFlow(at=T0, pv_w=4000.0, grid_w=30.0, battery_w=1500.0,
                         battery_soc_pct=60.0, consumption_w=800.0)
        return replace(base, **overrides)

    @staticmethod
    def ev_demand(**overrides: Any) -> EvDemand:
        base = EvDemand(
            published_at=T0,
            dry_run=False,
            connected=True,
            charging=False,
            power_w=0.0,
            included_in_house_load=True,
            energy_today_kwh=0.0,
            battery_request=BatteryRequest.NONE,
            wants_solar=True,
            soc_pct=50.0,
            effective_target_soc_pct=80.0,
            energy_needed_kwh=10.8,
            max_power_w=5750.0,
            charge_start=None,
            deadline=None,
        )
        return replace(base, **overrides)

    @staticmethod
    def budget(**overrides: Any) -> EnergyBudget:
        published = overrides.pop("published_at", T0)
        base = EnergyBudget(
            published_at=published,
            valid_until=published + EnergyBudget.VALIDITY,
            plan_mode="normal",
            battery_share=0.5,
            house_soc_pct=60.0,
            ev_day_battery_goal_pct=60.0,
            pv_left_today_kwh=12.0,
            surplus_left_today_kwh=6.0,
            pv_tomorrow_kwh=20.0,
            consumption_tomorrow_kwh=9.0,
            surplus_tomorrow_kwh=7.0,
            planned_export_w=0.0,
        )
        return replace(base, **overrides)

    @staticmethod
    def permission(**overrides: Any) -> BatteryPermission:
        base = BatteryPermission(
            published_at=T0,
            answers=BatteryRequest.NONE,
            allowed=False,
            max_discharge_w=0.0,
            floor_soc_pct=57.0,
            reason=PermissionReason.NO_REQUEST,
            explanation="no request",
            value_per_kwh=None,
            expected_export_tomorrow_kwh=None,
            policy="hold",
        )
        return replace(base, **overrides)


flow = ContractBuilder.flow
ev_demand = ContractBuilder.ev_demand
budget = ContractBuilder.budget
permission = ContractBuilder.permission
