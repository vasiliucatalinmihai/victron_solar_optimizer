"""Button: ask the car cloud for a fresh status now (rate limit still applies)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.action_button import ActionButton


class CarRefreshButton(ActionButton):
    """Button: ask the car cloud for a fresh status now (at most every 15 min)."""

    _attr_icon = "mdi:car-connected"

    def __init__(self, entry_id: str, device_info: DeviceInfo,
                 on_press: Callable[[], Awaitable[None]]) -> None:
        super().__init__(entry_id, device_info, "car_refresh", on_press)
