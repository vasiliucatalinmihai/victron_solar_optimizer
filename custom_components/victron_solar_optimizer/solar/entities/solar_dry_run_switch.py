"""Solar shadow mode: plan and log only, no Victron writes (default ON)."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_spec import ToggleSpec
from ...shared.entities.setting_switch import SettingSwitch
from ...shared.services.control_registry import ControlRegistry


class SolarDryRunSwitch(SettingSwitch):
    """Solar shadow mode: plan and log only, no Victron writes (default ON, restored)."""

    SPEC = ToggleSpec("solar_dry_run", True, entity_category="config", icon="mdi:test-tube")

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, self.SPEC, registry)
