"""Daily weather forecast through the weather.get_forecasts service."""

from __future__ import annotations

import logging
from datetime import datetime, tzinfo
from typing import TYPE_CHECKING, Any

from ..domain.models.daily_weather import DailyWeather

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


class WeatherReader:
    """Daily weather forecast through ``weather.get_forecasts`` (type daily), as local dates."""

    def __init__(self, hass: HomeAssistant, entity_id: str | None, tz: tzinfo | None) -> None:
        self._hass = hass
        self._entity = entity_id
        self._tz = tz

    async def async_daily(self) -> list[DailyWeather] | None:
        if not self._entity:
            return None
        try:
            response = await self._hass.services.async_call(
                "weather", "get_forecasts", {"entity_id": self._entity, "type": "daily"},
                blocking=True, return_response=True)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Weather forecast failed: %s", err)
            return None
        return self.parse(response, self._entity, self._tz)

    @staticmethod
    def parse(response: Any, entity_id: str, tz: tzinfo | None) -> list[DailyWeather]:
        days: list[DailyWeather] = []
        block = (response or {}).get(entity_id) or {}
        for item in block.get("forecast") or []:
            try:
                at = datetime.fromisoformat(str(item["datetime"]))
            except (KeyError, ValueError):
                continue
            if tz is not None and at.tzinfo is not None:
                at = at.astimezone(tz)
            days.append(DailyWeather(at.date(), str(item.get("condition") or "")))
        return days
