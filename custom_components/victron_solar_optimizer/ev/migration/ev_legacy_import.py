"""One-time, read-only import of the YAML EV helpers into EvMemory and the user controls."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from ...shared.migration.legacy_helper import LegacyHelper
from ...shared.migration.legacy_parser import LegacyParser as P
from ...shared.services.control_registry import ControlRegistry
from ..domain.models.charge_mode import ChargeMode
from ..domain.models.ev_memory import EvMemory
from ..entities.ev_specs import EvSpecs as S

_LOGGER = logging.getLogger(__name__)


class EvLegacyImport:
    """One-time, read-only import of the YAML EV helpers (architecture 4).

    ``HELPERS`` go into EvMemory once (``memory.migrated``): learned amps low/high, usage history,
    today's use, the last real car SoC (+ the helper's last_changed as its time), and the session
    energy since that reading (so the SoC estimate continues where the YAML left it).
    ``CONTROL_HELPERS`` seed the user controls, but only those without a restored entity state
    (``registry.seed_if_unrestored``). Dry run is never imported: it stays ON (safety).
    """

    CAR_SOC = "input_number.ev_car_soc"
    NOT_LEARNED_A = 3.0  # the helpers' minimum: the learner only stores currents > 3 A

    HELPERS: tuple[LegacyHelper, ...] = (
        LegacyHelper("input_number.ev_car_max_amps_low", "amps_low", P.FLOAT),
        LegacyHelper("input_number.ev_car_max_amps_high", "amps_high", P.FLOAT),
        LegacyHelper("input_text.ev_usage_history", "usage_history", P.JSON_LIST),
        LegacyHelper(CAR_SOC, "last_real_soc", P.FLOAT),
        LegacyHelper("input_number.ev_soc_used_today", "used_today_pct", P.FLOAT),
        LegacyHelper("input_number.ev_session_energy", "session_kwh", P.FLOAT),
        LegacyHelper("input_number.ev_soc_reference_energy", "soc_reference_kwh", P.FLOAT),
    )

    CONTROL_HELPERS: tuple[LegacyHelper, ...] = (
        LegacyHelper("input_select.ev_charge_mode", S.CHARGE_MODE.key, P.STATE),
        LegacyHelper("input_number.ev_target_soc", S.TARGET_SOC.key, P.FLOAT),
        LegacyHelper("input_number.ev_min_soc", S.MIN_SOC.key, P.FLOAT),
        LegacyHelper("input_number.ev_max_amps", S.MAX_AMPS.key, P.FLOAT),
        LegacyHelper("input_number.ev_grid_target_soc", S.GRID_TARGET_SOC.key, P.FLOAT),
        LegacyHelper("input_number.ev_current_change_interval", S.CHANGE_INTERVAL.key, P.FLOAT),
        LegacyHelper("input_boolean.ev_trip_mode", S.TRIP_MODE.key, P.STATE),
        LegacyHelper("input_datetime.ev_trip_departure", S.TRIP_DEPARTURE.key, P.DATETIME),
    )

    # Shadow mode (dry run): the user settings follow the YAML helpers. The night top-up target is
    # left out: the module computes it itself at 20:00 (that is what the comparison is for).
    MIRROR_HELPERS: tuple[LegacyHelper, ...] = tuple(
        h for h in CONTROL_HELPERS if h.field != S.GRID_TARGET_SOC.key)

    @staticmethod
    def apply(memory: EvMemory, values: Mapping[str, Any], soc_changed_at: datetime | None) -> EvMemory:
        """Merge imported values into memory and mark it migrated."""
        for name in ("amps_low", "amps_high"):
            v = values.get(name)
            if v is not None and float(v) > EvLegacyImport.NOT_LEARNED_A:
                setattr(memory, name, round(float(v), 1))
        history = values.get("usage_history")
        if isinstance(history, list):
            parsed = []
            for item in history:
                try:
                    parsed.append(round(float(item), 1))
                except (TypeError, ValueError):
                    continue
            memory.usage_history = parsed[-14:]
        if (v := values.get("used_today_pct")) is not None:
            memory.used_today_pct = round(float(v), 1)
        soc = values.get("last_real_soc")
        if soc is not None and float(soc) > 0:
            memory.last_real_soc = float(soc)
            memory.last_real_soc_at = soc_changed_at
            since = max(float(values.get("session_kwh") or 0.0)
                        - float(values.get("soc_reference_kwh") or 0.0), 0.0)
            memory.kwh_at_last_soc = memory.energy_total_kwh - since
        memory.migrated = True
        for key, value in values.items():
            _LOGGER.info("EV legacy import: %s = %r", key, value)
        return memory

    @staticmethod
    def control_seeds(values: Mapping[str, Any]) -> dict[str, Any]:
        """Imported helper values converted to control values (unknown / bad ones dropped)."""
        seeds: dict[str, Any] = {}
        for key, raw in values.items():
            if key == S.CHARGE_MODE.key:
                mode = ChargeMode.from_legacy(str(raw))
                if mode is not None:
                    seeds[key] = mode.value
            elif key == S.TRIP_MODE.key:
                if str(raw).lower() in ("on", "off"):
                    seeds[key] = str(raw).lower() == "on"
            elif key == S.TRIP_DEPARTURE.key:
                if isinstance(raw, datetime):
                    seeds[key] = raw
            else:
                spec = next((n for n in S.NUMBERS if n.key == key), None)
                if spec is not None:
                    try:
                        seeds[key] = spec.clamp(float(raw))
                    except (TypeError, ValueError):
                        continue
        return seeds

    @staticmethod
    def mirror_seeds(values: Mapping[str, Any], current_mode: str | None) -> dict[str, Any]:
        """Shadow mirror values; a Scheduled mode (no YAML equivalent) is never overwritten."""
        seeds = EvLegacyImport.control_seeds(values)
        if current_mode == ChargeMode.SCHEDULED.value:
            seeds.pop(S.CHARGE_MODE.key, None)
        return seeds

    @staticmethod
    def seed(registry: ControlRegistry, seeds: Mapping[str, Any]) -> list[str]:
        """Seed controls that were not restored; returns the keys applied."""
        applied = [k for k, v in seeds.items() if registry.seed_if_unrestored(k, v)]
        if applied:
            _LOGGER.info("EV controls seeded from the YAML helpers: %s", applied)
        return applied
