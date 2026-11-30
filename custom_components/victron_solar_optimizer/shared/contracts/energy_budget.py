"""Solar -> EV: how much solar energy is left for the car, and the house battery's needs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import ClassVar


@dataclass(frozen=True, slots=True)
class EnergyBudget:
    """Solar -> EV: how much solar energy is left for the car, and the house battery's needs.

    Published after every Solar plan. Units: power in W, energy in kWh, SoC in %, share 0..1.
    ``published_at`` is excluded from equality.
    """

    published_at: datetime = field(compare=False)
    valid_until: datetime                     # published_at + VALIDITY; stale -> EV falls back to meter
    plan_mode: str                            # PlanMode value, for EV status explanation only
    battery_share: float                      # 0..1, fraction of surplus the house battery still needs (X6)
    house_soc_pct: float                      # X11
    ev_day_battery_goal_pct: float            # X10: house battery reserve for EV days, %
    pv_left_today_kwh: float                  # corrected forecast, remaining today (X7)
    surplus_left_today_kwh: float             # pv_left - house_left - battery_need, >= 0
    pv_tomorrow_kwh: float | None             # x pv_scale (X9)
    consumption_tomorrow_kwh: float | None    # x consumption_scale, EV excluded (X9)
    surplus_tomorrow_kwh: float | None
    planned_export_w: float                   # display only (X8 is not a control input)

    VALIDITY: ClassVar[timedelta] = timedelta(minutes=30)
    METER_PLAN_MODE: ClassVar[str] = "meter"
    DEFAULT_EV_DAY_GOAL_PCT: ClassVar[float] = 60.0

    @classmethod
    def from_meter(cls, now: datetime, house_soc_pct: float) -> EnergyBudget:
        """Default when Solar is disabled or stale: battery first (share 1.0), no forecasts."""
        return cls(
            published_at=now,
            valid_until=now + cls.VALIDITY,
            plan_mode=cls.METER_PLAN_MODE,
            battery_share=1.0,
            house_soc_pct=house_soc_pct,
            ev_day_battery_goal_pct=cls.DEFAULT_EV_DAY_GOAL_PCT,
            pv_left_today_kwh=0.0,
            surplus_left_today_kwh=0.0,
            pv_tomorrow_kwh=None,
            consumption_tomorrow_kwh=None,
            surplus_tomorrow_kwh=None,
            planned_export_w=0.0,
        )

    @property
    def is_meter_fallback(self) -> bool:
        """True if this budget was synthesised by ``from_meter`` (no Solar plan behind it)."""
        return self.plan_mode == self.METER_PLAN_MODE

    def is_fresh(self, now: datetime) -> bool:
        """True until ``valid_until``."""
        return now <= self.valid_until
