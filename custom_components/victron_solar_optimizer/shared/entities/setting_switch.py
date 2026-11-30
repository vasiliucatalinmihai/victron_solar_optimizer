"""Generic restored on/off setting driven by a ToggleSpec and a ControlRegistry."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.restore_state import RestoreEntity

from ..services.control_registry import ControlRegistry
from .control_entity import ControlEntity
from .setting_spec import ToggleSpec


class SettingSwitch(ControlEntity, SwitchEntity, RestoreEntity):
    """Generic restored on/off setting driven by a ToggleSpec and a ControlRegistry."""

    def __init__(self, entry_id: str, device_info: DeviceInfo, spec: ToggleSpec,
                 registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, spec.key, spec.default, registry,
                         spec.entity_category, spec.icon)
        self._spec = spec

    @property
    def is_on(self) -> bool:
        return bool(self._registry.get(self._key))

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._registry.set(self._key, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._registry.set(self._key, False)

    async def _async_restored_value(self) -> tuple[bool, Any]:
        last = await self.async_get_last_state()
        if last is None or last.state not in (STATE_ON, STATE_OFF):
            return False, None
        return True, last.state == STATE_ON
