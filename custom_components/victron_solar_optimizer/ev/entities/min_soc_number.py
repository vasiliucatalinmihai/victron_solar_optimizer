"""Car minimum SoC used by the evening top-up advice (default 25 %)."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_number import SettingNumber
from ...shared.services.control_registry import ControlRegistry
from .ev_specs import EvSpecs


class MinSocNumber(SettingNumber):
    """Car minimum SoC used by the evening top-up advice (default 25 %)."""

    SPEC = EvSpecs.MIN_SOC

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, self.SPEC, registry)
