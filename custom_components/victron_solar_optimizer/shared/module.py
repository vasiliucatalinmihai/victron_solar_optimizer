"""Base for a feature module (solar, ev): owns its controllers, services and entities, and talks to other modules only through the MessageBus."""

from __future__ import annotations

from abc import ABC, abstractmethod

from homeassistant.const import Platform
from homeassistant.helpers.entity import Entity

from .module_context import ModuleContext


class OptimizerModule(ABC):
    """Base for a feature module (solar, ev): owns its controllers, services and entities, and talks to other modules only through the MessageBus.

    Composition: ``__init__`` is the module's own composition root; it receives only the
    ModuleContext and builds its internals (registry, repositories, services, controllers).

    Lifecycle (called by OptimizerApp):
    1. ``__init__``: register every control in the module's ControlRegistry (defaults; dry run ON).
    2. ``async_start()``: load memory (StorageSection), run the one-time legacy migration,
       subscribe to the bus. It runs BEFORE the platforms are set up, so entities (and their
       restored values) do not exist yet.
    3. ``entities(platform)``: called once per platform in ``platforms()``; setting entities
       restore into the registry when HA adds them.
    4. The first real tick happens only after ``homeassistant.helpers.start.async_at_started``
       AND ``registry.async_wait_restored()``. Until restore completes, dry run is treated as ON
       (the registry returns the default True), so nothing is written to the Victron or charger.
    5. ``async_stop()``: cancel timers and listeners, flush the module's storage sections.
    """

    name: str

    def __init__(self, context: ModuleContext) -> None:
        self._context = context

    @abstractmethod
    async def async_start(self) -> None:
        """Load memory, migrate, subscribe; schedule the first tick after restore (see class doc)."""

    @abstractmethod
    async def async_stop(self) -> None:
        """Stop controllers and listeners; flush storage."""

    @abstractmethod
    def platforms(self) -> set[Platform]:
        """HA platforms this module has entities on."""

    @abstractmethod
    def entities(self, platform: Platform) -> list[Entity]:
        """Entities of this module for one platform."""
