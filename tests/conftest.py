"""Shared pytest setup: lets tests import the integration's pure code without Home Assistant.

The package root ``custom_components/victron_solar_optimizer/__init__.py`` imports HA (via app.py).
Registering stub package modules (with ``__path__``) before any test import means Python resolves
``custom_components.victron_solar_optimizer.<sub>`` from the directory without ever executing that
``__init__.py``. Only modules that do not import ``homeassistant`` can be imported in these tests.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CUSTOM_COMPONENTS = ROOT / "custom_components"
PKG = CUSTOM_COMPONENTS / "victron_solar_optimizer"


class PackageStubber:
    """Registers empty package modules so their real ``__init__.py`` is never executed."""

    def __init__(self, root: Path) -> None:
        self._root = root

    def install(self) -> None:
        if str(self._root) not in sys.path:
            sys.path.insert(0, str(self._root))
        self._stub("custom_components", CUSTOM_COMPONENTS)
        self._stub("custom_components.victron_solar_optimizer", PKG)

    @staticmethod
    def _stub(name: str, path: Path) -> None:
        if name in sys.modules:
            return
        module = types.ModuleType(name)
        module.__path__ = [str(path)]  # type: ignore[attr-defined]
        module.__package__ = name
        sys.modules[name] = module


PackageStubber(ROOT).install()
