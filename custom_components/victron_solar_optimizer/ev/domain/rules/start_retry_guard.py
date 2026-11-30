"""Bounded start retries: after 3 switch-on attempts without the charger starting, latch a fault (B11 fix)."""

from __future__ import annotations

from datetime import datetime

from ..tuning import DEFAULT_TUNING, EvTuning


class StartRetryGuard:
    """Bounded start retries (B11 fix: the YAML re-sent switch.on every 30 s forever).

    Usage per tick while the decision is START: ``allow(now)`` -> issue switch on ->
    ``record_attempt(now)``. ``observe(now, switch_on, wants_start)`` resets the counter when the
    switch reports on or the decision no longer wants a start. After ``start_max_attempts``
    attempts the guard latches ``faulted`` (the caller notifies once via ``take_new_fault``);
    it allows a fresh series after ``fault_retry_after``. Attempts are at least
    ``start_attempt_spacing`` (25 s) apart, so an early tick seconds after a switch-on (before the
    charger state updated) does not burn an attempt; the YAML retried every 30 s.
    """

    def __init__(self, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._t = tuning
        self.attempts = 0
        self.faulted_at: datetime | None = None
        self.last_attempt_at: datetime | None = None
        self._fault_reported = True

    @property
    def faulted(self) -> bool:
        return self.faulted_at is not None

    def observe(self, now: datetime, switch_on: bool, wants_start: bool) -> None:
        if switch_on or not wants_start:
            self.reset()
        elif self.faulted_at is not None and now - self.faulted_at >= self._t.fault_retry_after:
            self.attempts = 0
            self.faulted_at = None

    def allow(self, now: datetime) -> bool:
        if self.faulted_at is not None:
            return False
        last = self.last_attempt_at
        return last is None or now - last >= self._t.start_attempt_spacing

    def record_attempt(self, now: datetime) -> None:
        self.attempts += 1
        self.last_attempt_at = now
        if self.attempts >= self._t.start_max_attempts and self.faulted_at is None:
            self.faulted_at = now
            self._fault_reported = False

    def take_new_fault(self) -> bool:
        """True once after a new fault latched (to send the charger_fault notification)."""
        if self.faulted_at is not None and not self._fault_reported:
            self._fault_reported = True
            return True
        return False

    def reset(self) -> None:
        self.attempts = 0
        self.faulted_at = None
        self.last_attempt_at = None
        self._fault_reported = True

    def as_dict(self) -> dict[str, object]:
        return {"start_attempts": self.attempts,
                "fault_since": self.faulted_at.isoformat() if self.faulted_at else None}



