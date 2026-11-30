"""Planned trip charge start (timestamp), with finish time and energy."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.status_sensor_base import StatusSensorBase


class TripSensor(StatusSensorBase):
    """Planned trip charge start (timestamp; unknown without an active trip); attributes:
    departure, finish, energy_kwh, hours, amps."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:road-variant"

    def __init__(self, entry_id: str, device_info: DeviceInfo) -> None:
        super().__init__(entry_id, device_info, "ev_trip")
