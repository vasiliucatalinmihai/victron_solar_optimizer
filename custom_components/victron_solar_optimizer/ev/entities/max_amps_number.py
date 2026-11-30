"""Maximum charging current; its range comes from the charger's current-limit number."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo

from ...shared.entities.setting_number import SettingNumber
from ...shared.services.control_registry import ControlRegistry
from .ev_specs import EvSpecs


class MaxAmpsNumber(SettingNumber):
    """Maximum charging current (default 25 A); range = the charger number's min / max (6-32 A fallback)."""

    SPEC = EvSpecs.MAX_AMPS

    def __init__(self, entry_id: str, device_info: DeviceInfo, registry: ControlRegistry,
                 min_a: float | None = None, max_a: float | None = None) -> None:
        super().__init__(entry_id, device_info, self.SPEC.with_range(min_a, max_a), registry)
