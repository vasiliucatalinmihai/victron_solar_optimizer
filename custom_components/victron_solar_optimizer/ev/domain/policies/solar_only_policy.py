"""Charges only from solar surplus (but a due trip still grid-charges, YAML parity)."""

from __future__ import annotations

from ..models.charge_mode import ChargeMode
from ..models.policy_input import PolicyInput
from .base_policy import ChargePolicy


class SolarOnlyPolicy(ChargePolicy):
    """Charges only from solar surplus.

    The only grid reason is a due trip ("trip at HH:MM"): the YAML did not limit the trip reason
    to Auto (spec 2.1, B16 note) and that is kept, so a trip is ready on time in Solar only too.
    """

    mode = ChargeMode.SOLAR_ONLY

    def _grid_reason(self, inp: PolicyInput) -> str | None:
        return self._trip_reason(inp)

    def _solar_ok(self, inp: PolicyInput) -> bool:
        return inp.snapshot.sun_up
