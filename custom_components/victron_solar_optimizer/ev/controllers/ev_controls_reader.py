"""Reads the EV user controls from the ControlRegistry into an EvControls value."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ...shared.services.control_registry import ControlRegistry
from ..domain.models.charge_mode import ChargeMode
from ..domain.models.ev_controls import EvControls
from ..entities.ev_specs import EvSpecs as S


class EvControlsReader:
    """Registers the EV control keys (defaults) and reads them into EvControls.

    Until restore completes the registry returns the defaults, so dry run reads ON (fail-safe).
    """

    MODE_KEYS = frozenset({S.CHARGE_MODE.key, S.DRY_RUN.key})

    def __init__(self, registry: ControlRegistry) -> None:
        self._r = registry
        for spec in (S.CHARGE_MODE, *S.NUMBERS, *S.TOGGLES, *S.DATETIMES):
            registry.register(spec.key, spec.default)

    @property
    def registry(self) -> ControlRegistry:
        return self._r

    def read(self) -> EvControls:
        r = self._r
        mode = ChargeMode.from_legacy(str(r.get(S.CHARGE_MODE.key))) or ChargeMode.AUTO
        departure = r.get(S.TRIP_DEPARTURE.key)
        ready_at = r.get(S.SCHEDULE_READY_AT.key)
        return EvControls(
            mode=mode,
            target_soc=self._num(S.TARGET_SOC.key, 80),
            min_soc=self._num(S.MIN_SOC.key, 25),
            max_amps=int(self._num(S.MAX_AMPS.key, 25)),
            trip_enabled=bool(r.get(S.TRIP_MODE.key)),
            trip_departure=departure if isinstance(departure, datetime) else None,
            grid_charge_tonight=bool(r.get(S.GRID_CHARGE_TONIGHT.key)),
            grid_target_soc=self._num(S.GRID_TARGET_SOC.key, 80),
            change_interval_min=self._num(S.CHANGE_INTERVAL.key, 3),
            dry_run=bool(r.get(S.DRY_RUN.key)),
            schedule_ready_at=ready_at if isinstance(ready_at, datetime) else None,
            schedule_target_soc=self._num(S.SCHEDULE_TARGET_SOC.key, 80),
        )

    def set(self, key: str, value: Any) -> None:
        self._r.set(key, value)

    def _num(self, key: str, default: float) -> float:
        try:
            return float(self._r.get(key))
        except (TypeError, ValueError):
            return float(default)
