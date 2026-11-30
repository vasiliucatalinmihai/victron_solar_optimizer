"""Form: phones that get notifications (notify services)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.helpers import selector

from ...const import CONF_NOTIFY_TARGETS
from .step_schema import StepSchema


class NotifyStepSchema(StepSchema):
    """Form: phones that get notifications (notify services)."""

    step_id = "notify"

    def __init__(self, notify_services: list[str]) -> None:
        self._services = notify_services

    def build(self, current: dict[str, Any]) -> vol.Schema:
        return vol.Schema(
            {
                vol.Optional(CONF_NOTIFY_TARGETS, default=current.get(CONF_NOTIFY_TARGETS, [])):
                    selector.SelectSelector(
                        selector.SelectSelectorConfig(options=self._services, multiple=True)
                    ),
            }
        )
