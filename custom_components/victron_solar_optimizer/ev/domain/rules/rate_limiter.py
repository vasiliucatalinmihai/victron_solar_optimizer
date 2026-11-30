"""Minimum interval between charger current changes (the charger stores the limit in flash)."""

from __future__ import annotations

from datetime import datetime, timedelta


class RateLimiter:
    """Minimum interval between charger current changes (quirk 7: the limit is a stored setting).

    Starts are exempt (the current must be right before switching on). Unknown last change
    (entity never changed / missing) allows the change. The age is compared in minutes rounded to
    0.1 (YAML ``amps_age_min``), so a write that landed a second after the tick does not cost a
    whole extra 30 s tick.
    """

    def allow(self, now: datetime, last_change_at: datetime | None, interval: timedelta,
              is_start: bool) -> bool:
        if is_start or last_change_at is None:
            return True
        return minutes_1dp(now - last_change_at) >= interval.total_seconds() / 60


def minutes_1dp(delta: timedelta) -> float:
    """Minutes rounded to 0.1, as the YAML ``round((now - last_changed).minutes, 1)``."""
    return round(delta.total_seconds() / 60, 1)
