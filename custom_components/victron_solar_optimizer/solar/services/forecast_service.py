"""Reads the VRM forecast sensors of the configured VRM device (and, optionally, the weather)."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from ...const import CONF_VRM_DEVICE, CONF_WEATHER_ENTITY, VRM_DOMAIN
from ...shared.config.entry_settings import EntrySettings
from ...shared.services.state_reader import StateReader
from ..domain.models.solar_forecast import SolarForecast
from .vrm_entity_resolver import VrmEntityResolver

_LOGGER = logging.getLogger(__name__)


class ForecastService:
    """Reads the VRM forecast sensors of the configured VRM device (and, optionally, the weather).

    The sensors are resolved through the entity registry from the VRM device (CONF_VRM_DEVICE);
    without a device every entity of the VRM integration is considered. Unresolved or unavailable
    sensors give None (the planner then uses 0, as the YAML).
    """

    def __init__(self, hass: HomeAssistant, reader: StateReader, settings: EntrySettings) -> None:
        self._hass = hass
        self._reader = reader
        self._settings = settings
        self._ids: dict[str, str] | None = None

    @property
    def entity_ids(self) -> dict[str, str]:
        if self._ids is None or len(self._ids) < len(VrmEntityResolver.SUFFIXES):
            self._ids = self._resolve()
        return dict(self._ids)

    def read(self) -> SolarForecast:
        ids = self.entity_ids
        values = {f: self._reader.energy_kwh(ids.get(f)) for f in VrmEntityResolver.SUFFIXES}
        return SolarForecast(**values)

    async def async_weather_daily(self, days: int = 2) -> list[dict[str, Any]]:
        """Daily weather forecast of the configured weather entity ([] if none or on error)."""
        entity_id = self._settings.get(CONF_WEATHER_ENTITY)
        if not entity_id:
            return []
        try:
            response = await self._hass.services.async_call(
                "weather", "get_forecasts", {"entity_id": entity_id, "type": "daily"},
                blocking=True, return_response=True)
        except Exception:  # noqa: BLE001 - the weather is optional
            _LOGGER.debug("weather.get_forecasts failed for %s", entity_id, exc_info=True)
            return []
        forecast = ((response or {}).get(entity_id) or {}).get("forecast") or []
        return list(forecast)[:days]

    def _resolve(self) -> dict[str, str]:
        registry = er.async_get(self._hass)
        device_id = self._settings.get(CONF_VRM_DEVICE)
        if device_id:
            entries = er.async_entries_for_device(registry, device_id)
        else:
            entries = [e for e in registry.entities.values() if e.platform == VRM_DOMAIN]
        ids = VrmEntityResolver().resolve((e.entity_id, e.unique_id) for e in entries
                                          if e.disabled_by is None)
        if len(ids) < len(VrmEntityResolver.SUFFIXES):
            _LOGGER.debug("VRM forecast sensors found: %s", ids)
        return ids
