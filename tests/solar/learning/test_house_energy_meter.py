"""HouseEnergyMeter: real-dt integration, midnight roll, completeness (YAML last_reset 00:00 rule)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.solar.domain.learning.house_energy_meter import HouseEnergyMeter
from tests.solar.solar_builders import at


def feed(meter: HouseEnergyMeter, start, minutes: int, w: float, step: int = 1) -> None:  # noqa: ANN001
    for i in range(0, minutes + 1, step):
        meter.add(start + timedelta(minutes=i), w)


class TestMeter:
    def test_started_mid_day_is_incomplete(self) -> None:
        m = HouseEnergyMeter()
        feed(m, at(10), 60, 1000)
        assert m.today_kwh(at(11)) == pytest.approx(1.0)
        assert not m.complete

    def test_midnight_roll_complete(self) -> None:
        m = HouseEnergyMeter()
        feed(m, at(23, 0), 59, 600)
        feed(m, at(0, 0, day_offset=1), 120, 1200)
        assert m.complete and m.day == at(0, day_offset=1).date()
        assert m.today_kwh(at(2, 0, day_offset=1)) == pytest.approx(2.4)

    def test_gap_over_midnight_incomplete(self) -> None:
        m = HouseEnergyMeter(max_gap=timedelta(minutes=10))
        feed(m, at(22, 0), 60, 600)
        feed(m, at(0, 30, day_offset=1), 30, 600)
        assert not m.complete

    def test_negative_power_clamped(self) -> None:
        m = HouseEnergyMeter()
        feed(m, at(10), 60, -500)
        assert m.total_kwh == 0.0

    def test_persist_and_restore(self) -> None:
        m = HouseEnergyMeter()
        feed(m, at(23, 0), 59, 600)
        feed(m, at(0, 0, day_offset=1), 60, 1000)
        restored = HouseEnergyMeter()
        restored.restore(m.to_dict())
        assert restored.complete and restored.total_kwh == pytest.approx(m.total_kwh)
        restored.add(at(1, 5, day_offset=1), 1000)                      # 5-min gap bridged
        assert restored.total_kwh == pytest.approx(m.total_kwh + 1000 * 5 / 60 / 1000)

    def test_other_day_reads_zero(self) -> None:
        m = HouseEnergyMeter()
        feed(m, at(10), 10, 1000)
        assert m.today_kwh(at(10, day_offset=1)) == 0.0
