"""Import and export price per kWh."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Tariff:
    """Import and export price per kWh, in ``currency`` (e.g. RON)."""

    import_per_kwh: float
    export_per_kwh: float
    currency: str

    def spread(self) -> float:
        """Import minus export price per kWh (what a self-used kWh saves compared to exporting it)."""
        return self.import_per_kwh - self.export_per_kwh
