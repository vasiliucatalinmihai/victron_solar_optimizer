"""Current import/export prices: a configured price entity wins, else the fixed price."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...const import (
    CONF_EXPORT_PRICE,
    CONF_EXPORT_PRICE_ENTITY,
    CONF_IMPORT_PRICE,
    CONF_IMPORT_PRICE_ENTITY,
)
from ..models.tariff import Tariff
from .state_reader import StateReader

if TYPE_CHECKING:
    from ..config.entry_settings import EntrySettings


class TariffProvider:
    """Current import/export prices: a configured price entity wins when available, else the fixed price."""

    def __init__(self, reader: StateReader, settings: EntrySettings, currency: str) -> None:
        self._reader = reader
        self._settings = settings
        self._currency = currency

    def current(self) -> Tariff:
        return Tariff(
            import_per_kwh=self._price(CONF_IMPORT_PRICE_ENTITY, CONF_IMPORT_PRICE),
            export_per_kwh=self._price(CONF_EXPORT_PRICE_ENTITY, CONF_EXPORT_PRICE),
            currency=self._currency,
        )

    def _price(self, entity_key: str, fixed_key: str) -> float:
        from_entity = self._reader.float(self._settings.get(entity_key))
        if from_entity is not None:
            return from_entity
        try:
            return float(self._settings.get(fixed_key, 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0
