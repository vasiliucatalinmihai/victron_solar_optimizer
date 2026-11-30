"""Read access to a config entry's settings (data from setup, overridden by options)."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry


class EntrySettings:
    """Read access to a config entry's settings (data from setup, overridden by options)."""

    def __init__(self, entry: ConfigEntry) -> None:
        self._values: dict[str, Any] = {**entry.data, **entry.options}

    def get(self, key: str, default: Any = None) -> Any:
        """Value of one setting."""
        return self._values.get(key, default)

    def as_dict(self) -> dict[str, Any]:
        """All settings (copy)."""
        return dict(self._values)
