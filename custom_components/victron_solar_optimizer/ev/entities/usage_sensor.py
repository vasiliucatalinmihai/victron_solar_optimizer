"""Average daily car use (% per day) over the last 14 days (diagnostic)."""

from __future__ import annotations

from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.status_sensor_base import StatusSensorBase


class UsageSensor(StatusSensorBase):
    """Average daily car use (%/day); attributes: history (14 days), used today, days left."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = "%/d"
    _attr_icon = "mdi:chart-line"

    def __init__(self, entry_id: str, device_info: DeviceInfo) -> None:
        super().__init__(entry_id, device_info, "ev_usage")
