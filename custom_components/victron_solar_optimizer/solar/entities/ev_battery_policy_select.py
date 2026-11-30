"""Whether a grid-charging car may use the house battery (hold / tariff)."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_select import SettingSelect
from ...shared.entities.setting_spec import SelectSpec
from ...shared.services.control_registry import ControlRegistry
from ..domain.models.ev_battery_policy import EvBatteryPolicy


class EvBatteryPolicySelect(SettingSelect):
    """Whether a grid-charging car may use the house battery: ``hold`` (default, YAML) or ``tariff``."""

    SPEC = SelectSpec("ev_battery_policy", tuple(p.value for p in EvBatteryPolicy),
                      EvBatteryPolicy.HOLD.value, entity_category="config", icon="mdi:car-battery")

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, self.SPEC, registry)
