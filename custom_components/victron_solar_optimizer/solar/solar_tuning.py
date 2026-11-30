"""Solar tuning constants: see ``solar/domain/solar_tuning.py`` (the definition lives in the pure domain package).

Every constant from docs/spec.md ("Shared constants", "Hardcoded constants") is a documented field of
``SolarTuning``; ``DEFAULT_TUNING`` holds the YAML values. Import from here outside ``solar/domain``.
"""

from __future__ import annotations

from .domain.solar_tuning import DEFAULT_TUNING, SolarTuning

__all__ = ["DEFAULT_TUNING", "SolarTuning"]
