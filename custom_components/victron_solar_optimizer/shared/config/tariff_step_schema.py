"""Form: import / export price per kWh (fixed value, or an entity that holds the price)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.helpers import selector

from ...const import (
    CONF_EXPORT_PRICE,
    CONF_EXPORT_PRICE_ENTITY,
    CONF_IMPORT_PRICE,
    CONF_IMPORT_PRICE_ENTITY,
)
from .step_schema import StepSchema


class TariffStepSchema(StepSchema):
    """Form: import / export price per kWh (fixed value, or an entity that holds the price)."""

    step_id = "tariff"

    def __init__(self, currency: str) -> None:
        self._currency = currency

    def build(self, current: dict[str, Any]) -> vol.Schema:
        price = selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=0, max=100, step=0.001, mode=selector.NumberSelectorMode.BOX,
                unit_of_measurement=f"{self._currency}/kWh",
            )
        )
        price_entity = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["sensor", "input_number", "number"])
        )
        return vol.Schema(
            {
                vol.Required(CONF_IMPORT_PRICE, default=current.get(CONF_IMPORT_PRICE, vol.UNDEFINED)): price,
                vol.Required(CONF_EXPORT_PRICE, default=current.get(CONF_EXPORT_PRICE, vol.UNDEFINED)): price,
                self.optional(CONF_IMPORT_PRICE_ENTITY, current): price_entity,
                self.optional(CONF_EXPORT_PRICE_ENTITY, current): price_entity,
            }
        )
