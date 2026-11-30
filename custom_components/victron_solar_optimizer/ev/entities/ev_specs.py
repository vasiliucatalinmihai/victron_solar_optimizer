"""Specs (key, default, range) of every EV user control; pure, shared by entities and controllers."""

from __future__ import annotations

from ...shared.entities.setting_spec import DateTimeSpec, NumberSpec, SelectSpec, ToggleSpec
from ..domain.models.charge_mode import ChargeMode


class EvSpecs:
    """Specs of every EV user control. Keys are the translation keys and unique-id suffixes.

    Ranges follow the YAML helpers (target 50-100 step 5, min 10-50 step 5, amps 6-32, interval
    1-15 min). ``MAX_AMPS`` gets its runtime range from the charger number (``with_range``).
    """

    CHARGE_MODE = SelectSpec("charge_mode", tuple(m.value for m in ChargeMode), ChargeMode.AUTO.value,
                             icon="mdi:ev-station")
    TARGET_SOC = NumberSpec("target_soc", 80, 50, 100, 5, "%", mode="slider", icon="mdi:battery-charging-80")
    MIN_SOC = NumberSpec("min_soc", 25, 10, 50, 5, "%", mode="slider", icon="mdi:battery-low")
    MAX_AMPS = NumberSpec("max_amps", 25, 6, 32, 1, "A", device_class="current", icon="mdi:current-ac")
    GRID_TARGET_SOC = NumberSpec("grid_target_soc", 80, 0, 100, 1, "%", icon="mdi:transmission-tower")
    CHANGE_INTERVAL = NumberSpec("current_change_interval", 3, 1, 15, 1, "min",
                                 entity_category="config", icon="mdi:timer-cog-outline")
    TRIP_MODE = ToggleSpec("trip_mode", False, icon="mdi:road-variant")
    GRID_CHARGE_TONIGHT = ToggleSpec("grid_charge_tonight", False, icon="mdi:weather-night")
    DRY_RUN = ToggleSpec("ev_dry_run", True, entity_category="config", icon="mdi:test-tube")
    TRIP_DEPARTURE = DateTimeSpec("trip_departure", None, icon="mdi:calendar-clock")
    SCHEDULE_TARGET_SOC = NumberSpec("schedule_target_soc", 80, 20, 100, 5, "%", mode="slider",
                                     icon="mdi:battery-clock")
    SCHEDULE_READY_AT = DateTimeSpec("schedule_ready_at", None, icon="mdi:clock-check-outline")

    NUMBERS = (TARGET_SOC, MIN_SOC, MAX_AMPS, GRID_TARGET_SOC, CHANGE_INTERVAL, SCHEDULE_TARGET_SOC)
    DATETIMES = (TRIP_DEPARTURE, SCHEDULE_READY_AT)
    TOGGLES = (TRIP_MODE, GRID_CHARGE_TONIGHT, DRY_RUN)
