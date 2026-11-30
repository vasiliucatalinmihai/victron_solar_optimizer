"""The only Victron write gateway: ESS grid setpoint and min SoC (dry run never writes)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from ...shared.services.state_reader import StateReader
from ...shared.victron.cerbo_entity_map import CerboEntityMap
from ...shared.victron.cerbo_entity_role import CerboEntityRole
from ..domain.models.battery_plan import BatteryPlan

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WriteResult:
    """Outcome of one apply: what differed, what was written (live) or would be (dry run)."""

    at: datetime
    dry_run: bool
    targets: dict[str, float]
    would_write: dict[str, float] = field(default_factory=dict)   # entity_id -> value (differs)
    written: dict[str, float] = field(default_factory=dict)       # entity_id -> value (live only)
    errors: dict[str, str] = field(default_factory=dict)

    @property
    def changed(self) -> bool:
        return bool(self.would_write)

    def as_dict(self) -> dict[str, Any]:
        return {"at": self.at.isoformat(), "dry_run": self.dry_run, "targets": dict(self.targets),
                "would_write": dict(self.would_write), "written": dict(self.written),
                "errors": dict(self.errors)}


class VictronService:
    """The only Victron write gateway: ESS grid setpoint and min SoC through ``number.set_value``.

    Writes only when the target differs from the current state (YAML apply guard), setpoint first,
    then min SoC. In dry run no service is ever called: the differences are returned as
    ``would_write`` (bug B10: nothing else is written either, there are no helper writes).
    """

    def __init__(self, hass: HomeAssistant, cerbo: CerboEntityMap, reader: StateReader) -> None:
        self._hass = hass
        self._reader = reader
        self._setpoint = cerbo.one(CerboEntityRole.AC_POWER_SETPOINT)
        self._min_soc = cerbo.one(CerboEntityRole.ESS_MIN_SOC)

    @property
    def entity_ids(self) -> dict[str, str | None]:
        return {"setpoint": self._setpoint, "min_soc": self._min_soc}

    def current(self) -> dict[str, float | None]:
        return {"setpoint": self._reader.float(self._setpoint),
                "min_soc": self._reader.float(self._min_soc)}

    def pending(self, plan: BatteryPlan) -> dict[str, float]:
        """{entity_id: target} for every target that differs from the current state."""
        diff: dict[str, float] = {}
        for entity_id, target in ((self._setpoint, plan.setpoint_w), (self._min_soc, plan.min_soc_pct)):
            if entity_id is None:
                continue
            if self._reader.float(entity_id) != float(target):
                diff[entity_id] = float(target)
        return diff

    async def async_apply(self, plan: BatteryPlan, dry_run: bool, now: datetime) -> WriteResult:
        targets = {"setpoint_w": float(plan.setpoint_w), "min_soc_pct": float(plan.min_soc_pct)}
        diff = self.pending(plan)
        if dry_run or not diff:
            if diff:
                _LOGGER.info("DRY RUN - %s: setpoint %s W, min SoC %s %%", plan.reason,
                             plan.setpoint_w, plan.min_soc_pct)
            return WriteResult(now, dry_run, targets, would_write=diff)
        written: dict[str, float] = {}
        errors: dict[str, str] = {}
        _LOGGER.info("%s: setpoint %s W, min SoC %s %%", plan.reason, plan.setpoint_w, plan.min_soc_pct)
        for entity_id, value in diff.items():
            try:
                await self._hass.services.async_call(
                    "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True)
                written[entity_id] = value
            except Exception as err:  # noqa: BLE001 - report, try the other entity
                _LOGGER.warning("Writing %s = %s failed: %s", entity_id, value, err)
                errors[entity_id] = str(err)
        return WriteResult(now, dry_run, targets, would_write=diff, written=written, errors=errors)
