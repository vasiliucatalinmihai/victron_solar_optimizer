"""Composition root: creates the MessageBus, the shared services and the enabled modules, starts and stops them."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    CONF_CERBO_DEVICE,
    CONF_EV_ENABLED,
    CONF_INVERTER_MAX_W,
    CONF_NOTIFY_TARGETS,
    CONF_SOLAR_ENABLED,
    DOMAIN,
    NAME,
)
from .ev.ev_module import EvModule
from .shared.bus.message_bus import MessageBus
from .shared.config.entry_settings import EntrySettings
from .shared.entities.system_info_sensor import SystemInfoSensor
from .shared.module import OptimizerModule
from .shared.models.quiet_hours import QuietHours
from .shared.module_context import ModuleContext
from .shared.services.ha_clock import HaClock
from .shared.services.notify_service import NotifyService
from .shared.services.state_reader import StateReader
from .shared.services.storage_service import StorageService
from .shared.services.tariff_provider import TariffProvider
from .shared.victron.cerbo_discovery import CerboDiscovery
from .shared.victron.cerbo_entity_map import CerboEntityMap
from .shared.victron.power_flow_reader import PowerFlowReader
from .shared.victron.system_capabilities import SystemCapabilitiesReader
from .solar.solar_module import SolarModule

_LOGGER = logging.getLogger(__name__)


class ModuleFactory:
    """Creates the modules that are enabled in the settings."""

    _MODULES: tuple[tuple[str, type[OptimizerModule]], ...] = (
        (CONF_SOLAR_ENABLED, SolarModule),
        (CONF_EV_ENABLED, EvModule),
    )

    def create(self, context: ModuleContext) -> list[OptimizerModule]:
        """One instance per enabled module."""
        return [cls(context) for key, cls in self._MODULES if context.settings.get(key, False)]


class OptimizerApp:
    """Composition root: creates the MessageBus, the shared services and the enabled modules, starts and stops them.

    app.py composes only the shared services; each module's ``__init__`` composes its own internals.
    """

    _SHARED_PLATFORMS = {Platform.SENSOR}

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._bus = MessageBus()
        self._context: ModuleContext | None = None
        self._storage: StorageService | None = None
        self._notify: NotifyService | None = None
        self._modules: list[OptimizerModule] = []
        self._platforms: set[Platform] = set()

    async def async_start(self) -> bool:
        """Resolve the Cerbo, build the enabled modules, start them and set up their platforms."""
        settings = EntrySettings(self._entry)
        cerbo = self._resolve_cerbo(settings.get(CONF_CERBO_DEVICE))
        clock = HaClock(self._hass)
        reader = StateReader(self._hass)
        self._storage = StorageService(self._hass, self._entry.entry_id)
        self._notify = NotifyService(
            self._hass,
            settings.get(CONF_NOTIFY_TARGETS) or [],
            clock,
            self._storage.section("notify"),
            QuietHours(),
        )
        await self._notify.async_start()
        self._context = ModuleContext(
            hass=self._hass,
            entry_id=self._entry.entry_id,
            settings=settings,
            bus=self._bus,
            cerbo=cerbo,
            device_info=self._device_info(settings.get(CONF_CERBO_DEVICE)),
            clock=clock,
            reader=reader,
            power_flow=PowerFlowReader(reader, cerbo),
            storage=self._storage,
            notify=self._notify,
            tariff=TariffProvider(reader, settings, self._hass.config.currency),
            capabilities=SystemCapabilitiesReader(self._hass, cerbo).read(
                self._inverter_override(settings.get(CONF_INVERTER_MAX_W))
            ),
            hub_device_id=self._ensure_hub_device(settings.get(CONF_CERBO_DEVICE)),
        )
        try:
            self._modules = ModuleFactory().create(self._context)
            for module in self._modules:
                await module.async_start()
        except Exception:
            self._notify.stop()
            raise
        self._platforms = self._SHARED_PLATFORMS.union(*(m.platforms() for m in self._modules))
        await self._hass.config_entries.async_forward_entry_setups(self._entry, sorted(self._platforms))
        self._entry.async_on_unload(self._entry.add_update_listener(self._async_options_changed))
        _LOGGER.info("Started with modules: %s", [m.name for m in self._modules] or "none")
        return True

    async def async_stop(self) -> bool:
        """Unload the platforms, then stop the modules."""
        unloaded = await self._hass.config_entries.async_unload_platforms(self._entry, sorted(self._platforms))
        for module in reversed(self._modules):
            await module.async_stop()
        if self._notify is not None:
            self._notify.stop()
        if self._storage is not None:
            await self._storage.async_flush_all()
        self._bus.clear()
        return unloaded

    def add_platform_entities(self, platform: Platform, add_entities: AddEntitiesCallback) -> None:
        """Hand the entities of the app and every enabled module for one platform to HA."""
        assert self._context is not None
        entities: list[Entity] = []
        if platform is Platform.SENSOR:
            entities.append(SystemInfoSensor(self._context))
        for module in self._modules:
            entities.extend(module.entities(platform))
        add_entities(entities)

    def _resolve_cerbo(self, device_id: str) -> CerboEntityMap:
        try:
            cerbo = CerboDiscovery(self._hass).resolve(device_id)
        except ValueError as err:
            raise ConfigEntryNotReady(f"Cerbo GX device not found: {err}") from err
        if missing := cerbo.missing_required():
            raise ConfigEntryNotReady(
                "Cerbo GX entities not available yet: " + ", ".join(r.name.lower() for r in missing)
            )
        return cerbo

    @staticmethod
    def _inverter_override(value: object) -> int | None:
        try:
            return int(float(value)) if value not in (None, "") else None  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None

    def _ensure_hub_device(self, cerbo_device_id: str) -> str:
        """Register the main device now, so the module devices can point to it (via_device_id)."""
        info = self._device_info(cerbo_device_id)
        devices = dr.async_get(self._hass)
        hub = devices.async_get_or_create(
            config_entry_id=self._entry.entry_id,
            identifiers=info["identifiers"],
            name=info.get("name"),
            manufacturer=info.get("manufacturer"),
            model=info.get("model"),
        )
        if cerbo_device_id and hub.via_device_id != cerbo_device_id and devices.async_get(cerbo_device_id):
            devices.async_update_device(hub.id, via_device_id=cerbo_device_id)
        return hub.id

    def _device_info(self, cerbo_device_id: str) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._entry.entry_id)},
            name=NAME,
            manufacturer="Victron Solar Optimizer",
            model="Cerbo GX optimizer",
            via_device_id=cerbo_device_id,
        )

    async def _async_options_changed(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        hass.config_entries.async_schedule_reload(entry.entry_id)
