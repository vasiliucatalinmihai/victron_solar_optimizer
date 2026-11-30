"""QuietHours: wrap-around midnight, boundaries, next_end and DST wall time."""

from __future__ import annotations

from datetime import datetime, time

from custom_components.victron_solar_optimizer.shared.models.quiet_hours import QuietHours
from tests.fakes.builders import TZ


def at(h: int, m: int = 0, day: int = 15, month: int = 6) -> datetime:
    return datetime(2026, month, day, h, m, tzinfo=TZ)


class TestQuietHours:
    def test_default_22_to_08(self) -> None:
        q = QuietHours()
        assert q.is_quiet(at(22))
        assert q.is_quiet(at(23, 59))
        assert q.is_quiet(at(0))
        assert q.is_quiet(at(7, 59))
        assert not q.is_quiet(at(8))
        assert not q.is_quiet(at(21, 59))
        assert not q.is_quiet(at(12))

    def test_non_wrapping_window(self) -> None:
        q = QuietHours(time(13), time(15))
        assert q.is_quiet(at(13)) and q.is_quiet(at(14, 59))
        assert not q.is_quiet(at(15)) and not q.is_quiet(at(12, 59))

    def test_equal_start_end_never_quiet(self) -> None:
        q = QuietHours(time(8), time(8))
        assert not q.is_quiet(at(8)) and not q.is_quiet(at(3))

    def test_next_end(self) -> None:
        q = QuietHours()
        assert q.next_end(at(23)) == at(8, day=16)
        assert q.next_end(at(3)) == at(8, day=15)
        assert q.next_end(at(8)) == at(8, day=16)
        assert q.next_end(at(12)) == at(8, day=16)

    def test_next_end_keeps_wall_time_across_dst(self) -> None:
        # Europe/Bucharest: DST ends 2026-10-25 04:00 -> 03:00
        end = QuietHours().next_end(datetime(2026, 10, 24, 23, 0, tzinfo=TZ))
        assert (end.hour, end.minute, end.day) == (8, 0, 25)
        assert end.utcoffset() != datetime(2026, 10, 24, 23, 0, tzinfo=TZ).utcoffset()
