"""Returns the ChargePolicy for the selected ChargeMode."""

from __future__ import annotations

from ..models.charge_mode import ChargeMode
from ..tuning import DEFAULT_TUNING, EvTuning
from .auto_policy import AutoPolicy
from .base_policy import ChargePolicy
from .now_battery_policy import NowBatteryPolicy
from .now_grid_policy import NowGridPolicy
from .off_policy import OffPolicy
from .scheduled_policy import ScheduledPolicy
from .solar_only_policy import SolarOnlyPolicy


class PolicyFactory:
    """Returns the ChargePolicy for the selected ChargeMode (one stateless instance per mode)."""

    _CLASSES: dict[ChargeMode, type[ChargePolicy]] = {
        ChargeMode.AUTO: AutoPolicy,
        ChargeMode.SOLAR_ONLY: SolarOnlyPolicy,
        ChargeMode.SCHEDULED: ScheduledPolicy,
        ChargeMode.NOW_GRID: NowGridPolicy,
        ChargeMode.NOW_BATTERY: NowBatteryPolicy,
        ChargeMode.OFF: OffPolicy,
    }

    def __init__(self, tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._policies = {mode: cls(tuning) for mode, cls in self._CLASSES.items()}

    def for_mode(self, mode: ChargeMode) -> ChargePolicy:
        return self._policies[ChargeMode(mode)]
