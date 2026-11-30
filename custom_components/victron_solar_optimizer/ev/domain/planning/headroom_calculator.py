"""Power available for the car (W): what it draws now plus export plus battery charging, minus the battery's share."""

from __future__ import annotations

from ....shared.models.power_flow import PowerFlow
from ..models.budget_view import BudgetView
from ..tuning import DEFAULT_TUNING, EvTuning


class HeadroomCalculator:
    """Power available for the car, in W (spec 2.0 ``sensor.ev_solar_headroom``).

    ``h = ev - grid + bat - share * max(pv * 0.95 - house, 0) (+ battery_allowed_w)``; it counts the
    EV's own draw (quirk 10), so it means "total available for the EV". The result is clamped to
    ``[0, inverter_max - 100 - house]`` when the charger is on the MultiPlus AC-out (the inverter
    caps AC-out power; YAML 3900 = 4000 - 100), else only to >= 0.
    ``share`` comes from Solar's EnergyBudget (X6); with the meter fallback it is 1 (battery
    first, the car gets export only), and battery discharge reduces the headroom by itself.
    Missing Cerbo values count as 0 (house: 500 W), as in the YAML.
    """

    def __init__(self, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._t = tuning

    def house_w(self, flow: PowerFlow, ev_w: float, on_ac_out: bool) -> float:
        """House load without the EV (consumption contains the EV only when on AC-out)."""
        if flow.consumption_w is None:
            return self._t.house_default_w
        return max(flow.consumption_w - (ev_w if on_ac_out else 0.0), 0.0)

    def headroom_w(self, flow: PowerFlow, ev_w: float, share: float, house_w: float,
                   inverter_cap_w: float | None, battery_allowed_w: float = 0.0) -> float:
        pv = flow.pv_w or 0.0
        grid = flow.grid_w or 0.0
        bat = flow.battery_w or 0.0
        share = min(max(share, 0.0), 1.0)
        bat_target = share * max(pv * self._t.pv_efficiency - house_w, 0.0)
        h = ev_w - grid + bat - bat_target + max(battery_allowed_w, 0.0)
        if inverter_cap_w is not None:
            h = min(h, inverter_cap_w - self._t.inverter_margin_w - house_w)
        return float(round(max(h, 0.0)))

    def for_budget(self, flow: PowerFlow, ev_w: float, budget: BudgetView | None, on_ac_out: bool,
                   inverter_max_w: float | None) -> float:
        """Headroom with the share from the budget (1.0 without one) and the AC-out clamp."""
        share = budget.battery_share if budget is not None else 1.0
        house = self.house_w(flow, ev_w, on_ac_out)
        cap = (inverter_max_w or self._t.inverter_max_fallback_w) if on_ac_out else None
        return self.headroom_w(flow, ev_w, share, house, cap)
