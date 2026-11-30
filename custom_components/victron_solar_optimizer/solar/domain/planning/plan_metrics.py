"""Every intermediate number of one plan (spec 1.2), computed once and shared by all rules."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from ..models.corrected_forecast import CorrectedForecast
from ..models.solar_controls import SolarControls
from ..models.solar_memory import SolarMemory
from ..models.solar_snapshot import SolarSnapshot
from ..models.system_limits import SystemLimits
from ..solar_tuning import SolarTuning
from .battery_share_calculator import BatteryShareCalculator
from .sun_curve_model import SunCurveModel

_HOUSE_FALLBACK_W = 500.0   # YAML: f(gx_consumption_l1, 500) when house_power_without_ev is unknown


@dataclass(frozen=True, slots=True)
class PlanMetrics:
    """Every intermediate number of one plan (spec 1.2). kW, kWh, %, W; share 0..1."""

    soc: float
    sun_up: bool
    pv_now_kw: float
    pv_hour_kw: float
    house_now_kw: float
    house_hour_kw: float
    house_dc_kw: float
    pv_today_kwh: float
    k: float
    win_h: float
    theta: float
    sun_h_left: float
    peak_kw: float
    peak_source: str
    pv_left_kwh: float
    clip_kwh: float
    surplus_left_kwh: float
    days_since_full: int | None
    balancing_due: bool
    ev_solar: bool
    battery_goal_pct: float
    room_kwh: float
    share: float
    pv_next_kw: float
    p_ref_kw: float
    export_cap_kw: float
    export_kw: float
    export_w: int
    hold_min: int
    hold_ev: int
    hold_grid: int
    night_house_kw: float = 0.5   # overnight house load used by the sunrise outlook (learned)

    def as_inputs(self) -> dict[str, Any]:
        """Rounded values for the plan sensor ``inputs`` attribute."""
        out: dict[str, Any] = {}
        for key, value in asdict(self).items():
            out[key] = round(value, 3) if isinstance(value, float) else value
        return out


class PlanMetricsCalculator:
    """Computes PlanMetrics from the snapshot and the corrected forecast (spec 1.2, in order).

    Capacity and inverter power come from SystemLimits (bug B18: no hardcoded 16 kWh / 4000 W).
    """

    def __init__(self, tuning: SolarTuning, sun_model: SunCurveModel | None = None,
                 share_calc: BatteryShareCalculator | None = None) -> None:
        self._t = tuning
        self._sun = sun_model or SunCurveModel(tuning)
        self._share = share_calc or BatteryShareCalculator(tuning)

    @staticmethod
    def days_since_full(now: datetime, last_full: datetime | None) -> int | None:
        """Local calendar days since the last full charge; None if never recorded (bug B22)."""
        if last_full is None:
            return None
        local = last_full.astimezone(now.tzinfo) if now.tzinfo else last_full
        return (now.date() - local.date()).days

    def compute(self, snapshot: SolarSnapshot, forecast: CorrectedForecast, ev_wants_solar: bool,
                controls: SolarControls, memory: SolarMemory, limits: SystemLimits) -> PlanMetrics:
        t = self._t
        cap = limits.battery_kwh
        soc = snapshot.soc_pct
        sun_up = snapshot.sun_up
        pv_now = (snapshot.pv_mean15_w or 0.0) / 1000
        pv_hour = (snapshot.pv_mean60_w if snapshot.pv_mean60_w is not None else pv_now * 1000) / 1000
        house_now = (snapshot.house_no_ev_w if snapshot.house_no_ev_w is not None
                     else _HOUSE_FALLBACK_W) / 1000
        house_hour = (snapshot.house_no_ev_mean60_w if snapshot.house_no_ev_mean60_w is not None
                      else house_now * 1000) / 1000

        pos = self._sun.position(snapshot.now, snapshot.sun)
        rem = self._sun.remaining(pos, forecast.pv_remaining_kwh, pv_now, memory.array_peak_kw)
        clip = self._sun.clip_estimate_kwh(pos, rem.peak_kw, pv_now, limits.inverter_max_kw)

        house_dc = house_hour / t.inverter_eff
        surplus_left = rem.pv_left_kwh - house_dc * pos.sun_h_left
        days = self.days_since_full(snapshot.now, memory.last_full_charge)
        balancing_due = days is not None and days >= t.balance_days
        goal = 100.0 if (balancing_due or not ev_wants_solar) else float(controls.ev_day_reserve_pct)
        room = self._share.room_kwh(soc, goal, cap)
        share = self._share.share(room, clip, surplus_left, balancing_due)

        pv_next = forecast.pv_next_hour_kwh
        p_ref = (pv_hour + pv_next) / 2
        export_cap = max(min(limits.inverter_max_kw - house_now, pv_now * t.inverter_eff - house_now), 0.0)
        if share <= t.full_export_share:
            export_kw = export_cap
        else:
            export_kw = max(min((1 - share) * (p_ref - house_dc) * t.inverter_eff, export_cap), 0.0)
        export_w = int(int(export_kw * 1000 / t.step_w) * t.step_w)

        deficit = max(house_now + export_w / 1000 - pv_now * t.inverter_eff, 0.0)
        pct_per_kw = t.deficit_horizon_h / cap * 100
        hold_min = int(self._clamp(
            int(max(soc - (t.hold_gap + deficit * pct_per_kw), 0) / t.hold_round) * t.hold_round))
        house_def = max(house_now - pv_now * t.inverter_eff, 0.0)
        hold_ev = int(self._clamp(int(soc - t.hold_gap - house_def * pct_per_kw)))
        hold_grid = self.hold_grid(soc)

        return PlanMetrics(
            soc=soc, sun_up=sun_up, pv_now_kw=pv_now, pv_hour_kw=pv_hour, house_now_kw=house_now,
            house_hour_kw=house_hour, house_dc_kw=house_dc,
            pv_today_kwh=snapshot.mppt_yield_today_kwh or 0.0, k=forecast.k, win_h=pos.win_h,
            theta=pos.theta, sun_h_left=pos.sun_h_left, peak_kw=rem.peak_kw,
            peak_source=rem.peak_source, pv_left_kwh=rem.pv_left_kwh, clip_kwh=clip,
            surplus_left_kwh=surplus_left, days_since_full=days, balancing_due=balancing_due,
            ev_solar=ev_wants_solar, battery_goal_pct=goal, room_kwh=room, share=share,
            pv_next_kw=pv_next, p_ref_kw=p_ref, export_cap_kw=export_cap, export_kw=export_kw,
            export_w=export_w, hold_min=hold_min, hold_ev=hold_ev, hold_grid=hold_grid,
            night_house_kw=(memory.night_house_kw if memory.night_house_kw is not None
                            else t.night_house_kw_default),
        )

    def hold_grid(self, soc: float) -> int:
        """clamp(int(soc - 3), reserve, 95): battery held while the car grid-charges (X1)."""
        return int(self._clamp(int(soc - self._t.hold_gap)))

    def _clamp(self, value: float) -> float:
        return min(max(value, self._t.reserve_soc), self._t.hold_cap)
