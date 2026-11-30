"""Builds EvSnapshot from the configured charger and car entities."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from ...shared.services.clock import Clock
from ...shared.services.state_reader import StateReader
from ...shared.victron.power_flow_reader import PowerFlowReader
from ..domain.models.charger_status import ChargerStatus
from ..domain.models.ev_snapshot import EvSnapshot
from ..domain.tuning import DEFAULT_TUNING, EvTuning
from .ev_settings import EvSettings

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


class EvStateReader(StateReader):
    """Builds EvSnapshot from the configured charger and car entities (CONF_CHARGER_*, CONF_CAR_*).

    - Current limit range: ``min`` / ``max`` / ``step`` attributes of the current-limit number
      entity, falling back to 6 / 32 / 1 A when absent.
    - ``home``: tracker state == "home"; None when no tracker is configured or the tracker is
      unavailable / unknown (then home is assumed). The YAML treated an unavailable tracker as
      "not home", so a 3-minute car-cloud outage showed "Car not plugged in" during a real charge
      (replay 2026-11-22 11:50 UTC); with the B12 fix that would switch the charge off.
    - ``plugged_in``: None when not configured or unavailable.
    - Sun: the Clock's sun window (equivalent to ``sun.sun == above_horizon``).
    Uses only ``hass.states`` (works with test fakes).
    """

    def __init__(self, hass: HomeAssistant, settings: EvSettings, power_flow: PowerFlowReader,
                 clock: Clock, tuning: EvTuning = DEFAULT_TUNING) -> None:
        super().__init__(hass)
        self._s = settings
        self._power_flow = power_flow
        self._clock = clock
        self._t = tuning

    @property
    def settings(self) -> EvSettings:
        return self._s

    def limit_range(self) -> tuple[int, int, float]:
        """(min, max, step) of the charger current limit."""
        e = self._s.charger_max_current
        lo = self.attr_float(e, "min", float(self._t.min_amps))
        hi = self.attr_float(e, "max", float(self._t.max_amps_fallback))
        step = self.attr_float(e, "step", 1.0)
        lo_i, hi_i = int(lo or self._t.min_amps), int(hi or self._t.max_amps_fallback)
        if hi_i < lo_i:
            lo_i, hi_i = self._t.min_amps, self._t.max_amps_fallback
        return lo_i, hi_i, float(step or 1.0)

    def home(self) -> bool | None:
        state = self.text(self._s.car_tracker) if self._s.car_tracker else None
        if state is None:
            return None
        return state.lower() == "home"

    def snapshot(self, now: datetime | None = None) -> EvSnapshot:
        now = now or self._clock.now()
        s = self._s
        lo, hi, _ = self.limit_range()
        limit = self.float(s.charger_max_current)
        return EvSnapshot(
            now=now,
            status=ChargerStatus.from_raw(self.text(s.charger_status)),
            power_w=self.power_w(s.charger_power, 0.0) or 0.0,
            current_a=self.float(s.charger_current, 0.0) or 0.0,
            voltage_v=self.float(s.charger_voltage),
            switch_on=bool(self.bool(s.charger_switch, False)),
            limit_a=int(limit) if limit is not None else None,
            limit_min_a=lo,
            limit_max_a=hi,
            autostart_on=self.bool(s.charger_autostart) if s.charger_autostart else None,
            car_soc_raw=self.float(s.car_soc),
            car_soc_at=self.last_changed(s.car_soc),
            plugged_in=self.bool(s.car_plugged) if s.car_plugged else None,
            home=self.home(),
            flow=self._power_flow.read(now),
            sun_up=self._clock.is_sun_up(now),
            phases=s.phases,
            switch_changed_at=self.last_changed(s.charger_switch),
            limit_changed_at=self.last_changed(s.charger_max_current),
            on_ac_out=s.on_ac_out,
        )

    def car_name(self) -> str:
        """Car name for notifications, from the SoC entity's friendly name ("2019 MX-30 Charge level" -> "2019 MX-30")."""
        name = str(self.attr(self._s.car_soc, "friendly_name", "") or "").strip()
        for suffix in ("charge level", "state of charge", "battery level", "battery", "soc", "charge"):
            if name.lower().endswith(suffix):
                name = name[: -len(suffix)].strip(" -_")
                break
        return name or "Car"
