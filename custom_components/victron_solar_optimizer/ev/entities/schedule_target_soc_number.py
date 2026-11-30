"""Scheduled mode: the car charge wanted at the ready-by time (default 80 %)."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_number import SettingNumber
from ...shared.services.control_registry import ControlRegistry
from .ev_specs import EvSpecs


class ScheduleTargetSocNumber(SettingNumber):
    """Scheduled mode: the car charge wanted at the ready-by time (default 80 %)."""

    SPEC = EvSpecs.SCHEDULE_TARGET_SOC

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, self.SPEC, registry)
