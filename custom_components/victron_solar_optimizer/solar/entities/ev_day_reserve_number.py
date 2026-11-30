"""House battery goal while the car takes the solar surplus (replaces input_number.ev_house_battery_reserve)."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_number import SettingNumber
from ...shared.entities.setting_spec import NumberSpec
from ...shared.services.control_registry import ControlRegistry


class EvDayReserveNumber(SettingNumber):
    """House battery goal while the car takes the solar surplus (60 %, restored)."""

    SPEC = NumberSpec("ev_day_battery_reserve", 60, 30, 100, 5, "%", mode="slider",
                      entity_category="config", icon="mdi:home-battery")

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry) -> None:
        super().__init__(entry_id, device_info, self.SPEC, registry)
