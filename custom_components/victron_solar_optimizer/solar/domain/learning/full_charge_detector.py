"""Detects a full house battery (records the last full charge, ends balancing)."""

from __future__ import annotations

from datetime import datetime

from ..solar_tuning import SolarTuning


class FullChargeDetector:
    """Detects a full house battery (spec 1.1 branch 1). Call ``observe`` every minute.

    Two paths, as the YAML:
    - crossing: SoC > 98.8 continuously for 30 min fires once per episode (numeric_state "above
      98.8 for 30 min"). Like the HA trigger it needs a real crossing: it is armed only after a
      SoC <= 98.8 was observed, so a restart with a full battery does not fire it;
    - stable: SoC >= 99, unchanged for >= 30 min and >= 2 h since the last full record (catches a
      lost ``for:`` after a restart and re-records every 2 h while the battery stays full).
    The detector only tells; recording and ending balancing is the controller's job (no direct
    Victron write, bug B6).
    """

    def __init__(self, tuning: SolarTuning) -> None:
        self._t = tuning
        self._above_since: datetime | None = None
        self._armed = False

    def observe(self, now: datetime, soc: float | None, soc_last_changed: datetime | None,
                last_full: datetime | None) -> datetime | None:
        """Return ``now`` when a full charge is to be recorded, else None."""
        t = self._t
        if soc is None:
            return None
        if soc > t.full_cross_soc:
            if self._armed and self._above_since is None:
                self._above_since = now
            if self._armed and self._above_since is not None and now - self._above_since >= t.full_cross_for:
                self._armed = False
                self._above_since = None
                return now
        else:
            self._above_since = None
            self._armed = True
        if (soc >= t.full_stable_soc and soc_last_changed is not None
                and now - soc_last_changed >= t.full_stable_for
                and (last_full is None or now - last_full >= t.full_repeat_after)):
            return now
        return None

    def reset(self) -> None:
        self._above_since = None
        self._armed = False
