"""Resolved entity ids of one Cerbo GX, per CerboEntityRole."""

from __future__ import annotations

from dataclasses import dataclass, field

from .cerbo_entity_role import CerboEntityRole


@dataclass(frozen=True, slots=True)
class CerboEntityMap:
    """Resolved entity ids of one Cerbo GX, per CerboEntityRole."""

    portal_id: str
    entities: dict[CerboEntityRole, tuple[str, ...]] = field(default_factory=dict)
    vebus_model: str | None = None

    def one(self, role: CerboEntityRole) -> str | None:
        """First entity id for a role, or None."""
        found = self.entities.get(role, ())
        return found[0] if found else None

    def all(self, role: CerboEntityRole) -> tuple[str, ...]:
        """All entity ids for a role (e.g. one per MPPT)."""
        return self.entities.get(role, ())

    def missing_required(self) -> list[CerboEntityRole]:
        """Required roles that were not found (or are disabled)."""
        return [r for r in CerboEntityRole if r.required and not self.entities.get(r)]

    @property
    def phases(self) -> int:
        """1 or 3, from which grid phase sensors exist."""
        return 3 if self.one(CerboEntityRole.GRID_POWER_L3) else 1
