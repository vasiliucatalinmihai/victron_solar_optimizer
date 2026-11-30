"""Install facts deduced from the Cerbo at runtime (battery size, inverter power, grid limit, phases)."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.core import HomeAssistant

from .cerbo_entity_map import CerboEntityMap
from .cerbo_entity_role import CerboEntityRole
from .multiplus_model import MultiplusModel


@dataclass(frozen=True, slots=True)
class SystemCapabilities:
    """Install facts deduced from the Cerbo at runtime (battery size, inverter power, grid limit, phases)."""

    battery_kwh: float | None
    battery_nominal_v: float | None
    inverter_max_w: int | None
    grid_max_w: int | None
    feed_in_max_w: int | None
    phases: int
    mppt_count: int


class SystemCapabilitiesReader:
    """Builds SystemCapabilities from the current Cerbo states (user overrides win)."""

    LFP_CELL_MAX_V = 3.6
    LFP_CELL_NOMINAL_V = 3.2
    GRID_VOLTAGE = 230

    def __init__(self, hass: HomeAssistant, cerbo: CerboEntityMap) -> None:
        self._hass = hass
        self._cerbo = cerbo

    def read(self, inverter_override_w: int | None = None) -> SystemCapabilities:
        """Read the current values."""
        nominal_v = self._nominal_voltage()
        ah = self._number(CerboEntityRole.BATTERY_INSTALLED_AH)
        soh = self._number(CerboEntityRole.BATTERY_SOH) or 100.0
        model = MultiplusModel.parse(self._cerbo.vebus_model)
        ess_limit = self._number(CerboEntityRole.ESS_MAX_INVERTER_POWER)
        inverter_w = inverter_override_w or (
            int(ess_limit) if ess_limit and ess_limit > 0 else (model.continuous_w if model else None)
        )
        input_a = self._number(CerboEntityRole.VEBUS_INPUT_CURRENT_LIMIT)
        feed_in = self._number(CerboEntityRole.ESS_MAX_FEED_IN_POWER)
        return SystemCapabilities(
            battery_kwh=round(ah * nominal_v * soh / 100 / 1000, 2) if ah and nominal_v else None,
            battery_nominal_v=nominal_v,
            inverter_max_w=inverter_w,
            grid_max_w=int(input_a * self.GRID_VOLTAGE * self._cerbo.phases) if input_a else None,
            feed_in_max_w=int(feed_in) if feed_in and feed_in > 0 else None,
            phases=self._cerbo.phases,
            mppt_count=len(self._cerbo.all(CerboEntityRole.MPPT_YIELD_TODAY)),
        )

    def _nominal_voltage(self) -> float | None:
        """LFP: cells = round(max charge V / 3.6); nominal = cells x 3.2 (57.6 V -> 16 cells -> 51.2 V)."""
        max_v = self._number(CerboEntityRole.BATTERY_MAX_CHARGE_VOLTAGE)
        if max_v:
            return round(round(max_v / self.LFP_CELL_MAX_V) * self.LFP_CELL_NOMINAL_V, 1)
        model = MultiplusModel.parse(self._cerbo.vebus_model)
        return float(model.battery_voltage) * 1.0667 if model else None  # 48 -> 51.2

    def _number(self, role: CerboEntityRole) -> float | None:
        entity_id = self._cerbo.one(role)
        state = self._hass.states.get(entity_id) if entity_id else None
        try:
            return float(state.state) if state else None
        except ValueError:
            return None
