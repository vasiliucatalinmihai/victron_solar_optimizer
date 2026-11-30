"""Fails if pure code (solar/domain, ev/domain, shared/contracts, shared/models) imports Home Assistant.

Pure code may import only the standard library, shared/contracts, shared/models, const and its own
module's domain package. Relative imports are resolved against the package root.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[2] / "custom_components" / "victron_solar_optimizer"
PKG_NAME = "custom_components.victron_solar_optimizer"

PURE_DIRS = ("solar/domain", "ev/domain", "shared/contracts", "shared/models")
FORBIDDEN_EXTERNAL = ("homeassistant", "voluptuous")
ALLOWED_INTERNAL = ("shared.contracts", "shared.models", "const")


class ImportResolver:
    """Lists the imports of one file, with relative imports resolved to package-relative names."""

    def __init__(self, file: Path) -> None:
        self._file = file
        self._package = file.relative_to(PKG).parent.parts

    def imports(self) -> list[tuple[str, bool]]:
        """(name, internal) pairs; internal names are relative to the integration package."""
        found: list[tuple[str, bool]] = []
        for node in ast.walk(ast.parse(self._file.read_text())):
            if isinstance(node, ast.ImportFrom):
                if node.level:
                    keep = len(self._package) - node.level + 1
                    if keep < 0:
                        raise AssertionError(f"{self._file}: relative import leaves the package")
                    base = list(self._package[:keep])
                    found.append((".".join(base + ([node.module] if node.module else [])), True))
                else:
                    found.append(self._absolute(node.module or ""))
            elif isinstance(node, ast.Import):
                found.extend(self._absolute(a.name) for a in node.names)
        return found

    @staticmethod
    def _absolute(name: str) -> tuple[str, bool]:
        if name == PKG_NAME or name.startswith(PKG_NAME + "."):
            return name[len(PKG_NAME) + 1:], True
        return name, False


class PurityChecker:
    """Collects the forbidden imports of every file under one pure directory."""

    def __init__(self, rel_dir: str) -> None:
        self._dir = PKG / rel_dir
        self._own = rel_dir.replace("/", ".")

    def violations(self) -> list[str]:
        bad: list[str] = []
        for file in sorted(self._dir.rglob("*.py")):
            for name, internal in ImportResolver(file).imports():
                if not self._allowed(name, internal):
                    bad.append(f"{file.relative_to(PKG)} imports {name}")
        return bad

    def _allowed(self, name: str, internal: bool) -> bool:
        if not internal:
            return not any(name == f or name.startswith(f + ".") for f in FORBIDDEN_EXTERNAL)
        allowed = (*ALLOWED_INTERNAL, self._own)
        return any(name == a or name.startswith(a + ".") for a in allowed)


class TestDomainPurity:
    @pytest.mark.parametrize("rel_dir", PURE_DIRS)
    def test_pure_dir_has_no_ha_imports(self, rel_dir: str) -> None:
        assert PurityChecker(rel_dir).violations() == []

    def test_checker_detects_violation(self, tmp_path: Path) -> None:
        sample = PKG / "shared" / "models" / "tariff.py"
        names = dict(ImportResolver(sample).imports())
        assert "dataclasses" in names
        checker = PurityChecker("shared/models")
        assert not checker._allowed("homeassistant.core", False)
        assert not checker._allowed("shared.services.state_reader", True)
        assert checker._allowed("shared.contracts.ev_demand", True)
