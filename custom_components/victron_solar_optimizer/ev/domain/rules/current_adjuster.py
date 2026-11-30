"""Charging current from the available headroom: start value, +3 A ramp, 2 A deadband, drop straight down."""

from __future__ import annotations

from ..tuning import DEFAULT_TUNING, EvTuning


class CurrentAdjuster:
    """Charging current from the available headroom (spec 2.1 "Current target").

    amps = int(headroom / (volts * phases)) clamped to [min_a, max_a].
    - ``solar_start``: that value directly (from the 5-min mean).
    - ``adjust`` (instantaneous headroom): up by at most +3 A per change when the wish is >= 2 A
      above the current limit; straight down when >= 2 A below; otherwise keep (deadband).
    The result is always within [min_a, max_a].
    """

    def __init__(self, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._t = tuning

    @staticmethod
    def amps_for(headroom_w: float, volts: float, phases: int, min_a: int, max_a: int) -> int:
        raw = int(max(headroom_w, 0.0) / (max(volts, 1.0) * max(phases, 1)))
        return int(min(max(raw, min_a), max_a))

    def solar_start(self, head5_w: float, volts: float, phases: int, min_a: int, max_a: int) -> int:
        return self.amps_for(head5_w, volts, phases, min_a, max_a)

    def adjust(self, current_a: int, headroom_w: float, volts: float, phases: int,
               min_a: int, max_a: int) -> int:
        want = self.amps_for(headroom_w, volts, phases, min_a, max_a)
        if want >= current_a + self._t.deadband_a:
            result = min(want, current_a + self._t.ramp_up_a)
        elif want <= current_a - self._t.deadband_a:
            result = want
        else:
            result = current_a
        return int(min(max(result, min_a), max_a))

    def target_amps(self, current_a: int, headroom_w: float, volts: float, phases: int,
                    max_a: int, min_a: int | None = None) -> int:
        """Architecture alias of ``adjust`` (min_a defaults to the tuning minimum)."""
        return self.adjust(current_a, headroom_w, volts, phases,
                           self._t.min_amps if min_a is None else min_a, max_a)
