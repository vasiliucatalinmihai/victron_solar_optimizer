"""Victron Solar Optimizer: HA entry point. Only creates and starts OptimizerApp."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .app import OptimizerApp


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Start the optimizer for this config entry."""
    entry.runtime_data = OptimizerApp(hass, entry)
    return await entry.runtime_data.async_start()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Stop the optimizer for this config entry."""
    return await entry.runtime_data.async_stop()
