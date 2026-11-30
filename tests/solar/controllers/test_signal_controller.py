"""SignalController: house-without-EV (X4), means, meter."""

from __future__ import annotations

from datetime import timedelta

import pytest

from tests.solar.controllers.solar_stack import CONS, PV, SolarStack
from tests.solar.solar_builders import at, car


class TestSignals:
    def test_ev_subtracted_only_when_in_house_load(self) -> None:
        s = SolarStack(house_w=3500)
        s.bus.publish(car(published_at=at(12), power_w=2800.0, included_in_house_load=True))
        s.signals.sample()
        assert s.signals.means().house_no_ev_w == pytest.approx(700)
        s.bus.publish(car(published_at=at(12), power_w=2800.0, included_in_house_load=False))
        s.signals.sample()
        assert s.signals.means().house_no_ev_w == pytest.approx(3500)

    def test_floored_at_zero_and_stale_demand_ignored(self) -> None:
        s = SolarStack(house_w=1000)
        s.bus.publish(car(published_at=at(12), power_w=2800.0))
        s.signals.sample()
        assert s.signals.means().house_no_ev_w == 0.0
        s.clock.advance(timedelta(minutes=5))                          # demand older than 3 min
        s.signals.sample()
        assert s.signals.means().house_no_ev_w == 1000

    def test_means_over_time(self) -> None:
        s = SolarStack(pv_w=1000)
        s.signals.sample()
        s.clock.advance(timedelta(minutes=10))
        s.hass.states.set(PV, "4000", {"unit_of_measurement": "W"})
        s.signals.sample()
        s.clock.advance(timedelta(minutes=5))
        m = s.signals.means()
        assert m.pv_mean15_w == pytest.approx((1000 * 10 + 4000 * 5) / 15)
        assert m.pv_mean60_w == pytest.approx((1000 * 10 + 4000 * 5) / 15)

    def test_unavailable_consumption(self) -> None:
        s = SolarStack()
        s.hass.states.set(CONS, "unavailable")
        s.signals.sample()
        assert s.signals.means().house_no_ev_w is None

    def test_start_subscribes(self) -> None:
        s = SolarStack()
        s.signals.start(s.scheduler)
        track = s.scheduler.active("track")[0]
        assert PV in track.arg and CONS in track.arg
        s.signals.stop()
        assert s.scheduler.active("track") == []
