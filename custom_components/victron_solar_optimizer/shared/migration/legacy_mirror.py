"""Shadow mode: while a module is in dry run, its user controls follow the old YAML helpers."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..services.control_registry import ControlRegistry
from .legacy_helper import LegacyHelper
from .legacy_helper_importer import LegacyHelperImporter

_LOGGER = logging.getLogger(__name__)

Converter = Callable[[Mapping[str, Any]], Mapping[str, Any]]


class LegacyMirror:
    """Shadow mode: while a module is in dry run, its user controls follow the old YAML helpers.

    In shadow mode the YAML is in control and the user changes the YAML helpers (mode, trip,
    targets). Without the mirror the module would keep the values copied once at install and
    decide for a different setup, so the comparison would be meaningless. The module calls
    ``sync()`` once after its controls are restored and again whenever one of ``entity_ids``
    changes. Only user settings are mirrored; values the module computes itself (for example the
    night top-up target) are not. With dry run OFF nothing is mirrored (cutover: the module's
    own controls are authoritative). Read-only towards HA.
    """

    def __init__(self, importer: LegacyHelperImporter, helpers: Sequence[LegacyHelper],
                 convert: Converter, registry: ControlRegistry, active_fn: Callable[[], bool],
                 name: str) -> None:
        self._importer = importer
        self._helpers = tuple(helpers)
        self._convert = convert
        self._registry = registry
        self._active_fn = active_fn
        self._name = name

    @property
    def entity_ids(self) -> list[str]:
        return [h.entity_id for h in self._helpers]

    def sync(self) -> list[str]:
        """Copy the helper values into the controls (dry run only); returns the keys changed."""
        if not self._active_fn():
            return []
        values = self._convert(self._importer.read(self._helpers, log=False))
        changed = [k for k, v in values.items()
                   if k in self._registry.keys() and self._registry.get(k) != v]
        for key in changed:
            self._registry.set(key, values[key])
        if changed:
            _LOGGER.info("%s dry run: controls follow the YAML helpers: %s", self._name,
                         {k: values[k] for k in changed})
        return changed
