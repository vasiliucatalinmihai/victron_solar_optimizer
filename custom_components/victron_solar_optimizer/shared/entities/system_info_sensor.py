"""Diagnostic sensor: house battery size read from the Cerbo, with all deduced install facts as attributes."""

from __future__ import annotations

from dataclasses import asdict
from datetime import timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory, UnitOfEnergy

from ..module_context import ModuleContext
from ..victron.system_capabilities import SystemCapabilitiesReader
from .base_entity import OptimizerEntity

SCAN_INTERVAL = timedelta(minutes=5)


class SystemInfoSensor(OptimizerEntity, SensorEntity):
    """Diagnostic sensor: house battery size read from the Cerbo, with all deduced install facts as attributes."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = SensorDeviceClass.ENERGY_STORAGE
    _attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_should_poll = True

    def __init__(self, context: ModuleContext) -> None:
        super().__init__(context.entry_id, context.device_info, "system_info")
        self._reader = SystemCapabilitiesReader(context.hass, context.cerbo)
        self._cerbo = context.cerbo
        self._attrs: dict[str, Any] = {}

    async def async_added_to_hass(self) -> None:
        self.update()

    def update(self) -> None:
        """Re-read the install facts from the Cerbo states."""
        caps = self._reader.read()
        self._attr_native_value = caps.battery_kwh
        self._attrs = {
            **asdict(caps),
            "cerbo_portal_id": self._cerbo.portal_id,
            "inverter_model": self._cerbo.vebus_model,
            "resolved_entities": {r.name.lower(): list(ids) for r, ids in self._cerbo.entities.items()},
        }

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._attrs
