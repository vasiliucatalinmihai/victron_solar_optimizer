"""Diagnostic: the 7-day PV forecast scale (consumption scale and history as attributes)."""

from __future__ import annotations

from homeassistant.const import EntityCategory

from ...shared.entities.status_sensor_base import StatusSensorBase


class ForecastCalibrationSensor(StatusSensorBase):
    """Diagnostic: state = 7-day PV scale; attributes consumption_scale, history."""

    KEY = "forecast_calibration"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:tune-variant"
