"""Base for push-updated status sensors: a module calls update_status(state, attributes)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.device_registry import DeviceInfo

from .base_entity import OptimizerEntity


class StatusSensorBase(OptimizerEntity, SensorEntity):
    """Base for push-updated status sensors: a module calls update_status(state, attributes).

    Not polled. Updates before the entity is added are kept and shown once it is added.
    Subclasses set ``_attr_device_class`` / unit / ``_attr_entity_category`` as class attributes.
    """

    _attr_should_poll = False

    def __init__(self, entry_id: str, device_info: DeviceInfo, key: str) -> None:
        super().__init__(entry_id, device_info, key)
        self._attrs: dict[str, Any] = {}
        self._added = False

    def update_status(self, state: Any, attributes: Mapping[str, Any] | None = None) -> None:
        """Set state and attributes and write them to HA (when added). Call from the event loop."""
        self._attr_native_value = state
        self._attrs = dict(attributes or {})
        if self._added:
            self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._attrs

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._added = True

    async def async_will_remove_from_hass(self) -> None:
        self._added = False
        await super().async_will_remove_from_hass()
