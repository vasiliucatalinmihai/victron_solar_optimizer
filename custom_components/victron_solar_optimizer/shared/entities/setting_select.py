"""Generic restored select setting driven by a SelectSpec and a ControlRegistry."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.restore_state import RestoreEntity

from ..services.control_registry import ControlRegistry
from .control_entity import ControlEntity
from .setting_spec import SelectSpec


class SettingSelect(ControlEntity, SelectEntity, RestoreEntity):
    """Generic restored select setting; option labels come from ``entity.select.<key>.state``."""

    def __init__(self, entry_id: str, device_info: DeviceInfo, spec: SelectSpec,
                 registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, spec.key, spec.default, registry,
                         spec.entity_category, spec.icon)
        self._spec = spec
        self._attr_options = list(spec.options)

    @property
    def current_option(self) -> str | None:
        return self._registry.get(self._key)

    async def async_select_option(self, option: str) -> None:
        if option not in self._spec.options:
            raise ValueError(f"{option!r} is not a valid option for {self._key}")
        self._registry.set(self._key, option)

    async def _async_restored_value(self) -> tuple[bool, Any]:
        last = await self.async_get_last_state()
        if last is None or last.state not in self._spec.options:
            return False, None
        return True, last.state
