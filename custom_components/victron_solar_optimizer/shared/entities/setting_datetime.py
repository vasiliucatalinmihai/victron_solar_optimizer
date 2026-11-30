"""Generic restored date+time setting driven by a DateTimeSpec and a ControlRegistry."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from ..services.control_registry import ControlRegistry
from .control_entity import ControlEntity
from .setting_spec import DateTimeSpec


class SettingDateTime(ControlEntity, DateTimeEntity, RestoreEntity):
    """Generic restored date+time setting; the registry holds a local timezone-aware datetime or None."""

    def __init__(self, entry_id: str, device_info: DeviceInfo, spec: DateTimeSpec,
                 registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, spec.key, spec.default, registry,
                         spec.entity_category, spec.icon)
        self._spec = spec

    @property
    def native_value(self) -> datetime | None:
        return self._registry.get(self._key)

    async def async_set_value(self, value: datetime) -> None:
        self._registry.set(self._key, dt_util.as_local(value))

    async def _async_restored_value(self) -> tuple[bool, Any]:
        last = await self.async_get_last_state()
        if last is None:
            return False, None
        parsed = dt_util.parse_datetime(last.state)
        if parsed is None:
            return False, None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt_util.get_default_time_zone())
        return True, dt_util.as_local(parsed)
