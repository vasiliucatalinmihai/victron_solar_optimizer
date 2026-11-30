"""Base HA entity: shared device info and unique id scheme for all modules."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity


class OptimizerEntity(Entity):
    """Base HA entity: shared device info and unique id scheme for all modules."""

    _attr_has_entity_name = True

    def __init__(self, entry_id: str, device_info: DeviceInfo, key: str) -> None:
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = device_info
