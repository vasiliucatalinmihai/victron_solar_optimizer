"""Reads legacy YAML helpers (read-only) into a {field: value} dict for a one-time migration."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import tzinfo
from typing import Any

from ..services.state_reader import StateReader
from .legacy_helper import LegacyHelper

_LOGGER = logging.getLogger(__name__)


class LegacyHelperImporter:
    """Reads legacy YAML helpers (read-only) into a {field: value} dict for a one-time migration.

    Missing, unknown/unavailable and unparsable helpers are skipped (debug-logged). Never writes
    to HA. ``tz`` localises naive input_datetime values (pass the HA default time zone).
    """

    def __init__(self, reader: StateReader, tz: tzinfo | None = None) -> None:
        self._reader = reader
        self._tz = tz

    def read(self, helpers: Sequence[LegacyHelper], log: bool = True) -> dict[str, Any]:
        """``log=False``: repeated reads (shadow mirror) log at debug level only."""
        values: dict[str, Any] = {}
        for helper in helpers:
            raw = self._reader.text(helper.entity_id)
            if raw is None:
                _LOGGER.debug("Legacy helper %s not available, skipped", helper.entity_id)
                continue
            try:
                values[helper.field] = helper.parser.parse(raw, self._tz)
            except (ValueError, TypeError) as err:
                _LOGGER.debug("Legacy helper %s=%r not parsable: %s", helper.entity_id, raw, err)
                continue
            _LOGGER.log(logging.INFO if log else logging.DEBUG, "Imported legacy %s = %r from %s",
                        helper.field, values[helper.field], helper.entity_id)
        return values
