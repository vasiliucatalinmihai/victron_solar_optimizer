"""Form: solar module settings (forecast sources, battery reserve, balancing, inverter override)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.helpers import selector

from ...const import (
    CONF_BALANCE_DAYS,
    CONF_INVERTER_MAX_W,
    CONF_RESERVE_SOC,
    CONF_VRM_DEVICE,
    CONF_WEATHER_ENTITY,
    VRM_DOMAIN,
)
from ...shared.config.step_schema import StepSchema


class SolarStepSchema(StepSchema):
    """Form: solar module settings (forecast sources, battery reserve, balancing, inverter override)."""

    step_id = "solar"

    def __init__(self, deduced_inverter_w: int | None) -> None:
        self._inverter_w = deduced_inverter_w

    def build(self, current: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                self.optional(CONF_VRM_DEVICE, current): selector.DeviceSelector(
                    selector.DeviceSelectorConfig(
                        filter=selector.DeviceFilterSelectorConfig(integration=VRM_DOMAIN)
                    )
                ),
                self.optional(CONF_WEATHER_ENTITY, current): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="weather")
                ),
                vol.Required(CONF_RESERVE_SOC, default=current.get(CONF_RESERVE_SOC, 20)):
                    selector.NumberSelector(selector.NumberSelectorConfig(
                        min=5, max=80, step=1, unit_of_measurement="%")),
                vol.Required(CONF_BALANCE_DAYS, default=current.get(CONF_BALANCE_DAYS, 5)):
                    selector.NumberSelector(selector.NumberSelectorConfig(
                        min=0, max=30, step=1, unit_of_measurement="d")),
                vol.Optional(
                    CONF_INVERTER_MAX_W,
                    description={"suggested_value": current.get(CONF_INVERTER_MAX_W, self._inverter_w)},
                ): selector.NumberSelector(selector.NumberSelectorConfig(
                    min=500, max=30000, step=100, mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="W")),
            }
        )
