"""Form: which modules run (solar optimizer, EV charging)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from ...const import CONF_EV_ENABLED, CONF_SOLAR_ENABLED
from .step_schema import StepSchema


class ModulesStepSchema(StepSchema):
    """Form: which modules run (solar optimizer, EV charging)."""

    step_id = "modules"

    def build(self, current: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_SOLAR_ENABLED, default=current.get(CONF_SOLAR_ENABLED, True)): bool,
                vol.Required(CONF_EV_ENABLED, default=current.get(CONF_EV_ENABLED, False)): bool,
            }
        )
