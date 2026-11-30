"""Scheduled mode: the date and time the car must be ready by."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_datetime import SettingDateTime
from ...shared.services.control_registry import ControlRegistry
from .ev_specs import EvSpecs


class ScheduleReadyAtDateTime(SettingDateTime):
    """Scheduled mode: the date and time the car must be ready by."""

    SPEC = EvSpecs.SCHEDULE_READY_AT

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, self.SPEC, registry)
