"""HA datetime platform: required file name; adds the datetime entities of the enabled modules."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Delegate to OptimizerApp (HA requires this module-level function)."""
    entry.runtime_data.add_platform_entities(Platform.DATETIME, async_add_entities)
