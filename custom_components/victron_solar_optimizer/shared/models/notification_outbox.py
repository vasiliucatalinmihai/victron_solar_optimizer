"""Pure bookkeeping behind NotifyService: once-per-day log and the quiet-hours queue."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any

from .notification import Notification
from .quiet_hours import QuietHours
from .send_result import SendResult


class NotificationOutbox:
    """Pure bookkeeping behind NotifyService: once-per-day log and the quiet-hours queue.

    - ``decide(n, now)``: EXPIRED / SUPPRESSED_DUPLICATE / QUEUED (enqueued, collapsed by tag,
      latest wins) / SENT (caller must deliver it and then call ``mark_sent``).
    - ``take_due(now)``: when not quiet, pops the queued items that are still valid and not
      duplicates; the caller delivers them and calls ``mark_sent`` for each.
    - The log keeps only today's entries (``{tag: iso date}``), as the YAML ``ev_notify_log``.
    ``now`` is a local timezone-aware datetime; "today" is ``now.date()``.
    """

    def __init__(self, quiet: QuietHours) -> None:
        self._quiet = quiet
        self._log: dict[str, str] = {}
        self._queue: dict[str, Notification] = {}

    @property
    def quiet(self) -> QuietHours:
        return self._quiet

    @property
    def queued(self) -> list[Notification]:
        return list(self._queue.values())

    def decide(self, n: Notification, now: datetime) -> SendResult:
        if n.is_expired(now):
            return SendResult.EXPIRED
        if self._is_duplicate(n, now.date()):
            return SendResult.SUPPRESSED_DUPLICATE
        if self._quiet.is_quiet(now):
            self._queue.pop(n.tag, None)
            self._queue[n.tag] = n
            return SendResult.QUEUED
        return SendResult.SENT

    def take_due(self, now: datetime) -> list[Notification]:
        """Queued items to deliver now (empty while quiet). Expired and duplicate items are dropped."""
        if self._quiet.is_quiet(now) or not self._queue:
            return []
        due = [n for n in self._queue.values()
               if not n.is_expired(now) and not self._is_duplicate(n, now.date())]
        self._queue.clear()
        return due

    def mark_sent(self, n: Notification, now: datetime) -> None:
        """Record a delivery (always, also when once_per_day is False) and prune older days."""
        today = now.date().isoformat()
        self._log = {k: v for k, v in self._log.items() if v == today}
        self._log[n.tag] = today

    def to_dict(self) -> dict[str, Any]:
        return {"log": dict(self._log), "queue": [n.to_dict() for n in self._queue.values()]}

    def load(self, raw: Mapping[str, Any]) -> None:
        log = raw.get("log") or {}
        self._log = {str(k): str(v) for k, v in log.items()} if isinstance(log, Mapping) else {}
        self._queue = {}
        for item in raw.get("queue") or []:
            try:
                n = Notification.from_dict(item)
            except (KeyError, TypeError, ValueError):
                continue
            self._queue[n.tag] = n

    def _is_duplicate(self, n: Notification, today: date) -> bool:
        return n.once_per_day and self._log.get(n.tag) == today.isoformat()
