"""Creates the persisted storage sections of one config entry (one HA Store file per section)."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from ...const import DOMAIN
from .storage_section import StorageSection


class StorageService:
    """Creates the persisted storage sections of one config entry (one HA Store file per section).

    File key: ``f"{DOMAIN}.{entry_id}.{name}"`` under ``.storage/``, so solar and ev never write the
    same file. Asking twice for the same name returns the same section.
    """

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._hass = hass
        self._entry_id = entry_id
        self._sections: dict[str, StorageSection] = {}

    def section(self, name: str, version: int = 1) -> StorageSection:
        if name not in self._sections:
            store: Store[dict] = Store(self._hass, version, f"{DOMAIN}.{self._entry_id}.{name}")
            self._sections[name] = StorageSection(store, name)
        return self._sections[name]

    async def async_flush_all(self) -> None:
        """Write every section with unsaved changes."""
        for section in self._sections.values():
            await section.async_flush()
