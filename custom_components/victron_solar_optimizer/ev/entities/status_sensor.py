"""Current EV decision (off, unplugged, full, grid, solar, wait) and the reason for it."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.status_sensor_base import StatusSensorBase
from ..domain.models.decision_kind import DecisionKind


class EvStatusSensor(StatusSensorBase):
    """Current EV decision; attributes: reason, target amps, headroom, budget source, permission,
    would_write, timers, dry_run_notifications (pushed by StatusReporter).

    ``dry_run_notifications`` (the last 10 messages only logged in dry run) is visible live but not
    recorded: the sensor changes every tick and the list would be stored again with each row.
    """

    _attr_device_class = SensorDeviceClass.ENUM
    _unrecorded_attributes = frozenset({"dry_run_notifications"})
    _attr_options = [k.value for k in DecisionKind]
    _attr_icon = "mdi:ev-station"

    def __init__(self, entry_id: str, device_info: DeviceInfo) -> None:
        super().__init__(entry_id, device_info, "ev_status")
