"""Solar module enabled: EnergyBudget / BatteryPermission from the bus, meter fallback when missing or stale."""

from __future__ import annotations

from datetime import datetime

from ...shared.bus.message_bus import MessageBus
from ...shared.contracts.battery_permission import BatteryPermission
from ...shared.contracts.energy_budget import EnergyBudget
from ..domain.models.budget_view import BudgetView
from .budget_provider import EnergyBudgetProvider
from .meter_budget_provider import MeterBudgetProvider


class BusBudgetProvider(EnergyBudgetProvider):
    """Solar module enabled: EnergyBudget / BatteryPermission from the bus (``latest`` cache).

    - No budget, or ``valid_until`` passed -> the meter fallback (source "meter (no solar budget)"
      / "meter (solar budget stale)").
    - Permission missing or older than 30 min -> ``BatteryPermission.denied(SOLAR_DISABLED)``.
    Reads ``bus.latest`` on every call, so it needs no subscription.
    """

    SOURCE = "solar"

    def __init__(self, bus: MessageBus, fallback: MeterBudgetProvider) -> None:
        self._bus = bus
        self._fallback = fallback

    def current(self, now: datetime) -> BudgetView:
        budget = self._bus.latest(EnergyBudget)
        permission = self._bus.latest(BatteryPermission)
        if permission is None or not permission.is_fresh(now):
            permission = BatteryPermission.denied(now)
        if budget is None:
            view = self._fallback.current(now, "meter (no solar budget)")
            return BudgetView(view.budget, permission, view.source)
        if not budget.is_fresh(now):
            view = self._fallback.current(now, "meter (solar budget stale)")
            return BudgetView(view.budget, permission, view.source)
        return BudgetView(budget, permission, self.SOURCE)
