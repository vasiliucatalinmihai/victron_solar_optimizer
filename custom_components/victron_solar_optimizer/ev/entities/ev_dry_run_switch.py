"""EV shadow mode (default ON): decide and log only, never write to the charger."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_switch import SettingSwitch
from ...shared.services.control_registry import ControlRegistry
from .ev_specs import EvSpecs


class EvDryRunSwitch(SettingSwitch):
    """EV shadow mode (default ON): decide and log only, never write to the charger."""

    SPEC = EvSpecs.DRY_RUN

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, self.SPEC, registry)
