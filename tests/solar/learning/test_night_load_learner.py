"""NightLoadLearner and the sunrise outlook that uses it (30 Nov: evening load over the whole night)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.solar.domain.learning.night_load_learner import NightLoadLearner
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING
from tests.solar.solar_builders import NOON, at, evaluate, forecast, snapshot
from tests.solar.domain.test_economics import TOMORROW

L = NightLoadLearner(DEFAULT_TUNING)


def run_night(learner: NightLoadLearner, watts: float, hours: float, step_min: int = 1,
              gap_at: float | None = None) -> float | None:
    t = at(17)
    result = None
    n = int(hours * 60 / step_min)
    for i in range(n + 1):
        if gap_at is not None and abs(i * step_min / 60 - gap_at) < 1e-9:
            t += timedelta(minutes=30)                      # sample gap: not counted
        assert learner.add(t, watts, night=True) is None
        t += timedelta(minutes=step_min)
    result = learner.add(t, watts, night=False)            # first day sample
    return result


class TestLearner:
    def test_mean_of_a_full_night(self) -> None:
        assert run_night(NightLoadLearner(DEFAULT_TUNING), 450, 12) == pytest.approx(0.45)

    def test_short_night_ignored(self) -> None:
        assert run_night(NightLoadLearner(DEFAULT_TUNING), 450, 4) is None

    def test_gap_not_counted(self) -> None:
        assert run_night(NightLoadLearner(DEFAULT_TUNING), 600, 10, gap_at=5) == pytest.approx(0.6)

    def test_day_samples_do_nothing(self) -> None:
        learner = NightLoadLearner(DEFAULT_TUNING)
        assert learner.add(NOON, 2000, night=False) is None

    def test_missing_samples_break_the_integration(self) -> None:
        learner = NightLoadLearner(DEFAULT_TUNING)
        learner.add(at(18), 500, night=True)
        learner.add(at(19), None, night=True)              # consumption unavailable
        assert learner.add(at(20), 500, night=True) is None
        assert learner.add(at(21), 0, night=False) is None  # only 1 h covered

    def test_blend(self) -> None:
        assert L.blend(None, 0.42) == 0.42
        assert L.blend(0.5, 0.3) == pytest.approx(0.44)
        assert L.blend(None, 9.0) == DEFAULT_TUNING.night_kw_max
        assert L.blend(None, 0.0) == DEFAULT_TUNING.night_kw_min

    def test_memory_round_trip(self) -> None:
        m = SolarMemory(night_house_kw=0.43)
        assert SolarMemory.from_dict(m.to_dict()).night_house_kw == 0.43
        assert SolarMemory.from_dict({"pv_scale": 1.2}).night_house_kw is None


class TestOutlook:
    def evening(self, memory: SolarMemory):  # noqa: ANN201
        return evaluate(snap=snapshot(now=at(20), soc=91, pv15=0, pv60=0, house=1000, house60=1000,
                                      sun=TOMORROW),
                        fc=forecast(remaining=0, next_hour=0, tomorrow=17.4, cons_tomorrow=17.9),
                        memory=memory).outlook

    def test_evening_load_only_for_the_first_two_hours(self) -> None:
        o = self.evening(SolarMemory(last_full_charge=NOON, night_house_kw=0.4))
        assert o.hours_to_sunrise == pytest.approx(12.0)
        assert o.overnight_need_kwh == pytest.approx((1.0 * 2 + 0.4 * 10) / 0.95)
        assert o.soc_at_sunrise_pct == pytest.approx(91 - (6.0 / 0.95) / 16 * 100)

    def test_default_night_load_until_learned(self) -> None:
        o = self.evening(SolarMemory(last_full_charge=NOON))
        assert o.overnight_need_kwh == pytest.approx((1.0 * 2 + 0.5 * 10) / 0.95)
