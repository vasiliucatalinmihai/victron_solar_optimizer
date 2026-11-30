"""FakeClock and the Clock base helpers (today, is_sun_up)."""

from __future__ import annotations

from datetime import time, timedelta

from tests.fakes.builders import T0
from tests.fakes.fake_clock import FakeClock


class TestFakeClock:
    def test_sun_and_advance(self) -> None:
        c = FakeClock(T0, sunrise=time(6), sunset=time(20))
        assert c.is_sun_up(c.now()) and c.today() == T0.date()
        c.advance(timedelta(hours=9))
        assert not c.is_sun_up(c.now())
        assert c.sun_window(T0.date()).duration == timedelta(hours=14)
