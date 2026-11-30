"""Constants for Victron Solar Optimizer (Cerbo GX based, optional EV charger support)."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "victron_solar_optimizer"
NAME: Final = "Victron Solar Optimizer"
VICTRON_GX_DOMAIN: Final = "victron_gx"
VRM_DOMAIN: Final = "victron_remote_monitoring"

# --- config entry data (install facts) ---
CONF_CERBO_DEVICE: Final = "cerbo_device_id"
CONF_SOLAR_ENABLED: Final = "solar_enabled"
CONF_EV_ENABLED: Final = "ev_enabled"

# tariff
CONF_IMPORT_PRICE: Final = "import_price"
CONF_EXPORT_PRICE: Final = "export_price"
CONF_IMPORT_PRICE_ENTITY: Final = "import_price_entity"
CONF_EXPORT_PRICE_ENTITY: Final = "export_price_entity"

# solar
CONF_VRM_DEVICE: Final = "vrm_device_id"
CONF_WEATHER_ENTITY: Final = "weather_entity"
CONF_RESERVE_SOC: Final = "reserve_soc"
CONF_BALANCE_DAYS: Final = "balance_days"
CONF_INVERTER_MAX_W: Final = "inverter_max_w"  # override; default deduced from the MultiPlus model

# EV charger
CONF_CHARGER_POWER: Final = "charger_power_entity"
CONF_CHARGER_CURRENT: Final = "charger_current_entity"
CONF_CHARGER_VOLTAGE: Final = "charger_voltage_entity"
CONF_CHARGER_STATUS: Final = "charger_status_entity"
CONF_CHARGER_SWITCH: Final = "charger_switch_entity"
CONF_CHARGER_MAX_CURRENT: Final = "charger_max_current_entity"
CONF_CHARGER_AUTOSTART: Final = "charger_autostart_entity"
CONF_CHARGER_PHASES: Final = "charger_phases"
CONF_CHARGER_ON_AC_OUT: Final = "charger_on_ac_out"

# EV car
CONF_CAR_SOC: Final = "car_soc_entity"
CONF_CAR_PLUGGED: Final = "car_plugged_entity"
CONF_CAR_TRACKER: Final = "car_tracker_entity"
CONF_CAR_REFRESH: Final = "car_refresh_entity"
CONF_CAR_CAPACITY_KWH: Final = "car_capacity_kwh"

# notifications
CONF_NOTIFY_TARGETS: Final = "notify_targets"
