"""Button: re-plan the battery now."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.action_button import ActionButton


class SolarReplanButton(ActionButton):
    """Button: re-plan the battery now (key ``solar_replan``)."""

    KEY = "solar_replan"
    _attr_icon = "mdi:refresh"

    def __init__(self, entry_id: str, device_info: DeviceInfo,
                 on_press: Callable[[], Awaitable[None]]) -> None:
        super().__init__(entry_id, device_info, self.KEY, on_press)
