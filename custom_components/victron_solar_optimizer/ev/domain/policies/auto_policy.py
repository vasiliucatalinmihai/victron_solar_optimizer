"""Solar surplus by day, grid only when needed (trip, night top-up)."""

from __future__ import annotations

from ..models.charge_mode import ChargeMode
from ..models.policy_input import PolicyInput
from .base_policy import ChargePolicy


class AutoPolicy(ChargePolicy):
    """Solar surplus by day, grid only when needed.

    Grid reasons, first match: trip start reached ("trip at HH:MM"); night 21:00-07:00 with
    ``grid_charge_tonight`` on and soc_est < ``grid_target_soc`` ("night top-up to N %").
    Solar while the sun is up.
    """

    mode = ChargeMode.AUTO

    def _grid_reason(self, inp: PolicyInput) -> str | None:
        trip = self._trip_reason(inp)
        if trip:
            return trip
        c = inp.controls
        if c.grid_charge_tonight and self._is_night(inp) and inp.soc < c.grid_target_soc:
            return f"night top-up to {int(c.grid_target_soc)} %"
        return None

    def _solar_ok(self, inp: PolicyInput) -> bool:
        return inp.snapshot.sun_up

    def _is_night(self, inp: PolicyInput) -> bool:
        t = inp.now.timetz().replace(tzinfo=None)
        return t >= self._t.night_start or t < self._t.night_end
