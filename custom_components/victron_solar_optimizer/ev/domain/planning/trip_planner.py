"""Trip start time from learned car current (below/above 80 %) and a 1 h buffer."""

from __future__ import annotations

from datetime import datetime, timedelta

from ..models.trip_plan import TripPlan
from ..tuning import DEFAULT_TUNING, EvTuning


class TripPlanner:
    """Trip start time from learned car current (below/above 80 %) and a 1 h buffer (spec 2.1).

    ``lo = max(min(80, target) - soc, 0) * kpp``, ``hi = max(target - max(soc, 80), 0) * kpp``
    with kpp = capacity_kwh / 100 (YAML 0.36). Amps: learned low (default max_a) and high
    (default 0.6 * max_a), each capped at max_a. ``start = departure - (lo / P_lo + hi / P_hi) - 1 h``
    with P = amps * volts * phases / 1000. Voltage 0 / None -> 230 V (B16 fix). Grid charging for
    the trip also runs in Solar only mode (kept, B16 note).
    """

    def __init__(self, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._t = tuning

    def plan(self, soc: float, departure: datetime, amps_low: float | None, amps_high: float | None,
             max_amps: float, volts: float | None, phases: int, capacity_kwh: float,
             target_soc: float | None = None) -> TripPlan:
        t = self._t
        target = t.trip_target_soc if target_soc is None else target_soc
        kpp = (capacity_kwh if capacity_kwh and capacity_kwh > 0 else t.default_capacity_kwh) / 100
        v = volts if volts and volts > 0 else t.default_voltage_v
        ph = max(int(phases or 1), 1)
        split = t.trip_split_soc
        lo = max(min(split, target) - soc, 0.0) * kpp
        hi = max(target - max(soc, split), 0.0) * kpp
        a_lo = min(max_amps, amps_low if amps_low else max_amps)
        a_hi = min(max_amps, amps_high if amps_high else max_amps * t.high_amps_default_factor)
        hours = self._hours(lo, a_lo, v, ph) + self._hours(hi, a_hi, v, ph)
        start = departure - timedelta(hours=hours) - t.trip_buffer
        return TripPlan(
            departure=departure, start_at=start, finish_at=start + timedelta(hours=hours),
            target_soc=target, energy_kwh=lo + hi, low_kwh=lo, high_kwh=hi,
            amps_low=a_lo, amps_high=a_hi, hours=hours,
        )

    @staticmethod
    def _hours(kwh: float, amps: float, volts: float, phases: int) -> float:
        if kwh <= 0:
            return 0.0
        kw = max(amps, 0.1) * volts * phases / 1000
        return kwh / kw
