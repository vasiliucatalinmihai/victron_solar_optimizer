"""Sends phone notifications with quiet hours (queued, not dropped) and once-per-day-per-tag limits."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable
from datetime import datetime

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_time

from ..models.notification import Notification
from ..models.notification_outbox import NotificationOutbox
from ..models.quiet_hours import QuietHours
from ..models.send_result import SendResult
from .clock import Clock
from .storage_section import StorageSection

_LOGGER = logging.getLogger(__name__)


class NotifyService:
    """Sends phone notifications with quiet hours (queued, not dropped) and once-per-day-per-tag limits.

    - Once per day per tag: the ``{tag: date}`` log is persisted in ``section`` (survives restarts).
    - Quiet hours: the notification is queued (persisted, collapsed by tag, latest wins) and
      delivered at ``quiet.next_end`` via ``async_track_point_in_time``; expired items are dropped.
    - Calls ``notify.<target>`` for every target with ``data = {"tag": n.tag, **n.data}``.
    Lifecycle: ``await async_start()`` (loads the section, flushes/schedules the queue), ``stop()``.
    """

    _TARGET_RE = re.compile(r"^[a-z0-9_]+$")

    def __init__(self, hass: HomeAssistant, targets: Iterable[str], clock: Clock,
                 section: StorageSection, quiet: QuietHours | None = None) -> None:
        self._hass = hass
        self._targets = self._clean_targets(targets)
        self._clock = clock
        self._section = section
        self._outbox = NotificationOutbox(quiet or QuietHours())
        self._unsub_flush: Callable[[], None] | None = None

    @property
    def targets(self) -> list[str]:
        return list(self._targets)

    @property
    def queued(self) -> list[Notification]:
        return self._outbox.queued

    async def async_start(self) -> None:
        await self._section.async_load()
        self._outbox.load(self._section.data)
        await self._async_flush_due()

    def stop(self) -> None:
        if self._unsub_flush is not None:
            self._unsub_flush()
            self._unsub_flush = None

    async def async_send(self, n: Notification, now: datetime | None = None) -> SendResult:
        """Send now, queue for the end of quiet hours, or suppress (see SendResult)."""
        now = now or self._clock.now()
        if not self._targets:
            return SendResult.NO_TARGETS
        result = self._outbox.decide(n, now)
        if result is SendResult.SENT:
            await self._async_deliver(n, now)
        elif result is SendResult.QUEUED:
            self._persist()
            self._schedule_flush(now)
        _LOGGER.debug("Notification %s: %s", n.tag, result)
        return result

    async def _async_deliver(self, n: Notification, now: datetime) -> None:
        payload = {"title": n.title, "message": n.message, "data": {"tag": n.tag, **dict(n.data)}}
        for target in self._targets:
            try:
                await self._hass.services.async_call("notify", target, payload, blocking=True)
            except Exception:  # noqa: BLE001 - continue_on_error, as the YAML script
                _LOGGER.warning("notify.%s failed for %s", target, n.tag, exc_info=True)
        self._outbox.mark_sent(n, now)
        self._persist()

    async def _async_flush_due(self) -> None:
        now = self._clock.now()
        for n in self._outbox.take_due(now):
            await self._async_deliver(n, now)
        self._persist()
        if self._outbox.queued:
            self._schedule_flush(now)

    def _schedule_flush(self, now: datetime) -> None:
        if self._unsub_flush is not None:
            return
        self._unsub_flush = async_track_point_in_time(
            self._hass, self._on_quiet_end, self._outbox.quiet.next_end(now)
        )

    @callback
    def _on_quiet_end(self, _at: datetime) -> None:
        self._unsub_flush = None
        self._hass.async_create_task(self._async_flush_due(), "victron_solar_optimizer notify flush")

    def _persist(self) -> None:
        self._section.replace(self._outbox.to_dict())

    def _clean_targets(self, targets: Iterable[str]) -> list[str]:
        cleaned = []
        for raw in targets or []:
            name = str(raw).strip().removeprefix("notify.")
            if self._TARGET_RE.match(name):
                cleaned.append(name)
            else:
                _LOGGER.warning("Ignoring invalid notify target %r", raw)
        return cleaned
