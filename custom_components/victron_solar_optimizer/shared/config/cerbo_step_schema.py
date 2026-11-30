"""Form: pick the Cerbo GX device (victron_gx integration)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.helpers import selector

from ...const import CONF_CERBO_DEVICE, VICTRON_GX_DOMAIN
from .step_schema import StepSchema


class CerboStepSchema(StepSchema):
    """Form: pick the Cerbo GX device (victron_gx integration)."""

    step_id = "user"

    def build(self, current: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_CERBO_DEVICE, default=current.get(CONF_CERBO_DEVICE, vol.UNDEFINED)):
                    selector.DeviceSelector(
                        selector.DeviceSelectorConfig(
                            filter=selector.DeviceFilterSelectorConfig(
                                integration=VICTRON_GX_DOMAIN, model="GX Device"
                            )
                        )
                    ),
            }
        )
