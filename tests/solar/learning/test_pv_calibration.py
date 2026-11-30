"""PvCalibration: MPPT 21:20 reset fallback, 7-day window, scale clamps (spec 1.4)."""

from __future__ import annotations

from datetime import date

import pytest

from custom_components.victron_solar_optimizer.solar.domain.learning.pv_calibration import MpptYield, PvCalibration
from custom_components.victron_solar_optimizer.solar.domain.models.day_record import DayRecord
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING
from tests.solar.solar_builders import at

CAL = PvCalibration(DEFAULT_TUNING)
NOW = at(23, 55)


class TestPvActual:
    def test_sum_of_today(self) -> None:
        mppts = [MpptYield(4.2, 3.0, at(1)), MpptYield(3.1, 2.0, at(1))]
        assert CAL.pv_actual(mppts, NOW) == pytest.approx(7.3)

    def test_mppt_reset_uses_yesterday_value(self) -> None:
        """MPPT rolled its day at ~21:20: today < 0.1, yesterday changed today after 12:00."""
        mppts = [MpptYield(0.0, 4.5, at(21, 20)), MpptYield(3.1, 2.0, at(1))]
        assert CAL.pv_actual(mppts, NOW) == pytest.approx(7.6)

    def test_yesterday_changed_in_the_morning_is_not_a_reset(self) -> None:
        mppts = [MpptYield(0.05, 4.5, at(9)), MpptYield(3.1, 2.0, at(1))]
        assert CAL.pv_actual(mppts, NOW) == pytest.approx(3.15)

    def test_yesterday_changed_on_another_day_is_not_a_reset(self) -> None:
        mppts = [MpptYield(0.05, 4.5, at(21, 20, day_offset=-1))]
        assert CAL.pv_actual(mppts, NOW) == pytest.approx(0.05)

    def test_unavailable_mppt_invalidates(self) -> None:
        assert CAL.pv_actual([MpptYield(None, 3.0, at(1)), MpptYield(3.0, 1.0, at(1))], NOW) == 0.0
        assert CAL.pv_actual([], NOW) == 0.0


class TestRecord:
    def test_keeps_seven_days_and_scales(self) -> None:
        mem = SolarMemory()
        for i in range(9):
            mem = CAL.record(mem, DayRecord.rounded(date(2026, 11, 1 + i), 12.0, 10.0, 15.0, 20.0))
        assert len(mem.history) == 7 and mem.history[0].day == date(2026, 11, 3)
        assert mem.pv_scale == 1.2 and mem.consumption_scale == 0.75

    def test_invalid_days_skipped(self) -> None:
        hist = [DayRecord(None, 12.0, 10.0, 0.0, 20.0), DayRecord(None, 0.0, 10.0, 10.0, 20.0),
                DayRecord(None, 5.0, 0.9, 10.0, 0.5)]
        # pv: only day 1 valid (day 2 actual 0, day 3 forecast <= 1) -> 1.2 ; cons: day 2 -> 0.5
        assert CAL.scales(hist) == (1.2, 0.5)

    def test_no_valid_day_keeps_current(self) -> None:
        assert CAL.scales([DayRecord(None, 0.0, 0.0, 0.0, 0.0)], 1.43, 0.9) == (1.43, 0.9)

    def test_scale_clamped(self) -> None:
        assert CAL.scales([DayRecord(None, 40.0, 2.0, 1.0, 10.0)]) == (3.0, 0.5)

    def test_yaml_history_example(self) -> None:
        """input_text.victron_solar_forecast_history from the 2026-11-29 fixture; YAML wrote 1.64."""
        rows = [[12.0, 8.8, 14.5, 24.7], [12.5, 10.8, 21.1, 23.2], [21.5, 13.2, 27.4, 22.9],
                [18.1, 9.6, 19.9, 25.8], [2.7, 2.6, 20.2, 24.4], [2.7, 2.5, 14.9, 32.9],
                [1.4, 2.0, 14.1, 26.9]]
        pv, _ = CAL.scales([DayRecord.from_legacy(r) for r in rows])
        assert pv == round(min(max(sum(r[0] for r in rows) / sum(r[1] for r in rows), 0.5), 3), 2)
        assert pv == 1.43
