"""One day of the weather forecast (date and condition), as used by the evening advice."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class DailyWeather:
    """One day of the weather forecast: local date and HA condition (e.g. 'sunny', 'rainy')."""

    day: date
    condition: str
