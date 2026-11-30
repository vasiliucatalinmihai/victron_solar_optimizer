"""Half-sine model of the PV day: remaining PV energy and the energy above the inverter limit."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

from ....shared.models.time_window import TimeWindow
from ..solar_tuning import SolarTuning


@dataclass(frozen=True, slots=True)
class SunPosition:
    """Where ``now`` is in the effective production window (spec 1.2 "PV sun-curve model").

    ``win_h``: effective window length (day length x day_frac), hours, centred on solar noon.
    ``theta``: 0..pi position in that window. ``sun_h_left``: hours to sunset (0 when sun is down).
    """

    win_h: float
    theta: float
    sun_h_left: float

    @property
    def rest(self) -> float:
        """1 + cos(theta): the fraction (x2) of the half-sine still ahead."""
        return 1 + math.cos(self.theta)


@dataclass(frozen=True, slots=True)
class PvRemaining:
    """Peak and remaining PV energy today (kW DC / kWh)."""

    peak_fc_kw: float
    peak_pv_kw: float
    peak_kw: float
    peak_source: str          # "real PV" | "forecast"
    pv_left_kwh: float


class SunCurveModel:
    """Half-sine model of the PV day: remaining PV energy and the energy above the inverter limit.

    Exactly the YAML formulas (spec 1.2):
    ``theta = clamp(pi*(now - win_start)/win_len, 0, pi)``,
    ``peak_fc = pi*fc_left_k/(win_h*(1+cos theta))`` (if 1+cos theta > 0.05),
    ``peak_pv = pv_now/sin theta`` (only for 0.2pi < theta < 0.8pi),
    ``peak = min(max(peak_fc, peak_pv), array_peak)``,
    ``pv_left = max(fc_left_k, peak*win_h/pi*(1+cos theta))``.
    """

    def __init__(self, tuning: SolarTuning) -> None:
        self._t = tuning

    def position(self, now: datetime, sun: TimeWindow) -> SunPosition:
        win_h = sun.duration.total_seconds() / 3600 * self._t.day_frac
        mid_ts = (sun.start.timestamp() + sun.end.timestamp()) / 2
        win_start_ts = mid_ts - win_h * 1800
        if win_h > 0:
            theta = min(max(math.pi * (now.timestamp() - win_start_ts) / (win_h * 3600), 0.0), math.pi)
        else:
            theta = 0.0
        sun_up = sun.contains(now)
        sun_h_left = max((sun.end - now).total_seconds() / 3600, 0.0) if sun_up else 0.0
        return SunPosition(win_h=win_h, theta=theta, sun_h_left=sun_h_left)

    def remaining(self, pos: SunPosition, fc_left_k_kwh: float, pv_now_kw: float,
                  array_peak_kw: float | None = None) -> PvRemaining:
        t = self._t
        cap = t.array_peak_kw if array_peak_kw is None else array_peak_kw
        rest = pos.rest
        peak_fc = (math.pi * fc_left_k_kwh / (pos.win_h * rest)
                   if pos.win_h > 0 and rest > t.min_rest else 0.0)
        in_trust = t.peak_trust_lo * math.pi < pos.theta < t.peak_trust_hi * math.pi
        peak_pv = pv_now_kw / math.sin(pos.theta) if in_trust else 0.0
        peak = min(max(peak_fc, peak_pv), cap)
        source = "real PV" if peak_pv > peak_fc else "forecast"
        pv_left = max(fc_left_k_kwh, peak * pos.win_h / math.pi * rest)
        return PvRemaining(peak_fc, peak_pv, peak, source, pv_left)

    def clip_kw(self, inverter_max_kw: float) -> float:
        """DC PV power above which the inverter clips: inverter_max / 0.95 (4.2105 kW for 4000 W)."""
        return inverter_max_kw / self._t.inverter_eff

    def clip_estimate_kwh(self, pos: SunPosition, peak_kw: float, pv_now_kw: float,
                          inverter_max_kw: float) -> float:
        """Energy above the clip limit still to come today, kWh (rounded to 0.01; may be negative).

        ``model = win_h/pi*(peak*(cos a - cos b) - clip*(b - a))`` between the two crossings of the
        clip level, a = max(theta, asin(clip/peak)); lower bound ``(pv_now - clip)*0.5``.
        """
        clip = self.clip_kw(inverter_max_kw)
        model = 0.0
        if peak_kw > clip:
            t0 = math.asin(clip / peak_kw)
            a = max(pos.theta, t0)
            b = math.pi - t0
            if a < b:
                model = pos.win_h / math.pi * (peak_kw * (math.cos(a) - math.cos(b)) - clip * (b - a))
        return round(max(model, (pv_now_kw - clip) * self._t.clip_now_horizon_h), 2)
