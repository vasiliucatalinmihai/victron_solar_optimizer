"""Order of the config / options forms, skipping the forms of disabled modules."""

from __future__ import annotations

from typing import Any

from ...const import CONF_EV_ENABLED, CONF_SOLAR_ENABLED


class FlowSteps:
    """Order of the config / options forms, skipping the forms of disabled modules."""

    ORDER = ("user", "modules", "tariff", "solar", "ev_charger", "ev_car", "notify")
    _MODULE_OF = {"solar": CONF_SOLAR_ENABLED, "ev_charger": CONF_EV_ENABLED, "ev_car": CONF_EV_ENABLED}

    def __init__(self, first: str = "user") -> None:
        self._order = self.ORDER[self.ORDER.index(first):]

    def next_after(self, step_id: str, values: dict[str, Any]) -> str | None:
        """Next step to show, or None when the flow is complete."""
        for candidate in self._order[self._order.index(step_id) + 1:]:
            module = self._MODULE_OF.get(candidate)
            if module is None or values.get(module):
                return candidate
        return None
