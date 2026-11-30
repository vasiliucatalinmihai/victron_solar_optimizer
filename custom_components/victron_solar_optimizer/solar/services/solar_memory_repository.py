"""Typed access to the Solar storage section (SolarMemory <-> JSON)."""

from __future__ import annotations

from ...shared.services.storage_section import StorageSection
from ..domain.models.solar_memory import SolarMemory


class SolarMemoryRepository:
    """Typed access to the Solar storage section: ``memory`` is the current value, ``update`` saves (delayed)."""

    def __init__(self, section: StorageSection) -> None:
        self._section = section
        self._memory = SolarMemory()

    @property
    def memory(self) -> SolarMemory:
        return self._memory

    async def async_load(self) -> SolarMemory:
        self._memory = SolarMemory.from_dict(await self._section.async_load())
        return self._memory

    def update(self, memory: SolarMemory) -> None:
        self._memory = memory
        self._section.replace(memory.to_dict())

    async def async_flush(self) -> None:
        await self._section.async_flush()
