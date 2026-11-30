"""One legacy YAML helper (input_*) to import once into module memory or a control."""

from __future__ import annotations

from dataclasses import dataclass

from .legacy_parser import LegacyParser


@dataclass(frozen=True, slots=True)
class LegacyHelper:
    """One legacy YAML helper (input_*) to import once: entity id, target field name, parser."""

    entity_id: str
    field: str
    parser: LegacyParser
