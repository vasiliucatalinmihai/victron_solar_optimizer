"""Learns the 7-day PV and consumption forecast scales from actual vs VRM-forecast energy."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from ..models.day_record import DayRecord
from ..models.solar_memory import SolarMemory
from ..solar_tuning import SolarTuning


@dataclass(frozen=True, slots=True)
class MpptYield:
    """One MPPT's yield counters, kWh, and when its yield_yesterday last changed."""

    today_kwh: float | None
    yesterday_kwh: float | None
    yesterday_changed_at: datetime | None


class PvCalibration:
    """Learns the 7-day PV and consumption forecast scales (spec 1.4).

    - ``pv_actual``: sum of the MPPT yields today. An MPPT that already rolled its day over (~21:20:
      yield_today < 0.1 and yield_yesterday changed today after 12:00) contributes its yesterday
      value. Any unavailable MPPT makes the day invalid (0).
    - ``record``: appends a DayRecord (rounded to 0.1), keeps the last 7, recomputes both scales:
      ``round(clamp(sum(actual)/sum(forecast), 0.5, 3), 2)`` over the days with actual > 0 and
      forecast > 1; when no day qualifies the current scale is kept.
    """

    def __init__(self, tuning: SolarTuning) -> None:
        self._t = tuning

    def pv_actual(self, mppts: Sequence[MpptYield], now: datetime) -> float:
        if not mppts:
            return 0.0
        total = 0.0
        for m in mppts:
            if m.today_kwh is None:
                return 0.0
            if m.today_kwh < self._t.mppt_reset_max_kwh and self._rolled_today(m, now):
                total += m.yesterday_kwh or 0.0
            else:
                total += m.today_kwh
        return round(total, 2)

    def _rolled_today(self, m: MpptYield, now: datetime) -> bool:
        if m.yesterday_kwh is None or m.yesterday_changed_at is None:
            return False
        changed = m.yesterday_changed_at.astimezone(now.tzinfo) if now.tzinfo else m.yesterday_changed_at
        return changed.date() == now.date() and changed.hour >= self._t.mppt_reset_min_hour

    def record(self, memory: SolarMemory, day: DayRecord) -> SolarMemory:
        history = (*memory.history, day)[-self._t.history_days:]
        pv, cons = self.scales(history, memory.pv_scale, memory.consumption_scale)
        return memory.with_changes(history=tuple(history), pv_scale=pv, consumption_scale=cons)

    def scales(self, history: Sequence[DayRecord], current_pv: float = 1.0,
               current_cons: float = 1.0) -> tuple[float, float]:
        pv = self._scale([(h.pv_actual, h.pv_forecast) for h in history], current_pv)
        cons = self._scale([(h.cons_actual, h.cons_forecast) for h in history], current_cons)
        return pv, cons

    def _scale(self, pairs: Sequence[tuple[float, float]], current: float) -> float:
        t = self._t
        valid = [(a, f) for a, f in pairs if a > 0 and f > t.scale_min_forecast_kwh]
        if not valid:
            return current
        ratio = sum(a for a, _ in valid) / sum(f for _, f in valid)
        return round(min(max(ratio, t.scale_min), t.scale_max), 2)
