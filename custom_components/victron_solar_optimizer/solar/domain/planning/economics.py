"""Answers the car's battery request (EvDemand.battery_request) with a BatteryPermission."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from ....shared.contracts.battery_permission import BatteryPermission
from ....shared.contracts.battery_request import BatteryRequest
from ....shared.contracts.ev_demand import EvDemand
from ....shared.contracts.permission_reason import PermissionReason
from ....shared.models.tariff import Tariff
from ..models.corrected_forecast import CorrectedForecast
from ..models.ev_battery_policy import EvBatteryPolicy
from ..models.solar_snapshot import SolarSnapshot
from ..models.system_limits import SystemLimits
from ..solar_tuning import SolarTuning
from .plan_metrics import PlanMetrics

_DAY = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class OvernightOutlook:
    """House energy until sunrise and the expected PV surplus tomorrow (kWh, %)."""

    hours_to_sunrise: float
    overnight_need_kwh: float
    overnight_need_pct: float
    soc_at_sunrise_pct: float          # without the car using the battery
    surplus_tomorrow_kwh: float | None  # pv_tomorrow - consumption_tomorrow * day_h/24
    refill_need_kwh: float              # energy the battery absorbs tomorrow (from soc_at_sunrise to 100)
    expected_export_tomorrow_kwh: float | None


class Economics:
    """Answers the car's battery request (EvDemand.battery_request) with a BatteryPermission.

    - NONE: not allowed, NO_REQUEST.
    - USE (manual "now + battery" / off charging): allowed down to the reserve (YAML ``ev_free``),
      in both policies.
    - PROTECT (the car grid-charges):
      - HOLD (default, YAML parity): denied, floor = clamp(int(soc - 3), reserve, 95).
      - TARIFF: allowed only when all hold:
        ``value_per_kwh = import * 0.9 - export > 0``;
        ``expected_export_tomorrow >= battery_available * 1.2`` where battery_available is the
        energy between SoC and the floor and the expected export is tomorrow's surplus minus what
        the battery absorbs tomorrow; the floor is reserve + the house need until sunrise.
        Never during a balancing grid charge. The explanation contains all the numbers.
    ``max_discharge_w`` = max(inverter_max - house load, 0) when allowed.
    """

    def __init__(self, tuning: SolarTuning) -> None:
        self._t = tuning

    # --- public ------------------------------------------------------------------------------
    def decide(self, ev: EvDemand, forecast: CorrectedForecast, snapshot: SolarSnapshot,
               metrics: PlanMetrics, limits: SystemLimits, tariff: Tariff, policy: EvBatteryPolicy,
               balancing_active: bool = False) -> BatteryPermission:
        now = snapshot.now
        request = ev.battery_request
        if request is BatteryRequest.NONE:
            return self._permission(now, request, False, 0.0, 100.0, PermissionReason.NO_REQUEST,
                                    "No request from the car", None, None, policy)
        max_w = max(limits.inverter_max_w - metrics.house_now_kw * 1000, 0.0)
        reserve = float(self._t.reserve_soc)
        if request is BatteryRequest.USE:
            return self._permission(
                now, request, True, max_w, reserve, PermissionReason.USER_MANUAL_CHARGE,
                f"Manual car charging: house battery may help down to {reserve:.0f} %",
                None, None, policy)
        hold = float(metrics.hold_grid)
        if policy is EvBatteryPolicy.HOLD:
            return self._permission(
                now, request, False, 0.0, hold, PermissionReason.HOLD_DURING_GRID_CHARGE,
                f"Car charges from the grid: house battery held at {hold:.0f} % (policy hold)",
                None, None, policy)
        return self._tariff(now, request, forecast, snapshot, metrics, limits, tariff, policy,
                            balancing_active, max_w, hold)

    def outlook(self, snapshot: SolarSnapshot, forecast: CorrectedForecast, metrics: PlanMetrics,
                limits: SystemLimits) -> OvernightOutlook:
        """House need until sunrise and tomorrow's expected export (also used for EnergyBudget).

        The first ``evening_hours`` use the current 60-min house load, the rest the learned
        overnight load (``metrics.night_house_kw``). The YAML stretched the evening load over the
        whole night, which on 30 Nov predicted ~13 kWh where real nights used 3.7-6.6 kWh.
        """
        t = self._t
        hours = self.hours_to_sunrise(snapshot)
        evening_h = min(hours, t.evening_hours)
        need_kwh = (metrics.house_hour_kw * evening_h
                    + metrics.night_house_kw * max(hours - evening_h, 0.0)) / t.inverter_eff
        need_pct = need_kwh / limits.battery_kwh * 100
        soc_sunrise = max(metrics.soc - need_pct, float(t.reserve_soc))
        day_h = snapshot.sun.duration.total_seconds() / 3600
        surplus = None
        if forecast.pv_tomorrow_kwh is not None:
            cons = forecast.consumption_tomorrow_kwh or 0.0
            surplus = forecast.pv_tomorrow_kwh - cons * day_h / 24
        refill = max(100.0 - soc_sunrise, 0.0) / 100 * limits.battery_kwh
        expected = None if surplus is None else surplus - refill
        return OvernightOutlook(hours, need_kwh, need_pct, soc_sunrise, surplus, refill, expected)

    @staticmethod
    def hours_to_sunrise(snapshot: SolarSnapshot) -> float:
        """Hours until the next sunrise (sun up: to sunset plus the night)."""
        now, sun = snapshot.now, snapshot.sun
        if now < sun.start:
            return (sun.start - now).total_seconds() / 3600
        night = max(_DAY - sun.duration, timedelta(0))
        return (max(sun.end - now, timedelta(0)) + night).total_seconds() / 3600

    # --- tariff --------------------------------------------------------------------------------
    def _tariff(self, now: datetime, request: BatteryRequest, forecast: CorrectedForecast,
                snapshot: SolarSnapshot, metrics: PlanMetrics, limits: SystemLimits, tariff: Tariff,
                policy: EvBatteryPolicy, balancing_active: bool, max_w: float,
                hold: float) -> BatteryPermission:
        t = self._t
        cur = tariff.currency
        value = tariff.import_per_kwh * t.tariff_roundtrip_eff - tariff.export_per_kwh
        price_txt = (f"value {value:.2f} {cur}/kWh (import {tariff.import_per_kwh:.2f} x "
                     f"{t.tariff_roundtrip_eff} - export {tariff.export_per_kwh:.2f})")
        if balancing_active:
            return self._permission(now, request, False, 0.0, hold,
                                    PermissionReason.HOLD_DURING_GRID_CHARGE,
                                    f"Balancing grid charge running: house battery held at {hold:.0f} %",
                                    value, None, policy)
        if value <= 0:
            return self._permission(now, request, False, 0.0, hold, PermissionReason.NOT_PROFITABLE,
                                    f"Not profitable: {price_txt}; house battery held at {hold:.0f} %",
                                    value, None, policy)
        out = self.outlook(snapshot, forecast, metrics, limits)
        floor = float(min(math.ceil(t.reserve_soc + out.overnight_need_pct), t.hold_cap))
        floor_txt = (f"floor {floor:.0f} % (reserve {t.reserve_soc} % + {out.overnight_need_pct:.0f} % "
                     f"for {out.overnight_need_kwh:.1f} kWh house use until sunrise)")
        available = max(metrics.soc - floor, 0.0) / 100 * limits.battery_kwh
        if available <= 0:
            return self._permission(now, request, False, 0.0, hold, PermissionReason.RESERVE_REACHED,
                                    f"House battery {metrics.soc:.0f} % at or below the {floor_txt}",
                                    value, out.expected_export_tomorrow_kwh, policy)
        needed = available * t.tariff_margin
        expected = out.expected_export_tomorrow_kwh
        if expected is None:
            return self._permission(now, request, False, 0.0, hold,
                                    PermissionReason.INSUFFICIENT_SURPLUS_TOMORROW,
                                    f"No forecast for tomorrow; {price_txt}; house battery held at {hold:.0f} %",
                                    value, None, policy)
        detail = (f"{price_txt}; tomorrow export ~{expected:.1f} kWh vs {needed:.1f} kWh needed "
                  f"({available:.1f} kWh available x {t.tariff_margin}); {floor_txt}")
        if expected < needed:
            return self._permission(now, request, False, 0.0, hold,
                                    PermissionReason.INSUFFICIENT_SURPLUS_TOMORROW,
                                    f"Held at {hold:.0f} %: not enough surplus tomorrow ({detail})",
                                    value, expected, policy)
        return self._permission(now, request, True, max_w, floor,
                                PermissionReason.TOMORROW_SURPLUS_EXPORTED,
                                f"Car may use the house battery down to {floor:.0f} % ({detail})",
                                value, expected, policy)

    @staticmethod
    def _permission(now: datetime, request: BatteryRequest, allowed: bool, max_w: float,
                    floor: float, reason: PermissionReason, explanation: str,
                    value: float | None, expected: float | None,
                    policy: EvBatteryPolicy) -> BatteryPermission:
        return BatteryPermission(
            published_at=now, answers=request, allowed=allowed,
            max_discharge_w=round(max_w, 0) if allowed else 0.0, floor_soc_pct=floor,
            reason=reason, explanation=explanation,
            value_per_kwh=round(value, 4) if value is not None else None,
            expected_export_tomorrow_kwh=round(expected, 2) if expected is not None else None,
            policy=policy.value,
        )
