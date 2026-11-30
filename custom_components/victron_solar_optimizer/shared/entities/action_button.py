"""Generic button that runs a module coroutine when pressed (e.g. re-plan, refresh car)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo

from .base_entity import OptimizerEntity


class ActionButton(OptimizerEntity, ButtonEntity):
    """Generic button that runs a module coroutine when pressed (e.g. re-plan, refresh car)."""

    def __init__(self, entry_id: str, device_info: DeviceInfo, key: str,
                 on_press: Callable[[], Awaitable[None]], entity_category: str | None = None) -> None:
        super().__init__(entry_id, device_info, key)
        self._on_press = on_press
        if entity_category is not None:
            self._attr_entity_category = EntityCategory(entity_category)

    async def async_press(self) -> None:
        await self._on_press()
