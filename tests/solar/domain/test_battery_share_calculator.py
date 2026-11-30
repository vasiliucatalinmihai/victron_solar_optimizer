"""BatteryShareCalculator (spec 1.2 "Battery share and export"), hand-computed."""

from __future__ import annotations

import pytest

from custom_components.victron_solar_optimizer.solar.domain.planning.battery_share_calculator import (
    BatteryShareCalculator,
)
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING

S = BatteryShareCalculator(DEFAULT_TUNING)


class TestRoom:
    def test_room_from_goal_and_capacity(self) -> None:
        assert S.room_kwh(50, 100, 16) == pytest.approx(8.0)
        assert S.room_kwh(50, 100, 15.92) == pytest.approx(7.96)    # real capacity (B18)
        assert S.room_kwh(70, 60, 16) == 0.0

    def test_margin(self) -> None:
        assert S.margin(False) == pytest.approx(1.2)
        assert S.margin(True) == pytest.approx(1.5)


class TestShare:
    def test_normal(self) -> None:
        # clip_room = min(8, 0.5*1.2) = 0.6; (8 - 0.6)*1.2 / (10 - 0.5) = 0.9347 -> 0.93
        assert S.share(8.0, 0.5, 10.0, False) == 0.93

    def test_balancing_margin_clamps_to_one(self) -> None:
        assert S.share(8.0, 0.5, 10.0, True) == 1.0                  # 7.4*1.5/9.5 = 1.17

    def test_denominator_floor(self) -> None:
        # surplus 0.05 - clip 0 -> floor 0.1; room 0.01 -> 0.01*1.2/0.1 = 0.12
        assert S.share(0.01, 0.0, 0.05, False) == 0.12
        assert S.share(0.01, 0.0, 0.3, False) == 0.04                # 0.012 / 0.3

    def test_clip_covers_room(self) -> None:
        assert S.share(1.0, 2.0, 10.0, False) == 0.0

    def test_negative_clip_estimate_kept_as_yaml(self) -> None:
        # clip -0.5 -> clip_room -0.6 -> (4 + 0.6)*1.2 / (10 + 0.5) = 0.5257 -> 0.53
        assert S.share(4.0, -0.5, 10.0, False) == 0.53

    def test_no_room_no_share(self) -> None:
        assert S.share(0.0, 0.0, 10.0, False) == 0.0
