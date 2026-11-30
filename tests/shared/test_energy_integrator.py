"""EnergyIntegrator: real dt, left Riemann, gaps skipped, reset and restore."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.shared.models.energy_integrator import EnergyIntegrator
from tests.fakes.builders import T0

S = timedelta(seconds=1)


class TestEnergyIntegrator:
    def test_first_sample_adds_nothing(self) -> None:
        e = EnergyIntegrator()
        assert e.add(T0, 3600) == 0
        assert e.total_kwh == 0

    def test_left_riemann_with_real_dt(self) -> None:
        e = EnergyIntegrator()
        e.add(T0, 3600)                       # 3.6 kW
        assert e.add(T0 + 30 * S, 0) == pytest.approx(0.03)   # 30 s at 3600 W
        assert e.add(T0 + 62 * S, 7200) == 0                  # 32 s at 0 W
        assert e.add(T0 + 107 * S, 0) == pytest.approx(0.09)  # 45 s at 7200 W
        assert e.total_kwh == pytest.approx(0.12)

    def test_gap_longer_than_max_is_skipped(self) -> None:
        e = EnergyIntegrator(max_gap=timedelta(seconds=120))
        e.add(T0, 3600)
        assert e.add(T0 + 121 * S, 3600) == 0
        assert e.add(T0 + 151 * S, 0) == pytest.approx(0.03)

    def test_gap_equal_to_max_counts(self) -> None:
        e = EnergyIntegrator(max_gap=timedelta(seconds=120))
        e.add(T0, 3600)
        assert e.add(T0 + 120 * S, 0) == pytest.approx(0.12)

    def test_out_of_order_ignored(self) -> None:
        e = EnergyIntegrator()
        e.add(T0 + 60 * S, 1000)
        assert e.add(T0, 1000) == 0
        assert e.last_at == T0 + 60 * S

    def test_reset_credits_open_interval_to_old_period(self) -> None:
        e = EnergyIntegrator()
        e.add(T0, 3600)
        e.add(T0 + 30 * S, 3600)
        closed = e.reset(T0 + 60 * S)
        assert closed == pytest.approx(0.06)
        assert e.total_kwh == 0
        assert e.add(T0 + 90 * S, 0) == pytest.approx(0.03)  # power keeps holding

    def test_restore_and_dict_round_trip(self) -> None:
        e = EnergyIntegrator()
        e.add(T0, 1800)
        e.add(T0 + 60 * S, 1800)
        clone = EnergyIntegrator()
        clone.restore_from_dict(e.to_dict())
        assert clone.total_kwh == pytest.approx(e.total_kwh)
        assert clone.last_at == e.last_at and clone.last_w == 1800
        assert clone.add(T0 + 120 * S, 0) == pytest.approx(0.03)

    def test_restore_then_long_gap_skips(self) -> None:
        e = EnergyIntegrator()
        e.restore(5.0, T0, 2000)
        assert e.add(T0 + timedelta(hours=1), 2000) == 0
        assert e.total_kwh == 5.0

    def test_restore_from_empty_dict(self) -> None:
        e = EnergyIntegrator()
        e.restore_from_dict({})
        assert e.total_kwh == 0 and e.last_at is None
