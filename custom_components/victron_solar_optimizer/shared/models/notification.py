"""One phone notification (tag, text, limits)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class Notification:
    """One phone notification.

    ``tag`` identifies it for once-per-day limiting and for collapsing queued items (latest wins);
    it is also passed to the phone as ``data.tag`` so a newer one replaces the older on the phone.
    ``data`` is merged into the notify service ``data`` (e.g. ``{"group": "ev"}``).
    """

    tag: str
    title: str
    message: str
    once_per_day: bool = True
    expires_at: datetime | None = None
    data: Mapping[str, Any] = field(default_factory=dict)

    def is_expired(self, now: datetime) -> bool:
        return self.expires_at is not None and now >= self.expires_at

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly form (for the persisted quiet-hours queue)."""
        return {
            "tag": self.tag,
            "title": self.title,
            "message": self.message,
            "once_per_day": self.once_per_day,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "data": dict(self.data),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Notification:
        expires = raw.get("expires_at")
        return cls(
            tag=str(raw["tag"]),
            title=str(raw.get("title", "")),
            message=str(raw.get("message", "")),
            once_per_day=bool(raw.get("once_per_day", True)),
            expires_at=datetime.fromisoformat(expires) if expires else None,
            data=dict(raw.get("data") or {}),
        )
