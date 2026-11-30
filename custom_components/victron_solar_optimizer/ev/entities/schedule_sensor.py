"""Scheduled mode: when the last-resort grid charge would start (timestamp)."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.status_sensor_base import StatusSensorBase


class ScheduleSensor(StatusSensorBase):
    """Scheduled mode: when the last-resort grid charge would start (timestamp; unknown without an
    active schedule); attributes: active, ready_at, target_soc, energy_kwh, grid_hours, grid_due."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:clock-check-outline"

    def __init__(self, entry_id: str, device_info: DeviceInfo) -> None:
        super().__init__(entry_id, device_info, "ev_schedule")
