"""Everything a module gets from the app: hass, settings, bus, Cerbo, device info and shared services."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo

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


@dataclass(frozen=True, slots=True)
class ModuleContext:
    """Everything a module gets from the app: hass, settings, bus, Cerbo, device info and shared services.

    ``capabilities`` is read once at start (``CONF_INVERTER_MAX_W`` override applied).
    ``storage.section(name)``: each module uses its own section names (e.g. "solar_memory").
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
