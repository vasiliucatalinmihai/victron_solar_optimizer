"""Outcome of NotifyService.async_send."""

from __future__ import annotations

from enum import StrEnum


class SendResult(StrEnum):
    """Outcome of NotifyService.async_send."""

    SENT = "sent"
    QUEUED = "queued"                              # quiet hours: delivered at quiet end
    SUPPRESSED_DUPLICATE = "suppressed_duplicate"  # once_per_day and already sent today
    EXPIRED = "expired"                            # expires_at reached before delivery
    NO_TARGETS = "no_targets"
    DRY_RUN = "dry_run"                            # module in shadow mode: logged, not sent
