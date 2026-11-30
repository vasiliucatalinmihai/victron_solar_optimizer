"""SessionAccountant: real-dt split, sessions span the plug-in (B8), gaps, persistence."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.victron_solar_optimizer.ev.domain.models.charge_session import ChargeSession
from custom_components.victron_solar_optimizer.ev.domain.session.session_accountant import SessionAccountant
from tests.ev.ev_builders import T0

S = timedelta(seconds=1)


class TestSplit:
    a = SessionAccountant()

    def test_split_sums_to_total(self) -> None:
        sp = self.a.split(3000, 1000, 500, 3600)
        assert (sp.total_kwh, sp.grid_kwh, sp.battery_kwh, sp.solar_kwh) == pytest.approx((3, 1, 0.5, 1.5))
        sp = self.a.split(1000, 2000, 500, 3600)
        assert (sp.grid_kwh, sp.battery_kwh, sp.solar_kwh) == pytest.approx((1, 0, 0))
        sp = self.a.split(1000, 0, 0, 3600)
        assert sp.solar_kwh == pytest.approx(1)

    def test_below_50w_is_zero(self) -> None:
        assert self.a.split(50, 0, 0, 3600).total_kwh == 0


class TestObserve:
    def test_real_dt(self) -> None:
        a = SessionAccountant()
        a.observe(T0, True, 3600, 0, 0)
        step = a.observe(T0 + 45 * S, True, 0, 0, 0)          # 45 s at 3600 W
        assert step.split.total_kwh == pytest.approx(0.045)
        step = a.observe(T0 + 75 * S, True, 0, 0, 0)          # 30 s at 0 W
        assert step.split.total_kwh == 0
        assert a.session is not None and a.session.total_kwh == pytest.approx(0.045)

    def test_gap_skipped(self) -> None:
        a = SessionAccountant()
        a.observe(T0, True, 3600, 0, 0)
        assert a.observe(T0 + 121 * S, True, 3600, 0, 0).split.total_kwh == 0
        assert a.observe(T0 + 151 * S, True, 3600, 0, 0).split.total_kwh == pytest.approx(0.03)

    def test_session_spans_solar_stop_start_b8(self) -> None:
        a = SessionAccountant()
        first = a.observe(T0, True, 2000, 0, 0, soc=40)
        assert first.started and first.session is not None and first.session.soc_at_start == 40
        t = T0
        for power in (2000, 2000, 0, 0, 0, 2000, 2000):     # solar stop and restart, still plugged
            t += 30 * S
            step = a.observe(t, True, power, 0, 0)
            assert not step.started and step.ended is None
        assert a.session is not None and a.session.started_at == T0
        assert a.session.total_kwh == pytest.approx(2000 * 30 * 4 / 3.6e6)

    def test_short_disconnect_keeps_session_then_grace_ends_it(self) -> None:
        a = SessionAccountant()
        a.observe(T0, True, 0, 0, 0)
        a.observe(T0 + 60 * S, False, 0, 0, 0)
        a.observe(T0 + 120 * S, True, 0, 0, 0)               # glitch: reconnected, same session
        assert a.observe(T0 + 9 * 60 * S, False, 0, 0, 0).ended is None
        assert a.observe(T0 + 19 * 60 * S - S, False, 0, 0, 0).ended is None
        step = a.observe(T0 + 19 * 60 * S, False, 0, 0, 0)
        assert step.ended is not None and step.ended.ended_at == T0 + 9 * 60 * S
        assert step.ended.started_at == T0

    def test_end_time_is_first_disconnect(self) -> None:
        a = SessionAccountant()
        a.observe(T0, True, 0, 0, 0)
        a.observe(T0 + 60 * S, False, 0, 0, 0)
        step = a.observe(T0 + 11 * 60 * S, False, 0, 0, 0)
        assert step.ended is not None and step.ended.ended_at == T0 + 60 * S and a.session is None
        assert a.observe(T0 + 12 * 60 * S, True, 0, 0, 0).started

    def test_persistence(self) -> None:
        a = SessionAccountant()
        a.observe(T0, True, 3600, 0, 0)
        b = SessionAccountant()
        b.restore(a.session, a.to_dict())
        assert b.observe(T0 + 30 * S, True, 0, 0, 0).split.total_kwh == pytest.approx(0.03)
        c = SessionAccountant()
        c.restore(ChargeSession(T0, ended_at=T0), {"last_at": "garbage"})
        assert c.session is None
