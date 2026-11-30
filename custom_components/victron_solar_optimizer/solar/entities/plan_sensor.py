"""Shows the current battery plan (state = plan mode) and everything behind it."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass

from ...shared.entities.status_sensor_base import StatusSensorBase
from ..domain.models.plan_mode import PlanMode


class BatteryPlanSensor(StatusSensorBase):
    """Battery plan: state = PlanMode value; attributes from PlanPresenter.plan."""

    KEY = "battery_plan"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [m.value for m in PlanMode]
    _attr_icon = "mdi:solar-power-variant"
