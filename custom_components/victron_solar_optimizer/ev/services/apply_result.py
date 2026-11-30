"""What the charger gateway did with a list of commands."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class ApplyResult:
    """What the charger gateway did: ``written`` (real service calls), ``would_write`` (dry run),
    ``skipped`` (e.g. start suppressed by a latched fault) and ``errors``."""

    written: list[str] = field(default_factory=list)
    would_write: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        return not (self.written or self.would_write or self.skipped or self.errors)
