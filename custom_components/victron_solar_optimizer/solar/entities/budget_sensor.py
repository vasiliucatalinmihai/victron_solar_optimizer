"""Shows the solar energy budget published to EV (state = PV left today, kWh)."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import UnitOfEnergy

from ...shared.entities.status_sensor_base import StatusSensorBase


class EnergyBudgetSensor(StatusSensorBase):
    """Solar energy budget: state = corrected PV left today (kWh); attributes = the budget fields."""

    KEY = "energy_budget"
    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:solar-power"
