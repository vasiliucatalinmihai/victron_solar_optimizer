"""TimeWindow: contains, duration, fraction_elapsed, remaining, shifted."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.shared.models.time_window import TimeWindow
from tests.fakes.builders import T0

H = timedelta(hours=1)


class TestTimeWindow:
    def test_contains_is_half_open(self) -> None:
        w = TimeWindow(T0, T0 + 2 * H)
        assert w.contains(T0) and w.contains(T0 + H)
        assert not w.contains(T0 + 2 * H) and not w.contains(T0 - H)

    def test_duration_and_fraction(self) -> None:
        w = TimeWindow(T0, T0 + 4 * H)
        assert w.duration == 4 * H
        assert w.fraction_elapsed(T0 - H) == 0
        assert w.fraction_elapsed(T0 + H) == pytest.approx(0.25)
        assert w.fraction_elapsed(T0 + 5 * H) == 1

    def test_remaining(self) -> None:
        w = TimeWindow(T0, T0 + 4 * H)
        assert w.remaining(T0 - H) == 4 * H
        assert w.remaining(T0 + H) == 3 * H
        assert w.remaining(T0 + 9 * H) == timedelta(0)

    def test_shifted(self) -> None:
        w = TimeWindow(T0, T0 + 4 * H).shifted(-2 * H, timedelta(0))
        assert w == TimeWindow(T0 - 2 * H, T0 + 4 * H)

    def test_empty_window(self) -> None:
        w = TimeWindow(T0, T0)
        assert not w.contains(T0)
        assert w.fraction_elapsed(T0) == 1

    def test_rejects_reversed(self) -> None:
        with pytest.raises(ValueError):
            TimeWindow(T0, T0 - H)
