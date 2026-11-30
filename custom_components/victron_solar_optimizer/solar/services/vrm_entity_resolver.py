"""Maps the VRM forecast sensors of a device to the forecast fields (pure, testable)."""

from __future__ import annotations

from collections.abc import Iterable


class VrmEntityResolver:
    """Maps the VRM forecast sensors of a device to the forecast fields (pure, testable).

    Matching is by the end of the entity id or unique id, longest suffix first, so
    ``..._production_today`` never captures ``..._production_today_remaining``.
    """

    SUFFIXES: dict[str, str] = {
        "pv_today_kwh": "estimated_energy_production_today",
        "pv_remaining_kwh": "estimated_energy_production_today_remaining",
        "pv_next_hour_kwh": "estimated_energy_production_next_hour",
        "pv_tomorrow_kwh": "estimated_energy_production_tomorrow",
        "consumption_today_kwh": "estimated_energy_consumption_today",
        "consumption_tomorrow_kwh": "estimated_energy_consumption_tomorrow",
    }

    def resolve(self, candidates: Iterable[tuple[str, str | None]]) -> dict[str, str]:
        """``candidates``: (entity_id, unique_id) pairs; returns {field: entity_id}."""
        found: dict[str, str] = {}
        ordered = sorted(self.SUFFIXES.items(), key=lambda kv: -len(kv[1]))
        for entity_id, unique_id in candidates:
            if not entity_id.startswith("sensor."):
                continue
            names = [entity_id.lower(), (unique_id or "").lower()]
            for field, suffix in ordered:
                if field in found:
                    continue
                if any(n.endswith(suffix) for n in names):
                    found[field] = entity_id
                    break
        return found
