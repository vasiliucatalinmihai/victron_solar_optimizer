"""ForecastCorrector: k blending exactly as spec 1.2 (hand-computed)."""

from __future__ import annotations

import pytest

from custom_components.victron_solar_optimizer.solar.domain.models.solar_forecast import SolarForecast
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.planning.forecast_corrector import ForecastCorrector
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING

C = ForecastCorrector(DEFAULT_TUNING)


def fc(today: float, left: float, nxt: float = 1.0) -> SolarForecast:
    return SolarForecast(today, left, nxt, 20.0, 10.0, 12.0)


class TestFactor:
    def test_little_forecast_so_far_uses_scale(self) -> None:
        k, k_today, w, so_far = C.factor(fc(10, 9.5), 3.0, 1.4)      # so_far 0.5 <= 1
        assert (k, k_today, w) == (1.4, 1.4, 0.0)
        assert so_far == pytest.approx(0.5)

    def test_partial_weight(self) -> None:
        # so_far 4, pv_today 6 -> k_today 1.5, weight 0.5 -> k = 0.75 + 0.7 = 1.45
        k, k_today, w, _ = C.factor(fc(10, 6), 6.0, 1.4)
        assert (k_today, w, k) == (1.5, 0.5, 1.45)

    def test_full_weight_after_8_kwh(self) -> None:
        k, _, w, _ = C.factor(fc(12, 2), 12.0, 1.4)                   # so_far 10 -> weight 1
        assert w == 1.0 and k == 1.2

    def test_k_today_clamped(self) -> None:
        assert C.factor(fc(10, 2), 40.0, 1.0)[1] == 3.0
        assert C.factor(fc(10, 2), 1.0, 1.0)[1] == 0.5

    def test_k_rounded_to_two_decimals(self) -> None:
        # so_far 3 -> w 0.375; k_today 1.1111 -> 0.375*1.1111 + 0.625*1.33 = 1.24792 -> 1.25
        assert C.factor(fc(10, 7), 3.3333, 1.33)[0] == 1.25

    def test_exactly_one_kwh_so_far_is_not_enough(self) -> None:
        assert C.factor(fc(10, 9), 5.0, 1.2)[2] == 0.0


class TestCorrect:
    def test_today_uses_k_tomorrow_uses_scales(self) -> None:
        mem = SolarMemory(pv_scale=1.4, consumption_scale=0.8)
        out = C.correct(fc(10, 6, nxt=2.0), mem, 6.0)
        assert out.k == 1.45
        assert out.pv_remaining_kwh == pytest.approx(6 * 1.45)
        assert out.pv_next_hour_kwh == pytest.approx(2 * 1.45)
        assert out.pv_tomorrow_kwh == pytest.approx(28.0)
        assert out.consumption_tomorrow_kwh == pytest.approx(9.6)

    def test_missing_values_default_to_zero_or_none(self) -> None:
        out = C.correct(SolarForecast(), SolarMemory(pv_scale=1.3), None)
        assert out.k == 1.3 and out.pv_remaining_kwh == 0.0
        assert out.pv_tomorrow_kwh is None and out.consumption_tomorrow_kwh is None
