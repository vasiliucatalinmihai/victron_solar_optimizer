"""Energy of the current (or last) charging session with its solar / grid / battery split."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import UnitOfEnergy
from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.status_sensor_base import StatusSensorBase


class SessionSensor(StatusSensorBase):
    """Session energy (kWh); attributes: solar / grid / battery kWh and %, started_at, ended_at."""

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 2

    def __init__(self, entry_id: str, device_info: DeviceInfo) -> None:
        super().__init__(entry_id, device_info, "ev_session")
