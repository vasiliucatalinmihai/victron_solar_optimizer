"""Base class for reading HA entity states safely (unavailable/unknown -> default, unit handling)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from enum import Enum
from typing import TYPE_CHECKING, Any, TypeVar

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, State

E = TypeVar("E", bound=Enum)

# Aliases: the methods below are named float/int/bool (architecture 2.1), which would shadow the
# builtins inside annotations evaluated in class scope by type checkers.
_Float = float
_Int = int
_Bool = bool


class StateReader:
    """Base class for reading HA entity states safely (unavailable/unknown -> default, unit handling).

    Uses only ``hass.states.get(entity_id)`` and the State attributes ``state``, ``attributes``,
    ``last_changed``, ``last_updated`` and ``last_reported``, so it works with test fakes.
    Every read accepts ``entity_id=None`` (optional entity not configured) and returns the default.
    """

    INVALID_STATES = frozenset({"unknown", "unavailable", "none", ""})
    TRUE_STATES = frozenset({"on", "true", "home", "plugged", "plugged_in", "connected", "yes", "1"})
    _POWER_FACTORS = {"w": 1.0, "kw": 1000.0, "mw": 1_000_000.0}
    _ENERGY_FACTORS = {"wh": 0.001, "kwh": 1.0, "mwh": 1000.0}

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    # --- raw -------------------------------------------------------------------------------
    def state(self, entity_id: str | None) -> State | None:
        """The HA State object, or None."""
        if not entity_id:
            return None
        return self._hass.states.get(entity_id)

    def is_available(self, entity_id: str | None) -> _Bool:
        """True if the entity exists and is not unknown/unavailable."""
        st = self.state(entity_id)
        return st is not None and str(st.state).lower() not in self.INVALID_STATES

    # --- typed reads -------------------------------------------------------------------------
    def text(self, entity_id: str | None, default: str | None = None) -> str | None:
        """State string, or default if missing/unknown/unavailable."""
        st = self.state(entity_id)
        if st is None or str(st.state).lower() in self.INVALID_STATES:
            return default
        return str(st.state)

    def float(self, entity_id: str | None, default: _Float | None = None) -> _Float | None:
        """State as float; unknown, unavailable, missing or non-numeric -> default."""
        raw = self.text(entity_id)
        if raw is None:
            return default
        try:
            value = _Float(raw)
        except ValueError:
            return default
        return value if value == value else default  # NaN -> default

    def int(self, entity_id: str | None, default: _Int | None = None) -> _Int | None:
        """State as int (truncated toward zero, like Jinja ``| int``); invalid -> default."""
        value = self.float(entity_id)
        return default if value is None else _Int(value)

    def bool(self, entity_id: str | None, default: _Bool | None = None) -> _Bool | None:
        """True for on/true/home/plugged/...; any other valid state (off, not_home, a zone) -> False."""
        raw = self.text(entity_id)
        if raw is None:
            return default
        return raw.lower() in self.TRUE_STATES

    def enum(self, entity_id: str | None, enum_cls: type[E], default: E) -> E:
        """State converted to ``enum_cls`` by value (exact, then lower-case), else default."""
        raw = self.text(entity_id)
        if raw is None:
            return default
        for candidate in (raw, raw.lower()):
            try:
                return enum_cls(candidate)
            except ValueError:
                continue
        return default

    def power_w(self, entity_id: str | None, default: _Float | None = None) -> _Float | None:
        """Power in W, converting kW/MW using ``unit_of_measurement``."""
        value = self.float(entity_id)
        if value is None:
            return default
        return value * self._factor(entity_id, self._POWER_FACTORS)

    def energy_kwh(self, entity_id: str | None, default: _Float | None = None) -> _Float | None:
        """Energy in kWh, converting Wh/MWh using ``unit_of_measurement``."""
        value = self.float(entity_id)
        if value is None:
            return default
        return value * self._factor(entity_id, self._ENERGY_FACTORS)

    def attr(self, entity_id: str | None, name: str, default: Any = None) -> Any:
        """One attribute value, or default."""
        st = self.state(entity_id)
        if st is None:
            return default
        value = st.attributes.get(name)
        return default if value is None else value

    def attr_float(self, entity_id: str | None, name: str, default: _Float | None = None) -> _Float | None:
        """One attribute as float, or default."""
        value = self.attr(entity_id, name)
        try:
            return default if value is None else _Float(value)
        except (TypeError, ValueError):
            return default

    def sum_power_w(self, entity_ids: Iterable[str | None]) -> _Float | None:
        """Sum of the available parts in W; None if every part is unavailable (or no ids)."""
        return self._sum(self.power_w(e) for e in entity_ids)

    def sum_energy_kwh(self, entity_ids: Iterable[str | None]) -> _Float | None:
        """Sum of the available parts in kWh; None if every part is unavailable (or no ids)."""
        return self._sum(self.energy_kwh(e) for e in entity_ids)

    # --- timing ------------------------------------------------------------------------------
    def last_changed(self, entity_id: str | None) -> datetime | None:
        st = self.state(entity_id)
        return st.last_changed if st is not None else None

    def last_updated(self, entity_id: str | None) -> datetime | None:
        st = self.state(entity_id)
        return st.last_updated if st is not None else None

    def age(self, entity_id: str | None, now: datetime) -> timedelta | None:
        """now - last_reported (falls back to last_updated); None if the entity is missing."""
        st = self.state(entity_id)
        if st is None:
            return None
        seen = getattr(st, "last_reported", None) or st.last_updated
        return now - seen

    # --- helpers -----------------------------------------------------------------------------
    def _factor(self, entity_id: str | None, table: dict[str, _Float]) -> _Float:
        unit = self.attr(entity_id, "unit_of_measurement")
        return table.get(str(unit).lower(), 1.0) if unit else 1.0

    @staticmethod
    def _sum(values: Iterable[_Float | None]) -> _Float | None:
        parts = [v for v in values if v is not None]
        return sum(parts) if parts else None
