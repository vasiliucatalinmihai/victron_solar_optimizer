"""BalancingPolicy: sunset grid charge at >= balance_days + 1 and SoC < 99; unknown last full (B22)."""

from __future__ import annotations

from datetime import timedelta

from custom_components.victron_solar_optimizer.solar.domain.learning.balancing_policy import BalancingPolicy
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING, SolarTuning
from tests.solar.solar_builders import at

P = BalancingPolicy(DEFAULT_TUNING)
SUNSET = at(16, 45)


class TestSunset:
    def test_six_days_low_soc_starts(self) -> None:
        a = P.at_sunset(SUNSET, 80.0, SUNSET - timedelta(days=6))
        assert a.start_balancing and a.days_since_full == 6
        assert "6 days since full" in a.reason and "SoC 80 %" in a.reason

    def test_five_days_not_yet(self) -> None:
        assert not P.at_sunset(SUNSET, 80.0, SUNSET - timedelta(days=5)).start_balancing

    def test_full_soc_not_needed(self) -> None:
        assert not P.at_sunset(SUNSET, 99.0, SUNSET - timedelta(days=9)).start_balancing

    def test_unknown_last_full_no_forced_balancing(self) -> None:
        a = P.at_sunset(SUNSET, 50.0, None)
        assert not a.start_balancing and a.days_since_full is None

    def test_balance_days_setting(self) -> None:
        p = BalancingPolicy(SolarTuning(balance_days=2))
        assert p.at_sunset(SUNSET, 50.0, SUNSET - timedelta(days=3)).start_balancing


class TestDue:
    def test_due_at_balance_days(self) -> None:
        assert P.due(SUNSET, SUNSET - timedelta(days=5))
        assert not P.due(SUNSET, SUNSET - timedelta(days=4))
        assert not P.due(SUNSET, None)

    def test_calendar_days(self) -> None:
        assert P.days_since_full(at(0, 5), at(23, 55, day_offset=-1)) == 1
