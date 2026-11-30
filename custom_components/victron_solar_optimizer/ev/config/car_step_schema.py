"""Form: car entities (SoC, plugged in, location, refresh) and usable battery size."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.helpers import selector

from ...const import (
    CONF_CAR_CAPACITY_KWH,
    CONF_CAR_PLUGGED,
    CONF_CAR_REFRESH,
    CONF_CAR_SOC,
    CONF_CAR_TRACKER,
)
from ...shared.config.step_schema import StepSchema


class CarStepSchema(StepSchema):
    """Form: car entities (SoC, plugged in, location, refresh) and usable battery size."""

    step_id = "ev_car"

    def build(self, current: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_CAR_SOC, default=current.get(CONF_CAR_SOC, vol.UNDEFINED)):
                    selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="battery")),
                vol.Required(CONF_CAR_CAPACITY_KWH, default=current.get(CONF_CAR_CAPACITY_KWH, vol.UNDEFINED)):
                    selector.NumberSelector(selector.NumberSelectorConfig(
                        min=5, max=200, step=0.1, mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="kWh")),
                self.optional(CONF_CAR_PLUGGED, current): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="binary_sensor")),
                self.optional(CONF_CAR_TRACKER, current): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="device_tracker")),
                self.optional(CONF_CAR_REFRESH, current): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="button")),
            }
        )
