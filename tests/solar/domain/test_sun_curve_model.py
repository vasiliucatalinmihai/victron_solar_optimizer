"""SunCurveModel against values computed by hand from the spec 1.2 formulas.

Sun 08:00-16:00 (8 h): win_h = 8 * 0.83 = 6.64 h, centred on 12:00, so the window starts at
12:00 - 3.32 h = 08:40:48. At 12:00 theta = pi/2 and 1 + cos theta = 1.
"""

from __future__ import annotations

import math
from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.solar.domain.planning.sun_curve_model import SunCurveModel
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING
from tests.solar.solar_builders import NOON, SUN, at

MODEL = SunCurveModel(DEFAULT_TUNING)


class TestPosition:
    def test_noon_is_half_pi(self) -> None:
        pos = MODEL.position(NOON, SUN)
        assert pos.win_h == pytest.approx(6.64)
        assert pos.theta == pytest.approx(math.pi / 2)
        assert pos.rest == pytest.approx(1.0)
        assert pos.sun_h_left == pytest.approx(4.0)

    def test_before_window_start_is_zero(self) -> None:
        assert MODEL.position(at(8, 30), SUN).theta == 0.0          # 08:30 < 08:40:48
        assert MODEL.position(at(8, 30), SUN).sun_h_left == pytest.approx(7.5)

    def test_after_window_end_is_pi(self) -> None:
        pos = MODEL.position(at(15, 30), SUN)                        # window ends 15:19:12
        assert pos.theta == pytest.approx(math.pi)
        assert pos.rest == pytest.approx(0.0)

    def test_quarter_of_window(self) -> None:
        # 1/4 of 6.64 h after 08:40:48 -> 10:20:24 -> theta = pi/4
        pos = MODEL.position(SUN.start + timedelta(hours=0.68 + 1.66), SUN)
        assert pos.theta == pytest.approx(math.pi / 4)

    def test_sun_down_has_no_hours_left(self) -> None:
        assert MODEL.position(at(20), SUN).sun_h_left == 0.0
        assert MODEL.position(at(6), SUN).sun_h_left == 0.0


class TestRemaining:
    def test_forecast_peak_at_noon(self) -> None:
        # peak_fc = pi * 10 / (6.64 * 1) = 4.7313 kW; pv_left = peak*win/pi*rest = 10 kWh
        rem = MODEL.remaining(MODEL.position(NOON, SUN), 10.0, 3.0)
        assert rem.peak_fc_kw == pytest.approx(4.731314, rel=1e-6)
        assert rem.peak_pv_kw == pytest.approx(3.0)
        assert rem.peak_kw == pytest.approx(4.731314, rel=1e-6)
        assert rem.peak_source == "forecast"
        assert rem.pv_left_kwh == pytest.approx(10.0)

    def test_real_pv_peak_wins_when_higher(self) -> None:
        # real PV 5 kW at theta=pi/2 -> peak 5 > 4.73; pv_left = 5*6.64/pi = 10.568 kWh
        rem = MODEL.remaining(MODEL.position(NOON, SUN), 10.0, 5.0)
        assert rem.peak_source == "real PV"
        assert rem.pv_left_kwh == pytest.approx(5 * 6.64 / math.pi)

    def test_peak_capped_at_array_peak(self) -> None:
        rem = MODEL.remaining(MODEL.position(NOON, SUN), 10.0, 9.0)
        assert rem.peak_kw == pytest.approx(6.5)

    def test_real_pv_ignored_outside_trust_window(self) -> None:
        pos = MODEL.position(at(9), SUN)                             # theta < 0.2 pi
        assert pos.theta < 0.2 * math.pi
        assert MODEL.remaining(pos, 10.0, 5.0).peak_pv_kw == 0.0

    def test_no_forecast_peak_when_rest_tiny(self) -> None:
        rem = MODEL.remaining(MODEL.position(at(15, 30), SUN), 1.0, 0.0)
        assert rem.peak_fc_kw == 0.0
        assert rem.pv_left_kwh == pytest.approx(1.0)                 # max(fc_left_k, ...)


class TestClip:
    def test_clip_kw_from_inverter(self) -> None:
        assert MODEL.clip_kw(4.0) == pytest.approx(4.2105263)
        assert MODEL.clip_kw(5.0) == pytest.approx(5.2631579)       # real capacity (B18)

    def test_clip_estimate_hand_computed(self) -> None:
        # peak 4.7313 > clip 4.2105: t0 = asin(0.88993), a = pi/2, b = pi - t0
        # model = 6.64/pi*(4.7313*(cos a - cos b) - 4.2105*(b - a)) = 0.3462 -> 0.35
        pos = MODEL.position(NOON, SUN)
        assert MODEL.clip_estimate_kwh(pos, 4.731314, 3.0, 4.0) == pytest.approx(0.35)

    def test_clip_estimate_zero_when_peak_below_clip(self) -> None:
        # peak 4.0 < clip 4.2105 -> model 0; max(0, (3.0 - 4.2105)*0.5 = -0.61) = 0.0
        pos = MODEL.position(NOON, SUN)
        assert MODEL.clip_estimate_kwh(pos, 4.0, 3.0, 4.0) == 0.0

    def test_clip_estimate_from_current_pv(self) -> None:
        # pv_now 5.21 kW above clip 4.2105 with no modelled peak: (5.21-4.2105)*0.5 = 0.50
        pos = MODEL.position(NOON, SUN)
        assert MODEL.clip_estimate_kwh(pos, 0.0, 5.21, 4.0) == pytest.approx(0.5, abs=0.006)
