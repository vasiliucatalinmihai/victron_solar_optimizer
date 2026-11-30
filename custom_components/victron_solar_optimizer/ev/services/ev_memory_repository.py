"""Loads and saves EvMemory in its storage section (ev_memory)."""

from __future__ import annotations

from ...shared.services.storage_section import StorageSection
from ..domain.models.ev_memory import EvMemory


class EvMemoryRepository:
    """Loads and saves EvMemory in its storage section (delayed save; flush on stop)."""

    def __init__(self, section: StorageSection) -> None:
        self._section = section
        self.memory = EvMemory()

    async def async_load(self) -> EvMemory:
        self.memory = EvMemory.from_dict(await self._section.async_load())
        return self.memory

    def save(self) -> None:
        self._section.replace(self.memory.to_dict())

    async def async_flush(self) -> None:
        await self._section.async_flush()
