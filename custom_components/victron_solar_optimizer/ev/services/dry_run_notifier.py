"""Sends EV notifications through NotifyService, or only logs them while the EV module is in dry run."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from ...shared.models.notification import Notification
from ...shared.models.send_result import SendResult

_LOGGER = logging.getLogger(__name__)


class DryRunNotifier:
    """Sends EV notifications through NotifyService, or only logs them while the EV module is in dry run.

    In shadow mode the YAML still sends its own notifications; sending ours too would duplicate
    every message on the phones. Dry-run messages are not recorded in the once-per-day log, so
    the first real message after cutover is not suppressed.
    """

    def __init__(self, send: Callable[[Notification, datetime], Awaitable[SendResult]],
                 dry_run_fn: Callable[[], bool]) -> None:
        self._send = send
        self._dry_run_fn = dry_run_fn
        self.last_suppressed: list[str] = []

    async def async_send(self, notification: Notification, now: datetime) -> SendResult:
        """Send, or log and return DRY_RUN."""
        if self._dry_run_fn():
            text = f"{notification.tag}: {notification.title} - {notification.message}"
            _LOGGER.info("EV dry run: would notify %s", text)
            self.last_suppressed = [f"{now.isoformat()} {text}", *self.last_suppressed][:10]
            return SendResult.DRY_RUN
        return await self._send(notification, now)
