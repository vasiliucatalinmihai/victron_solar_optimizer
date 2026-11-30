"""Base for setting entities bound to a ControlRegistry key (restore -> registry, registry -> state)."""

from __future__ import annotations

from abc import abstractmethod
from typing import Any

from homeassistant.const import EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo

from ..services.control_registry import ControlRegistry
from .base_entity import OptimizerEntity


class ControlEntity(OptimizerEntity):
    """Base for setting entities bound to a ControlRegistry key (restore -> registry, registry -> state).

    Subclasses mix in the HA platform entity and a restore base, and implement
    ``_async_restored_value`` returning ``(found, value)``. On add: restored value goes into the
    registry with ``restored=True`` (or ``mark_restored`` when none); afterwards every registry
    change of this key writes the HA state. Not polled.
    """

    _attr_should_poll = False

    def __init__(self, entry_id: str, device_info: DeviceInfo, key: str, default: Any,
                 registry: ControlRegistry, entity_category: str | None = None,
                 icon: str | None = None) -> None:
        super().__init__(entry_id, device_info, key)
        self._key = key
        self._registry = registry
        registry.register(key, default)
        if entity_category is not None:
            self._attr_entity_category = EntityCategory(entity_category)
        if icon is not None:
            self._attr_icon = icon

    @property
    def control_key(self) -> str:
        return self._key

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        found, value = await self._async_restored_value()
        if found:
            self._registry.set(self._key, value, restored=True)
        else:
            self._registry.mark_restored(self._key)
        self.async_on_remove(self._registry.listen(self._on_control_changed))

    @abstractmethod
    async def _async_restored_value(self) -> tuple[bool, Any]:
        """(True, value) from the last stored state, or (False, None)."""

    @callback
    def _on_control_changed(self, key: str, _value: Any) -> None:
        if key == self._key:
            self.async_write_ha_state()
