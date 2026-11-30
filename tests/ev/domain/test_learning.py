"""Car current learner (spec 2.5) and usage tracker (spec 2.2)."""

from __future__ import annotations

from datetime import timedelta

from custom_components.victron_solar_optimizer.ev.domain.learning.car_current_learner import CarCurrentLearner
from custom_components.victron_solar_optimizer.ev.domain.learning.usage_tracker import UsageTracker
from tests.ev.ev_builders import T0

SETTLED = T0 - timedelta(seconds=180)


class TestCarCurrentLearner:
    l = CarCurrentLearner()

    def test_car_limited_stores_actual_even_lower(self) -> None:
        assert self.l.observe(T0, True, 25, 16.1, 50, SETTLED, 18.0, 12.0) == (16.1, 12.0)

    def test_not_car_limited_ratchets_up_only(self) -> None:
        assert self.l.observe(T0, True, 16, 15.0, 50, SETTLED, 14.0, None) == (15.0, None)
        assert self.l.observe(T0, True, 16, 14.0, 50, SETTLED, 15.0, None) == (15.0, None)

    def test_high_above_80(self) -> None:
        assert self.l.observe(T0, True, 25, 12.94, 80, SETTLED, 16.1, None) == (16.1, 12.9)

    def test_conditions(self) -> None:
        young = T0 - timedelta(seconds=179)
        assert self.l.observe(T0, True, 25, 16.0, 50, young, None, None) == (None, None)
        assert self.l.observe(T0, False, 25, 16.0, 50, SETTLED, None, None) == (None, None)
        assert self.l.observe(T0, True, 25, 3.0, 50, SETTLED, None, None) == (None, None)
        assert self.l.observe(T0, True, 25, 16.2, 50, SETTLED, 16.0, None) == (16.0, None)  # < 0.3 A
        assert self.l.observe(T0, True, 25, 16.0, 50, None, None, None) == (16.0, None)


class TestUsageTracker:
    u = UsageTracker()

    def test_on_soc(self) -> None:
        assert self.u.on_soc(0.0, 60.0, 55.0) == 5.0
        assert self.u.on_soc(5.0, 55.0, 60.0) == 5.0      # charge, not use
        assert self.u.on_soc(5.0, 60.0, 20.0) == 5.0      # drop >= 40: glitch
        assert self.u.on_soc(5.0, 60.0, 20.1) == 44.9
        assert self.u.on_soc(5.0, None, 50.0) == 5.0
        assert self.u.on_soc(5.0, 50.0, 0.0) == 5.0       # 0 % is never a reading

    def test_rollover_keeps_14(self) -> None:
        hist = [float(i) for i in range(14)]
        out = self.u.rollover(hist, 3.26)
        assert len(out) == 14 and out[-1] == 3.3 and out[0] == 1.0

    def test_daily_use(self) -> None:
        assert self.u.daily_use([]) == 17.0
        assert self.u.daily_use([10.0, 0.0]) == 17.0
        assert self.u.daily_use([10.0, 0.0, 5.0]) == 5.0     # zero days count
        assert self.u.days_left(60.0, 25.0, [10.0, 10.0, 10.0]) == 3.5
        assert self.u.days_left(None, 25.0, []) == 0.0
