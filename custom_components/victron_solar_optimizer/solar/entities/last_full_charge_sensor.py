"""Diagnostic: time of the last full house battery charge (unknown until recorded or migrated)."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import EntityCategory

from ...shared.entities.status_sensor_base import StatusSensorBase


class LastFullChargeSensor(StatusSensorBase):
    """Diagnostic timestamp: last full charge (None = unknown, no forced balancing: bug B22)."""

    KEY = "last_full_charge"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:battery-check"
