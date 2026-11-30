"""In-memory stand-in for homeassistant.helpers.storage.Store (StorageSection tests)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


class FakeStore:
    """In-memory stand-in for homeassistant.helpers.storage.Store (StorageSection tests)."""

    def __init__(self, initial: Any = None) -> None:
        self.saved: Any = initial
        self.save_count = 0
        self.pending: Callable[[], Any] | None = None
        self.removed = False

    async def async_load(self) -> Any:
        return self.saved

    def async_delay_save(self, data_func: Callable[[], Any], delay: float = 0) -> None:
        self.pending = data_func

    async def async_save(self, data: Any) -> None:
        self.pending = None
        self.saved = data
        self.save_count += 1

    async def async_remove(self) -> None:
        self.saved = None
        self.removed = True

    def fire_delayed(self) -> None:
        """Simulate the delayed save timer firing."""
        if self.pending is not None:
            func, self.pending = self.pending, None
            self.saved = func()
            self.save_count += 1
