"""Where EV gets its EnergyBudget and BatteryPermission from."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime

from ..domain.models.budget_view import BudgetView


class EnergyBudgetProvider(ABC):
    """Where EV gets its EnergyBudget and BatteryPermission from (bus or meter fallback)."""

    @abstractmethod
    def current(self, now: datetime) -> BudgetView:
        """Budget, permission and source valid at ``now``."""
