"""Form: EV charger entities (power, status, start/stop, current limit) and wiring."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.helpers import selector

from ...const import (
    CONF_CHARGER_AUTOSTART,
    CONF_CHARGER_CURRENT,
    CONF_CHARGER_MAX_CURRENT,
    CONF_CHARGER_ON_AC_OUT,
    CONF_CHARGER_PHASES,
    CONF_CHARGER_POWER,
    CONF_CHARGER_STATUS,
    CONF_CHARGER_SWITCH,
    CONF_CHARGER_VOLTAGE,
)
from ...shared.config.step_schema import StepSchema


class ChargerStepSchema(StepSchema):
    """Form: EV charger entities (power, status, start/stop, current limit) and wiring."""

    step_id = "ev_charger"

    def build(self, current: dict[str, Any]) -> vol.Schema:
        def sensor(device_class: str | None = None) -> selector.EntitySelector:
            config = selector.EntitySelectorConfig(domain="sensor")
            if device_class is not None:  # None would filter to "no device class" only
                config = selector.EntitySelectorConfig(domain="sensor", device_class=device_class)
            return selector.EntitySelector(config)

        def req(key: str) -> vol.Required:
            return vol.Required(key, default=current.get(key, vol.UNDEFINED))

        return vol.Schema(
            {
                req(CONF_CHARGER_POWER): sensor("power"),
                req(CONF_CHARGER_STATUS): sensor(),
                req(CONF_CHARGER_SWITCH): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="switch")),
                req(CONF_CHARGER_MAX_CURRENT): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="number")),
                self.optional(CONF_CHARGER_CURRENT, current): sensor("current"),
                self.optional(CONF_CHARGER_VOLTAGE, current): sensor("voltage"),
                self.optional(CONF_CHARGER_AUTOSTART, current): selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="switch")),
                vol.Required(CONF_CHARGER_PHASES, default=str(current.get(CONF_CHARGER_PHASES, "1"))):
                    selector.SelectSelector(selector.SelectSelectorConfig(options=["1", "3"])),
                vol.Required(CONF_CHARGER_ON_AC_OUT, default=current.get(CONF_CHARGER_ON_AC_OUT, True)): bool,
            }
        )
