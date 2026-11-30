"""Fraction of the remaining PV surplus the house battery still needs (the rest may be exported)."""

from __future__ import annotations

from ..solar_tuning import SolarTuning


class BatteryShareCalculator:
    """Fraction of the remaining PV surplus the house battery still needs (spec 1.2 "Battery share").

    ``room = max(0, (goal - soc)/100 * capacity)``; ``clip_room = min(room, clip*1.2)`` (the energy
    above the inverter limit fills the battery anyway); ``margin = 1.2 (x1.25 while balancing)``;
    ``share = round(clamp((room - clip_room)*margin / max(surplus_left - clip, 0.1), 0, 1), 2)``.
    """

    def __init__(self, tuning: SolarTuning) -> None:
        self._t = tuning

    @staticmethod
    def room_kwh(soc_pct: float, goal_pct: float, capacity_kwh: float) -> float:
        return max(0.0, (goal_pct - soc_pct) / 100 * capacity_kwh)

    def margin(self, balancing: bool) -> float:
        t = self._t
        return t.fill_margin * (t.balancing_margin_factor if balancing else 1.0)

    def share(self, room_kwh: float, clip_kwh: float, surplus_left_kwh: float, balancing: bool) -> float:
        t = self._t
        clip_room = min(room_kwh, clip_kwh * t.clip_margin)
        denom = max(surplus_left_kwh - clip_kwh, t.min_surplus_kwh)
        return round(min(max((room_kwh - clip_room) * self.margin(balancing) / denom, 0.0), 1.0), 2)
