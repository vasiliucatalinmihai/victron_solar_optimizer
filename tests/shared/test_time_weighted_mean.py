"""TimeWeightedMean: step-hold, window pruning, held value older than window, partial coverage."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.shared.models.rolling_mean import TimeWeightedMean
from tests.fakes.builders import T0

M = timedelta(minutes=1)


class TestTimeWeightedMean:
    def test_empty_is_none(self) -> None:
        assert TimeWeightedMean(15 * M).mean(T0) is None

    def test_single_sample_holds(self) -> None:
        m = TimeWeightedMean(15 * M)
        m.add(T0, 1000)
        assert m.mean(T0) == 1000
        assert m.mean(T0 + 5 * M) == 1000

    def test_step_hold_weights_by_time(self) -> None:
        m = TimeWeightedMean(60 * M)
        m.add(T0, 0)
        m.add(T0 + 30 * M, 1000)
        # 30 min at 0, 30 min at 1000
        assert m.mean(T0 + 60 * M) == pytest.approx(500)
        # partial coverage: 30 min at 0, 10 min at 1000 -> 250
        assert m.mean(T0 + 40 * M) == pytest.approx(250)

    def test_window_slides_and_holds_value_from_before_window(self) -> None:
        m = TimeWeightedMean(15 * M)
        m.add(T0, 100)
        m.add(T0 + 10 * M, 400)
        # window [T0+5, T0+20]: 5 min at 100, 10 min at 400 -> 300
        assert m.mean(T0 + 20 * M) == pytest.approx(300)
        # long after: only the 400 holds
        assert m.mean(T0 + 120 * M) == pytest.approx(400)
        assert m.sample_count == 1

    def test_unequal_sampling_not_biased_by_count(self) -> None:
        m = TimeWeightedMean(10 * M)
        m.add(T0, 0)
        for s in range(0, 60, 1):  # burst of 60 samples of 1000 in the last minute
            m.add(T0 + 9 * M + timedelta(seconds=s), 1000)
        assert m.mean(T0 + 10 * M) == pytest.approx(100, abs=1)

    def test_out_of_order_ignored_and_same_time_replaces(self) -> None:
        m = TimeWeightedMean(10 * M)
        m.add(T0 + M, 10)
        m.add(T0, 99)
        m.add(T0 + M, 20)
        assert m.latest() == 20
        assert m.sample_count == 1

    def test_clear(self) -> None:
        m = TimeWeightedMean(10 * M)
        m.add(T0, 5)
        m.clear()
        assert m.mean(T0) is None

    def test_rejects_non_positive_window(self) -> None:
        with pytest.raises(ValueError):
            TimeWeightedMean(timedelta(0))
