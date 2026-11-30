"""One-time, read-only import of the YAML Victron optimizer helpers into SolarMemory."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from ...shared.migration.legacy_helper import LegacyHelper
from ...shared.entities.setting_spec import NumberSpec
from ...shared.migration.legacy_parser import LegacyParser
from ..domain.models.day_record import DayRecord
from ..domain.models.solar_memory import SolarMemory

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SolarImportResult:
    """Memory after the import and the control seed (applied only if the entity was not restored)."""

    memory: SolarMemory
    ev_day_reserve_seed: float | None


class SolarLegacyImport:
    """One-time, read-only import of the YAML Victron optimizer helpers into SolarMemory.

    Runs only while ``memory.migrated`` is False and sets it afterwards. Never writes to HA.
    ``ev_house_battery_reserve`` is returned as a seed for the ``ev_day_battery_reserve`` number,
    which the module applies with ``registry.seed_if_unrestored`` after restore.
    """

    HELPERS: tuple[LegacyHelper, ...] = (
        LegacyHelper("input_number.victron_solar_pv_forecast_scale", "pv_scale", LegacyParser.FLOAT),
        LegacyHelper("input_number.victron_solar_consumption_forecast_scale", "consumption_scale",
                     LegacyParser.FLOAT),
        LegacyHelper("input_text.victron_solar_forecast_history", "history", LegacyParser.JSON_LIST),
        LegacyHelper("input_datetime.victron_last_full_charge", "last_full_charge",
                     LegacyParser.DATETIME),
        LegacyHelper("input_number.ev_house_battery_reserve", "ev_day_reserve", LegacyParser.FLOAT),
    )

    # Shadow mode (dry run): the reserve number follows the YAML helper.
    MIRROR_HELPERS: tuple[LegacyHelper, ...] = (
        LegacyHelper("input_number.ev_house_battery_reserve", "ev_day_reserve", LegacyParser.FLOAT),
    )

    SCALE_MIN = 0.5
    SCALE_MAX = 3.0

    def apply(self, memory: SolarMemory, values: Mapping[str, Any], today: date) -> SolarImportResult:
        """Merge the imported ``values`` ({field: parsed value}) into memory; sets ``migrated``."""
        if memory.migrated:
            return SolarImportResult(memory, None)
        changes: dict[str, Any] = {"migrated": True}
        for key in ("pv_scale", "consumption_scale"):
            if key in values:
                changes[key] = round(min(max(float(values[key]), self.SCALE_MIN), self.SCALE_MAX), 2)
        if "history" in values and not memory.history:
            changes["history"] = self._history(values["history"], today)
        full = values.get("last_full_charge")
        if isinstance(full, datetime) and memory.last_full_charge is None and full.year > 1970:
            changes["last_full_charge"] = full
        seed = values.get("ev_day_reserve")
        merged = memory.with_changes(**changes)
        _LOGGER.info("Solar legacy import: %s", {k: v for k, v in changes.items() if k != "history"}
                     | {"history_days": len(merged.history)})
        return SolarImportResult(merged, float(seed) if seed is not None else None)

    @staticmethod
    def mirror_values(values: Mapping[str, Any], reserve: NumberSpec) -> dict[str, Any]:
        """Mirrored helper values as control values (``ev_day_reserve`` -> the reserve number)."""
        raw = values.get("ev_day_reserve")
        if raw is None:
            return {}
        try:
            return {reserve.key: reserve.clamp(float(raw))}
        except (TypeError, ValueError):
            return {}

    @staticmethod
    def _history(rows: Any, today: date) -> tuple[DayRecord, ...]:
        """YAML rows ``[pv_act, pv_fc, cons_act, cons_fc]``, oldest first; the last row is yesterday."""
        parsed: list[DayRecord] = []
        items = list(rows) if isinstance(rows, list) else []
        for i, row in enumerate(items):
            day = today - timedelta(days=len(items) - i)
            try:
                parsed.append(DayRecord.from_legacy(row, day))
            except (TypeError, ValueError):
                continue
        return tuple(parsed[-7:])
