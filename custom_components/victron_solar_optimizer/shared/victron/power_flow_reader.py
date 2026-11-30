"""Reads the live PowerFlow and the MPPT yields from the resolved Cerbo entities."""

from __future__ import annotations

from datetime import datetime

from ..models.power_flow import PowerFlow
from ..services.state_reader import StateReader
from .cerbo_entity_map import CerboEntityMap
from .cerbo_entity_role import CerboEntityRole as R


class PowerFlowReader:
    """Reads the live PowerFlow and the MPPT yields from the resolved Cerbo entities.

    Grid and consumption are summed over L1..L3 (available phases only). MPPT values are summed
    over every solar charger of the GX. Values are None when every part is unavailable.
    """

    _GRID = (R.GRID_POWER_L1, R.GRID_POWER_L2, R.GRID_POWER_L3)
    _CONSUMPTION = (R.CONSUMPTION_L1, R.CONSUMPTION_L2, R.CONSUMPTION_L3)

    def __init__(self, reader: StateReader, cerbo: CerboEntityMap) -> None:
        self._reader = reader
        self._cerbo = cerbo

    @property
    def cerbo(self) -> CerboEntityMap:
        return self._cerbo

    def read(self, now: datetime) -> PowerFlow:
        r = self._reader
        return PowerFlow(
            at=now,
            pv_w=r.power_w(self._cerbo.one(R.PV_POWER)),
            grid_w=r.sum_power_w(self._ids(self._GRID)),
            battery_w=r.power_w(self._cerbo.one(R.BATTERY_POWER)),
            battery_soc_pct=r.float(self._cerbo.one(R.BATTERY_SOC)),
            consumption_w=r.sum_power_w(self._ids(self._CONSUMPTION)),
        )

    def battery_soc_pct(self) -> float | None:
        return self._reader.float(self._cerbo.one(R.BATTERY_SOC))

    def mppt_yield_today_kwh(self) -> float | None:
        """Sum of every MPPT's yield today, kWh."""
        return self._reader.sum_energy_kwh(self._cerbo.all(R.MPPT_YIELD_TODAY))

    def mppt_yield_yesterday_kwh(self) -> float | None:
        """Sum of every MPPT's yield yesterday, kWh (the 21:20 reset fallback)."""
        return self._reader.sum_energy_kwh(self._cerbo.all(R.MPPT_YIELD_YESTERDAY))

    def mppt_yield_yesterday_changed_at(self) -> datetime | None:
        """Latest last_changed of the yield-yesterday entities (detects the MPPT day roll)."""
        stamps = [self._reader.last_changed(e) for e in self._cerbo.all(R.MPPT_YIELD_YESTERDAY)]
        valid = [s for s in stamps if s is not None]
        return max(valid) if valid else None

    def mppt_max_power_today_w(self) -> float | None:
        """Sum of every MPPT's max power today, W (array peak learning)."""
        return self._reader.sum_power_w(self._cerbo.all(R.MPPT_MAX_POWER_TODAY))

    def _ids(self, roles: tuple[R, ...]) -> list[str]:
        return [e for role in roles for e in self._cerbo.all(role)]
