"""One persisted JSON document (one HA Store file) owned by one module or service."""

from __future__ import annotations

from typing import Any, Protocol


class SectionStore(Protocol):
    """The part of ``homeassistant.helpers.storage.Store`` a section uses (fakes implement it in tests)."""

    async def async_load(self) -> Any: ...

    def async_delay_save(self, data_func: Any, delay: float = 0) -> None: ...

    async def async_save(self, data: Any) -> None: ...

    async def async_remove(self) -> None: ...


class StorageSection:
    """One persisted JSON document (one HA Store file) owned by one module or service.

    Values must be JSON-native (convert datetimes to ISO strings, dataclasses via to_dict).
    ``set``/``replace`` schedule a delayed save (default 30 s); ``async_flush`` writes now if dirty
    (call it from ``async_stop``). Modules usually wrap a section in a typed repository.
    """

    def __init__(self, store: SectionStore, name: str, save_delay_s: float = 30.0) -> None:
        self._store = store
        self._name = name
        self._delay = save_delay_s
        self._data: dict[str, Any] = {}
        self._loaded = False
        self._dirty = False

    @property
    def name(self) -> str:
        return self._name

    @property
    def loaded(self) -> bool:
        return self._loaded

    @property
    def data(self) -> dict[str, Any]:
        """Copy of the current document (mutating it does not save; use set/replace)."""
        return dict(self._data)

    async def async_load(self) -> dict[str, Any]:
        """Load from disk once (later calls return the in-memory document)."""
        if not self._loaded:
            raw = await self._store.async_load()
            self._data = dict(raw) if isinstance(raw, dict) else {}
            self._loaded = True
        return self.data

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        """Set one key and schedule a delayed save."""
        self._data[key] = value
        self._schedule()

    def replace(self, data: dict[str, Any]) -> None:
        """Replace the whole document and schedule a delayed save."""
        self._data = dict(data)
        self._schedule()

    async def async_flush(self) -> None:
        """Write now if there are unsaved changes."""
        if self._dirty:
            self._dirty = False
            await self._store.async_save(dict(self._data))

    async def async_remove(self) -> None:
        """Delete the file and clear the document."""
        self._data = {}
        self._dirty = False
        await self._store.async_remove()

    def _schedule(self) -> None:
        self._dirty = True
        self._store.async_delay_save(self._snapshot, self._delay)

    def _snapshot(self) -> dict[str, Any]:
        self._dirty = False
        return dict(self._data)
