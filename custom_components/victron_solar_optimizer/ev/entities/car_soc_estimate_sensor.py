"""Estimated car SoC: last real reading plus the energy charged since."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import PERCENTAGE
from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.status_sensor_base import StatusSensorBase


class CarSocEstimateSensor(StatusSensorBase):
    """Estimated car SoC (%); attributes: last real SoC, its time, kWh since."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, entry_id: str, device_info: DeviceInfo) -> None:
        super().__init__(entry_id, device_info, "car_soc_estimate")
