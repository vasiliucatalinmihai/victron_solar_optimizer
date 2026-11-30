"""Turns the controller state into the status sensors' state and attributes (pure)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ...shared.contracts.battery_permission import BatteryPermission
from ...shared.contracts.energy_budget import EnergyBudget
from ...shared.contracts.ev_demand import EvDemand
from ..domain.models.solar_memory import SolarMemory
from ..domain.planning.plan_engine import PlanResult
from ..services.victron_service import WriteResult
from .battery_controller import ReplanEntry


class PlanPresenter:
    """Turns the controller state into the status sensors' state and attributes (pure)."""

    @staticmethod
    def plan(result: PlanResult | None, apply: WriteResult | None, last_write: WriteResult | None,
             permission: BatteryPermission | None, log: list[ReplanEntry],
             next_plan: datetime | None) -> tuple[str | None, dict[str, Any]]:
        if result is None:
            return None, {"next_plan": next_plan.isoformat() if next_plan else None}
        plan = result.plan
        attrs: dict[str, Any] = {
            "setpoint_w": plan.setpoint_w,
            "min_soc": plan.min_soc_pct,
            "battery_goal": round(plan.battery_goal_pct, 1),
            "battery_share": int(round(plan.battery_share * 100)),
            "export_w": plan.export_w,
            "reason": plan.reason,
            "dry_run": result.ctx.controls.dry_run,
            "inputs": dict(plan.inputs),
            "would_write": dict(apply.would_write) if apply and apply.dry_run else {},
            "last_write": last_write.as_dict() if last_write else None,
            "next_plan": next_plan.isoformat() if next_plan else None,
            "ev_demand": PlanPresenter.demand(result.ctx.ev),
            "permission": PlanPresenter.permission(permission),
            "outlook": {
                "hours_to_sunrise": round(result.outlook.hours_to_sunrise, 1),
                "house_need_kwh": round(result.outlook.overnight_need_kwh, 2),
                "soc_at_sunrise": round(result.outlook.soc_at_sunrise_pct, 1),
            },
            "replan_log": [e.as_dict() for e in log],
            "updated": result.ctx.snapshot.now.isoformat(),
        }
        return plan.mode.value, attrs

    @staticmethod
    def demand(d: EvDemand) -> dict[str, Any]:
        return {"connected": d.connected, "charging": d.charging, "power_w": round(d.power_w),
                "battery_request": d.battery_request.value, "wants_solar": d.wants_solar,
                "dry_run": d.dry_run, "target_soc": d.effective_target_soc_pct,
                "reason": d.reason, "published_at": d.published_at.isoformat()}

    @staticmethod
    def permission(p: BatteryPermission | None) -> dict[str, Any] | None:
        if p is None:
            return None
        return {"answers": p.answers.value, "allowed": p.allowed, "floor_soc": p.floor_soc_pct,
                "max_discharge_w": p.max_discharge_w, "reason": p.reason.value,
                "explanation": p.explanation, "policy": p.policy,
                "value_per_kwh": p.value_per_kwh,
                "expected_export_tomorrow_kwh": p.expected_export_tomorrow_kwh}

    @staticmethod
    def budget(b: EnergyBudget | None) -> tuple[float | None, dict[str, Any]]:
        if b is None:
            return None, {}
        return b.pv_left_today_kwh, {
            "plan_mode": b.plan_mode, "battery_share": b.battery_share,
            "house_soc": b.house_soc_pct, "ev_day_battery_goal": b.ev_day_battery_goal_pct,
            "surplus_left_today_kwh": b.surplus_left_today_kwh,
            "pv_tomorrow_kwh": b.pv_tomorrow_kwh,
            "consumption_tomorrow_kwh": b.consumption_tomorrow_kwh,
            "surplus_tomorrow_kwh": b.surplus_tomorrow_kwh,
            "planned_export_w": b.planned_export_w,
            "published_at": b.published_at.isoformat(), "valid_until": b.valid_until.isoformat()}

    @staticmethod
    def calibration(memory: SolarMemory) -> tuple[float, dict[str, Any]]:
        return memory.pv_scale, {
            "consumption_scale": memory.consumption_scale,
            "night_house_kw": memory.night_house_kw,
            "history": [r.to_dict() for r in memory.history],
        }
