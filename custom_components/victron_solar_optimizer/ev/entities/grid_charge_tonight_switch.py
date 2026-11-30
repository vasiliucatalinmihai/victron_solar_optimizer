"""Auto mode: grid top-up tonight (21-07) up to the grid target; set at 20:00, cleared at 08:00."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_switch import SettingSwitch
from ...shared.services.control_registry import ControlRegistry
from .ev_specs import EvSpecs


class GridChargeTonightSwitch(SettingSwitch):
    """Auto mode: grid top-up tonight (21-07) up to the grid target; set at 20:00, cleared at 08:00."""

    SPEC = EvSpecs.GRID_CHARGE_TONIGHT

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, self.SPEC, registry)
