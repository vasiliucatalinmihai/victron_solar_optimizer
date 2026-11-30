"""Everyday car target SoC (default 80 %)."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_number import SettingNumber
from ...shared.services.control_registry import ControlRegistry
from .ev_specs import EvSpecs


class TargetSocNumber(SettingNumber):
    """Everyday car target SoC (default 80 %)."""

    SPEC = EvSpecs.TARGET_SOC

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, self.SPEC, registry)
