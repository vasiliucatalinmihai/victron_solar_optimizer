"""Generic restored number setting driven by a NumberSpec and a ControlRegistry."""

from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberDeviceClass, NumberMode, RestoreNumber
from homeassistant.helpers.device_registry import DeviceInfo

from ..services.control_registry import ControlRegistry
from .control_entity import ControlEntity
from .setting_spec import NumberSpec


class SettingNumber(ControlEntity, RestoreNumber):
    """Generic restored number setting driven by a NumberSpec and a ControlRegistry."""

    def __init__(self, entry_id: str, device_info: DeviceInfo, spec: NumberSpec,
                 registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, spec.key, spec.default, registry,
                         spec.entity_category, spec.icon)
        self._spec = spec
        self._attr_native_min_value = spec.min
        self._attr_native_max_value = spec.max
        self._attr_native_step = spec.step
        self._attr_native_unit_of_measurement = spec.unit
        self._attr_mode = NumberMode(spec.mode)
        if spec.device_class is not None:
            self._attr_device_class = NumberDeviceClass(spec.device_class)

    @property
    def native_value(self) -> float | None:
        value = self._registry.get(self._key)
        return None if value is None else float(value)

    async def async_set_native_value(self, value: float) -> None:
        self._registry.set(self._key, self._spec.clamp(value))

    async def _async_restored_value(self) -> tuple[bool, Any]:
        last = await self.async_get_last_number_data()
        if last is None or last.native_value is None:
            return False, None
        return True, self._spec.clamp(float(last.native_value))
