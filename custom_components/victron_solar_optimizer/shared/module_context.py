"""Everything a module gets from the app: hass, settings, bus, Cerbo, device info and shared services."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo

from ..const import DOMAIN
from .bus.message_bus import MessageBus
from .config.entry_settings import EntrySettings
from .services.clock import Clock
from .services.notify_service import NotifyService
from .services.state_reader import StateReader
from .services.storage_service import StorageService
from .services.tariff_provider import TariffProvider
from .victron.cerbo_entity_map import CerboEntityMap
from .victron.power_flow_reader import PowerFlowReader
from .victron.system_capabilities import SystemCapabilities

MANUFACTURER = "Victron Solar Optimizer"


@dataclass(frozen=True, slots=True)
class ModuleContext:
    """Everything a module gets from the app: hass, settings, bus, Cerbo, device info and shared services.

    ``capabilities`` is read once at start (``CONF_INVERTER_MAX_W`` override applied).
    ``storage.section(name)``: each module uses its own section names (e.g. "solar_memory").
    ``device_info`` is the main device (system info only); each module puts its entities on its
    own device from ``module_device_info``, shown under the main one ("connected via").
    """

    hass: HomeAssistant
    entry_id: str
    settings: EntrySettings
    bus: MessageBus
    cerbo: CerboEntityMap
    device_info: DeviceInfo
    clock: Clock
    reader: StateReader
    power_flow: PowerFlowReader
    storage: StorageService
    notify: NotifyService
    tariff: TariffProvider
    capabilities: SystemCapabilities
    hub_device_id: str | None = None

    def module_device_info(self, module: str, name: str, model: str) -> DeviceInfo:
        """The device of one module (identifier ``<entry_id>_<module>``) under the main device."""
        info = DeviceInfo(
            identifiers={(DOMAIN, f"{self.entry_id}_{module}")},
            name=name,
            manufacturer=MANUFACTURER,
            model=model,
        )
        if self.hub_device_id:
            info["via_device_id"] = self.hub_device_id
        return info
