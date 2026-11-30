"""DryRunNotifier: no phone notifications while the EV module is in dry run."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from custom_components.victron_solar_optimizer.ev.services.dry_run_notifier import DryRunNotifier
from custom_components.victron_solar_optimizer.shared.models.notification import Notification
from custom_components.victron_solar_optimizer.shared.models.send_result import SendResult

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


class RecordingSender:
    """Stands in for NotifyService.async_send."""

    def __init__(self) -> None:
        self.sent: list[Notification] = []

    async def async_send(self, n: Notification, now: datetime) -> SendResult:
        self.sent.append(n)
        return SendResult.SENT


class TestDryRunNotifier:
    def _notification(self) -> Notification:
        return Notification(tag="plugged", title="Plugged in", message="Charging on solar")

    def test_dry_run_only_logs(self) -> None:
        sender = RecordingSender()
        notifier = DryRunNotifier(sender.async_send, lambda: True)
        result = asyncio.run(notifier.async_send(self._notification(), NOW))
        assert result is SendResult.DRY_RUN
        assert sender.sent == []
        assert "plugged" in notifier.last_suppressed[0]

    def test_live_sends(self) -> None:
        sender = RecordingSender()
        notifier = DryRunNotifier(sender.async_send, lambda: False)
        assert asyncio.run(notifier.async_send(self._notification(), NOW)) is SendResult.SENT
        assert len(sender.sent) == 1
