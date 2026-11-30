"""Builds SolarSnapshot from the Cerbo entities, the signal means and the sun window."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from ...shared.models.time_window import TimeWindow
from ...shared.services.clock import Clock
from ...shared.services.state_reader import StateReader
from ...shared.victron.cerbo_entity_role import CerboEntityRole
from ...shared.victron.power_flow_reader import PowerFlowReader
from ..domain.learning.pv_calibration import MpptYield
from ..domain.models.signal_means import SignalMeans
from ..domain.models.solar_snapshot import SolarSnapshot

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


class SolarStateReader(StateReader):
    """Builds SolarSnapshot from the Cerbo entities, the signal means and the sun window.

    The sun window is today's while now is before today's sunset, else tomorrow's (what the YAML
    derives from ``sun.next_setting/next_rising``). Uses only ``hass.states`` (works with fakes).
    """

    def __init__(self, hass: HomeAssistant, power_flow: PowerFlowReader, clock: Clock) -> None:
        super().__init__(hass)
        self._flow = power_flow
        self._clock = clock

    @property
    def clock(self) -> Clock:
        return self._clock

    def sun_window(self, now: datetime) -> TimeWindow:
        today = self._clock.sun_window(now.date())
        if now < today.end:
            return today
        return self._clock.sun_window(now.date() + timedelta(days=1))

    def snapshot(self, means: SignalMeans, now: datetime | None = None) -> SolarSnapshot:
        now = now or self._clock.now()
        return SolarSnapshot(
            now=now,
            flow=self._flow.read(now),
            pv_mean15_w=means.pv_mean15_w,
            pv_mean60_w=means.pv_mean60_w,
            house_no_ev_w=means.house_no_ev_w,
            house_no_ev_mean60_w=means.house_no_ev_mean60_w,
            sun=self.sun_window(now),
            mppt_yield_today_kwh=self._flow.mppt_yield_today_kwh(),
        )

    def soc(self) -> float | None:
        return self._flow.battery_soc_pct()

    def soc_last_changed(self) -> datetime | None:
        return self.last_changed(self._flow.cerbo.one(CerboEntityRole.BATTERY_SOC))

    def pv_power_w(self) -> float | None:
        return self.power_w(self._flow.cerbo.one(CerboEntityRole.PV_POWER))

    def consumption_w(self) -> float | None:
        cerbo = self._flow.cerbo
        ids = [e for r in (CerboEntityRole.CONSUMPTION_L1, CerboEntityRole.CONSUMPTION_L2,
                           CerboEntityRole.CONSUMPTION_L3) for e in cerbo.all(r)]
        return self.sum_power_w(ids)

    def pv_entity_ids(self) -> list[str]:
        return list(self._flow.cerbo.all(CerboEntityRole.PV_POWER))

    def consumption_entity_ids(self) -> list[str]:
        cerbo = self._flow.cerbo
        return [e for r in (CerboEntityRole.CONSUMPTION_L1, CerboEntityRole.CONSUMPTION_L2,
                            CerboEntityRole.CONSUMPTION_L3) for e in cerbo.all(r)]

    def mppt_yields(self) -> list[MpptYield]:
        """Per-MPPT counters; yield_yesterday is paired with yield_today by entity id."""
        cerbo = self._flow.cerbo
        today_ids = list(cerbo.all(CerboEntityRole.MPPT_YIELD_TODAY))
        yesterday_ids = list(cerbo.all(CerboEntityRole.MPPT_YIELD_YESTERDAY))
        by_key = {y.replace("yield_yesterday", "yield_today"): y for y in yesterday_ids}
        result: list[MpptYield] = []
        for i, today in enumerate(today_ids):
            yday = by_key.get(today) or (yesterday_ids[i] if i < len(yesterday_ids) else None)
            result.append(MpptYield(self.energy_kwh(today), self.energy_kwh(yday),
                                    self.last_changed(yday)))
        return result

    def mppt_max_power_today_w(self) -> float | None:
        return self._flow.mppt_max_power_today_w()
