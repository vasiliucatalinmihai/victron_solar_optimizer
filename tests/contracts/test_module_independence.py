"""Fails if the solar and EV modules import each other (they may only use shared/)."""

from __future__ import annotations

import ast
from pathlib import Path

PKG = Path(__file__).resolve().parents[2] / "custom_components" / "victron_solar_optimizer"


class ModuleImportScanner:
    """Collects the resolved module paths imported by every file of one module."""

    def __init__(self, module: str) -> None:
        self._root = PKG / module

    def imported_modules(self) -> set[tuple[str, str]]:
        """Return (file, imported module) pairs, relative imports resolved."""
        found: set[tuple[str, str]] = set()
        for file in self._root.rglob("*.py"):
            package = file.relative_to(PKG).parent.parts
            for node in ast.walk(ast.parse(file.read_text())):
                if isinstance(node, ast.ImportFrom):
                    base = list(package[: len(package) - node.level + 1]) if node.level else []
                    target = ".".join(base + ([node.module] if node.module else []))
                    found.add((str(file.relative_to(PKG)), target))
                elif isinstance(node, ast.Import):
                    found.update((str(file.relative_to(PKG)), a.name) for a in node.names)
        return found


class TestModuleIndependence:
    """solar/ and ev/ must never import each other."""

    def _violations(self, module: str, forbidden: str) -> list[str]:
        return [
            f"{file} imports {target}"
            for file, target in ModuleImportScanner(module).imported_modules()
            if target == forbidden
            or target.startswith(forbidden + ".")
            or f"victron_solar_optimizer.{forbidden}" in target
        ]

    def test_solar_does_not_import_ev(self) -> None:
        assert self._violations("solar", "ev") == []

    def test_ev_does_not_import_solar(self) -> None:
        assert self._violations("ev", "solar") == []
