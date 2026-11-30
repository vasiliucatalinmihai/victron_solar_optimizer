"""Per-module store of user control values: the bridge between restored entities and controllers."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

_LOGGER = logging.getLogger(__name__)

Listener = Callable[[str, Any], None]


class ControlRegistry:
    """Per-module store of user control values: the bridge between restored entities and controllers.

    Flow: the module ``register``s every control key with its default (dry run: True). Each setting
    entity, in ``async_added_to_hass``, either ``set(key, value, restored=True)`` from its last
    state or ``mark_restored(key)`` when there is none. Controllers ``await async_wait_restored()``
    before their first real tick and read values with ``get``. Until restore completes, ``get``
    returns the default, so the dry-run switch reads ON (fail-safe).
    ``listen`` callbacks fire (synchronously) on every value change, from the UI or from code.
    Pure Python (asyncio only), usable in tests without HA.
    """

    def __init__(self) -> None:
        self._values: dict[str, Any] = {}
        self._defaults: dict[str, Any] = {}
        self._pending: set[str] = set()
        self._has_restored_value: set[str] = set()
        self._listeners: list[Listener] = []
        self._restored_event: asyncio.Event | None = None

    # --- registration ----------------------------------------------------------------------
    def register(self, key: str, default: Any) -> None:
        """Declare a control with its default; idempotent (a second call keeps the current value)."""
        if key in self._defaults:
            return
        self._defaults[key] = default
        self._values[key] = default
        self._pending.add(key)
        if self._restored_event is not None:
            self._restored_event.clear()

    def keys(self) -> list[str]:
        return list(self._defaults)

    def default(self, key: str) -> Any:
        return self._defaults[key]

    # --- values ----------------------------------------------------------------------------
    def get(self, key: str) -> Any:
        """Current value (the default until restored or set)."""
        return self._values[key]

    def set(self, key: str, value: Any, *, restored: bool = False) -> None:
        """Change a value and notify listeners when it changed; ``restored=True`` from entity restore."""
        if key not in self._defaults:
            raise KeyError(f"control {key!r} not registered")
        if restored:
            self._has_restored_value.add(key)
            self._mark_done(key)
        old = self._values.get(key)
        self._values[key] = value
        if old != value:
            self._notify(key, value)

    def mark_restored(self, key: str) -> None:
        """Entity restore finished without a previous state: keep the default."""
        if key in self._defaults:
            self._mark_done(key)

    def seed_if_unrestored(self, key: str, value: Any) -> bool:
        """Apply a migrated value only if the entity had no restored state; True if applied."""
        if key not in self._defaults or key in self._has_restored_value:
            return False
        self.set(key, value)
        self._has_restored_value.add(key)  # seeded once; later seeds are ignored
        return True

    def is_restored(self, key: str) -> bool:
        return key in self._defaults and key not in self._pending

    @property
    def all_restored(self) -> bool:
        return not self._pending

    async def async_wait_restored(self, timeout: float = 60.0) -> bool:
        """Wait until every registered control is restored; False on timeout (defaults are kept)."""
        if self.all_restored:
            return True
        if self._restored_event is None:
            self._restored_event = asyncio.Event()
        try:
            await asyncio.wait_for(self._restored_event.wait(), timeout)
        except TimeoutError:
            _LOGGER.warning("Controls not restored after %.0f s: %s (using defaults)",
                            timeout, sorted(self._pending))
            return False
        return True

    # --- listeners ---------------------------------------------------------------------------
    def listen(self, callback: Listener) -> Callable[[], None]:
        """Call ``callback(key, value)`` on every change; returns an (idempotent) unsubscribe."""
        self._listeners.append(callback)

        def unsubscribe() -> None:
            if callback in self._listeners:
                self._listeners.remove(callback)

        return unsubscribe

    def _notify(self, key: str, value: Any) -> None:
        for cb in list(self._listeners):
            try:
                cb(key, value)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Control listener failed for %s", key)

    def _mark_done(self, key: str) -> None:
        self._pending.discard(key)
        if not self._pending and self._restored_event is not None:
            self._restored_event.set()
