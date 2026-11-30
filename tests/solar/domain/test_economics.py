"""Economics: HOLD parity and the TARIFF rule (hand-computed scenario at 20:00).

Night scenario: 20:00, tomorrow's sun 08:00-16:00 -> 12 h to sunrise; house 0.5 kW ->
need = 0.5/0.95*12 = 6.316 kWh = 39.47 % of 16 kWh -> floor ceil(20 + 39.47) = 60 %.
SoC 90 -> available (90-60) % * 16 = 4.8 kWh, needed 4.8*1.2 = 5.76 kWh.
Tomorrow: PV 30 kWh (scale 1), consumption 12 * 8/24 = 4 -> surplus 26; SoC at sunrise
90 - 39.47 = 50.53 -> refill 49.47 % * 16 = 7.916 -> expected export 18.08 kWh.
Tariff 1.4 / 0.3: value = 1.4*0.9 - 0.3 = 0.96 RON/kWh.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.shared.contracts.battery_request import BatteryRequest
from custom_components.victron_solar_optimizer.shared.contracts.permission_reason import PermissionReason
from custom_components.victron_solar_optimizer.shared.models.tariff import Tariff
from custom_components.victron_solar_optimizer.shared.models.time_window import TimeWindow
from custom_components.victron_solar_optimizer.solar.domain.models.ev_battery_policy import EvBatteryPolicy
from custom_components.victron_solar_optimizer.solar.domain.models.plan_mode import PlanMode
from custom_components.victron_solar_optimizer.solar.domain.models.solar_controls import SolarControls
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from tests.solar.solar_builders import NOON, SUN, at, car, evaluate, forecast, snapshot

TOMORROW = TimeWindow(SUN.start + timedelta(days=1), SUN.end + timedelta(days=1))
TARIFF_CTRL = SolarControls(ev_battery_policy=EvBatteryPolicy.TARIFF)


def night(soc: float = 90.0, tomorrow: float | None = 30.0, tariff: Tariff = Tariff(1.4, 0.3, "RON"),
          request: BatteryRequest = BatteryRequest.PROTECT, controls: SolarControls = TARIFF_CTRL,
          memory: SolarMemory | None = None):  # noqa: ANN201
    return evaluate(snap=snapshot(now=at(20), soc=soc, pv15=0, pv60=0, house=500, house60=500,
                                  sun=TOMORROW),
                    fc=forecast(remaining=0, next_hour=0, tomorrow=tomorrow, cons_tomorrow=12.0),
                    ev=car(battery_request=request, published_at=at(20)), controls=controls,
                    tariff=tariff, memory=memory or SolarMemory(last_full_charge=NOON))


class TestHold:
    def test_no_request(self) -> None:
        p = evaluate().permission
        assert (p.answers, p.allowed, p.reason) == (BatteryRequest.NONE, False, PermissionReason.NO_REQUEST)

    def test_use_allowed_to_reserve(self) -> None:
        p = evaluate(ev=car(battery_request=BatteryRequest.USE)).permission
        assert p.allowed and p.floor_soc_pct == 20 and p.reason is PermissionReason.USER_MANUAL_CHARGE
        assert p.max_discharge_w == 3500                                # 4000 - 500 house

    def test_protect_denied_with_hold_floor(self) -> None:
        p = evaluate(snap=snapshot(soc=70), ev=car(battery_request=BatteryRequest.PROTECT)).permission
        assert not p.allowed and p.floor_soc_pct == 67 and p.max_discharge_w == 0
        assert p.reason is PermissionReason.HOLD_DURING_GRID_CHARGE and p.policy == "hold"

    def test_hold_even_with_great_tariff(self) -> None:
        r = night(controls=SolarControls())
        assert not r.permission.allowed and r.plan.mode is PlanMode.EV_GRID


class TestTariff:
    def test_outlook_hand_computed(self) -> None:
        r = night()
        o = r.outlook
        assert o.hours_to_sunrise == pytest.approx(12.0)
        assert o.overnight_need_kwh == pytest.approx(0.5 / 0.95 * 12)
        assert o.overnight_need_pct == pytest.approx(39.4737, abs=1e-3)
        assert o.surplus_tomorrow_kwh == pytest.approx(26.0)
        assert o.refill_need_kwh == pytest.approx((100 - (90 - 39.4737)) / 100 * 16, abs=1e-3)
        assert o.expected_export_tomorrow_kwh == pytest.approx(18.084, abs=1e-2)

    def test_allowed_with_numbers_in_explanation(self) -> None:
        r = night()
        p = r.permission
        assert p.allowed and p.reason is PermissionReason.TOMORROW_SURPLUS_EXPORTED
        assert p.floor_soc_pct == 60 and p.value_per_kwh == pytest.approx(0.96)
        assert p.expected_export_tomorrow_kwh == pytest.approx(18.08, abs=0.01)
        assert p.max_discharge_w == 3500 and p.policy == "tariff"
        for text in ("0.96 RON/kWh", "18.1 kWh", "5.8 kWh needed", "4.8 kWh available", "floor 60 %"):
            assert text in p.explanation
        assert r.plan.mode is PlanMode.EV_FREE and r.plan.min_soc_pct == 60

    def test_not_profitable(self) -> None:
        p = night(tariff=Tariff(0.5, 0.5, "RON")).permission                # 0.45 - 0.5 < 0
        assert not p.allowed and p.reason is PermissionReason.NOT_PROFITABLE

    def test_insufficient_surplus_tomorrow(self) -> None:
        p = night(tomorrow=12.0).permission                                  # 12 - 4 - 7.9 = 0.08
        assert not p.allowed and p.reason is PermissionReason.INSUFFICIENT_SURPLUS_TOMORROW
        assert p.floor_soc_pct == 87                                          # hold_grid

    def test_no_forecast_tomorrow(self) -> None:
        p = night(tomorrow=None).permission
        assert not p.allowed and p.reason is PermissionReason.INSUFFICIENT_SURPLUS_TOMORROW

    def test_reserve_reached(self) -> None:
        p = night(soc=55).permission                                         # floor 60
        assert not p.allowed and p.reason is PermissionReason.RESERVE_REACHED

    def test_never_during_balancing(self) -> None:
        mem = SolarMemory(balancing_active=True, last_full_charge=NOON - timedelta(days=6))
        r = night(memory=mem)
        assert not r.permission.allowed and r.plan.mode is PlanMode.BALANCING

    def test_use_allowed_in_tariff_too(self) -> None:
        p = night(request=BatteryRequest.USE).permission
        assert p.allowed and p.floor_soc_pct == 20

    def test_hours_to_sunrise_while_sun_up(self) -> None:
        # noon, sun 08-16: 4 h to sunset + 16 h night = 20 h
        assert evaluate().outlook.hours_to_sunrise == pytest.approx(20.0)
