"""NotificationOutbox: once per day, quiet-hour queue collapse, expiry, persistence round trip."""

from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.victron_solar_optimizer.shared.models.notification import Notification
from custom_components.victron_solar_optimizer.shared.models.notification_outbox import NotificationOutbox
from custom_components.victron_solar_optimizer.shared.models.quiet_hours import QuietHours
from custom_components.victron_solar_optimizer.shared.models.send_result import SendResult
from tests.fakes.builders import TZ

NOON = datetime(2026, 6, 15, 12, 0, tzinfo=TZ)
NIGHT = datetime(2026, 6, 15, 23, 0, tzinfo=TZ)


class TestNotificationOutbox:
    def test_once_per_day(self) -> None:
        box = NotificationOutbox(QuietHours())
        n = Notification("plug_sun", "t", "m")
        assert box.decide(n, NOON) is SendResult.SENT
        box.mark_sent(n, NOON)
        assert box.decide(n, NOON + timedelta(hours=1)) is SendResult.SUPPRESSED_DUPLICATE
        assert box.decide(n, NOON + timedelta(days=1)) is SendResult.SENT

    def test_not_once_per_day_always_sent(self) -> None:
        box = NotificationOutbox(QuietHours())
        n = Notification("session_summary", "t", "m", once_per_day=False)
        box.mark_sent(n, NOON)
        assert box.decide(n, NOON) is SendResult.SENT

    def test_quiet_hours_queue_collapses_by_tag_and_flushes(self) -> None:
        box = NotificationOutbox(QuietHours())
        assert box.decide(Notification("a", "t", "old"), NIGHT) is SendResult.QUEUED
        assert box.decide(Notification("a", "t", "new"), NIGHT) is SendResult.QUEUED
        assert box.decide(Notification("b", "t", "x"), NIGHT) is SendResult.QUEUED
        assert [n.message for n in box.queued] == ["new", "x"]
        assert box.take_due(NIGHT + timedelta(hours=2)) == []  # still quiet
        due = box.take_due(datetime(2026, 6, 16, 8, 0, tzinfo=TZ))
        assert [n.tag for n in due] == ["a", "b"] and box.queued == []

    def test_expired_dropped(self) -> None:
        box = NotificationOutbox(QuietHours())
        n = Notification("plug_sun", "t", "m", expires_at=NIGHT + timedelta(hours=1))
        assert box.decide(n, NIGHT) is SendResult.QUEUED
        assert box.take_due(datetime(2026, 6, 16, 8, 0, tzinfo=TZ)) == []
        assert box.decide(n, NIGHT + timedelta(hours=2)) is SendResult.EXPIRED

    def test_queued_duplicate_dropped_at_flush(self) -> None:
        box = NotificationOutbox(QuietHours())
        morning = datetime(2026, 6, 16, 8, 0, tzinfo=TZ)
        n = Notification("a", "t", "m")
        box.decide(n, datetime(2026, 6, 16, 7, 0, tzinfo=TZ))
        box.mark_sent(n, morning)
        assert box.take_due(morning) == []

    def test_round_trip(self) -> None:
        box = NotificationOutbox(QuietHours())
        box.mark_sent(Notification("x", "t", "m"), NOON)
        box.decide(Notification("q", "t", "m", expires_at=NIGHT + timedelta(hours=12),
                                data={"group": "ev"}), NIGHT)
        clone = NotificationOutbox(QuietHours())
        clone.load(box.to_dict())
        assert clone.to_dict() == box.to_dict()
        assert clone.queued[0].data == {"group": "ev"}
        assert clone.decide(Notification("x", "t", "m"), NOON) is SendResult.SUPPRESSED_DUPLICATE

    def test_load_tolerates_garbage(self) -> None:
        box = NotificationOutbox(QuietHours())
        box.load({"log": "bad", "queue": [{"no_tag": 1}]})
        assert box.queued == [] and box.to_dict()["log"] == {}

    def test_log_pruned_to_today(self) -> None:
        box = NotificationOutbox(QuietHours())
        box.mark_sent(Notification("old", "t", "m"), NOON)
        box.mark_sent(Notification("new", "t", "m"), NOON + timedelta(days=1))
        assert list(box.to_dict()["log"]) == ["new"]
