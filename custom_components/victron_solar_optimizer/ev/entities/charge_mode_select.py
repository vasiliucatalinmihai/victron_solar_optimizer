"""EV charge mode (auto, solar_only, now_grid, now_battery, off); default auto."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_select import SettingSelect
from ...shared.services.control_registry import ControlRegistry
from .ev_specs import EvSpecs


class ChargeModeSelect(SettingSelect):
    """EV charge mode (auto, solar_only, now_grid, now_battery, off); default auto."""

    SPEC = EvSpecs.CHARGE_MODE

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, self.SPEC, registry)
