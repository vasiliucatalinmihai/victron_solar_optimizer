"""Entities the optimizer needs from a Cerbo GX, matched by victron_gx unique_id."""

from __future__ import annotations

from enum import Enum


class CerboDeviceKind(str, Enum):
    """victron_gx sub-device a role lives on (part of the unique_id after the portal id)."""

    SYSTEM = "system_0"
    ESS = "hub4_0"
    BATTERY = "battery_{n}"
    VEBUS = "vebus_{n}"
    SOLARCHARGER = "solarcharger_{n}"


class CerboEntityRole(Enum):
    """One needed entity: (device kind, unique_id suffix, required, many)."""

    # live system values
    GRID_POWER_L1 = (CerboDeviceKind.SYSTEM, "system_grid_power_l1", True, False)
    GRID_POWER_L2 = (CerboDeviceKind.SYSTEM, "system_grid_power_l2", False, False)
    GRID_POWER_L3 = (CerboDeviceKind.SYSTEM, "system_grid_power_l3", False, False)
    CONSUMPTION_L1 = (CerboDeviceKind.SYSTEM, "system_consumption_power_l1", True, False)
    CONSUMPTION_L2 = (CerboDeviceKind.SYSTEM, "system_consumption_power_l2", False, False)
    CONSUMPTION_L3 = (CerboDeviceKind.SYSTEM, "system_consumption_power_l3", False, False)
    PV_POWER = (CerboDeviceKind.SYSTEM, "system_dc_pv_power", True, False)
    BATTERY_SOC = (CerboDeviceKind.SYSTEM, "system_dc_battery_soc", True, False)
    BATTERY_POWER = (CerboDeviceKind.SYSTEM, "system_dc_battery_power", True, False)
    BATTERY_VOLTAGE = (CerboDeviceKind.SYSTEM, "system_dc_battery_voltage", False, False)
    # ESS controls the optimizer writes
    AC_POWER_SETPOINT = (CerboDeviceKind.SYSTEM, "system_ac_power_set_point", True, False)
    ESS_MIN_SOC = (CerboDeviceKind.SYSTEM, "system_ess_min_soc_limit", True, False)
    # ESS limits (read)
    ESS_MAX_INVERTER_POWER = (CerboDeviceKind.SYSTEM, "system_ess_max_inverter_power_limit", False, False)
    ESS_MAX_FEED_IN_POWER = (CerboDeviceKind.SYSTEM, "system_ess_max_feed_in_power", False, False)
    ESS_MODE = (CerboDeviceKind.SYSTEM, "system_ess_batterylife_state", False, False)
    # battery (BMS)
    BATTERY_INSTALLED_AH = (CerboDeviceKind.BATTERY, "battery_installed_capacity", True, False)
    BATTERY_SOH = (CerboDeviceKind.BATTERY, "battery_soh", False, False)
    BATTERY_MAX_CHARGE_VOLTAGE = (CerboDeviceKind.BATTERY, "battery_max_charge_voltage", False, False)
    BATTERY_TEMPERATURE = (CerboDeviceKind.BATTERY, "battery_temperature", False, False)
    # inverter / charger
    VEBUS_INPUT_CURRENT_LIMIT = (CerboDeviceKind.VEBUS, "vebus_inverter_current_limit", False, False)
    VEBUS_STATE = (CerboDeviceKind.VEBUS, "vebus_inverter_state", False, False)
    # MPPTs (one per solar charger)
    MPPT_YIELD_TODAY = (CerboDeviceKind.SOLARCHARGER, "solarcharger_yield_today", True, True)
    MPPT_YIELD_YESTERDAY = (CerboDeviceKind.SOLARCHARGER, "solarcharger_yield_yesterday", False, True)
    MPPT_MAX_POWER_TODAY = (CerboDeviceKind.SOLARCHARGER, "solarcharger_max_power_today", False, True)

    @property
    def device_kind(self) -> CerboDeviceKind:
        return self.value[0]

    @property
    def suffix(self) -> str:
        return self.value[1]

    @property
    def required(self) -> bool:
        return self.value[2]

    @property
    def many(self) -> bool:
        return self.value[3]
