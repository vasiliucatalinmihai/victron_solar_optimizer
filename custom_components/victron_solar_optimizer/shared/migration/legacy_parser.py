"""How a legacy YAML helper's state string is converted when it is imported."""

from __future__ import annotations

import json
from datetime import datetime, tzinfo
from enum import Enum
from typing import Any


class LegacyParser(Enum):
    """How a legacy YAML helper's state string is converted when it is imported."""

    FLOAT = "float"
    INT = "int"
    JSON_LIST = "json_list"
    DATETIME = "datetime"   # input_datetime "YYYY-MM-DD HH:MM:SS" (naive = local) or ISO with offset
    STATE = "state"         # the raw state string (input_select, input_boolean "on"/"off")

    def parse(self, raw: str, tz: tzinfo | None = None) -> Any:
        """Convert ``raw``; raises ValueError when it does not parse."""
        match self:
            case LegacyParser.FLOAT:
                return float(raw)
            case LegacyParser.INT:
                return int(float(raw))
            case LegacyParser.JSON_LIST:
                value = json.loads(raw)
                if not isinstance(value, list):
                    raise ValueError(f"not a JSON list: {raw!r}")
                return value
            case LegacyParser.DATETIME:
                parsed = datetime.fromisoformat(raw)
                if parsed.tzinfo is None and tz is not None:
                    parsed = parsed.replace(tzinfo=tz)
                return parsed
            case LegacyParser.STATE:
                return raw
        raise ValueError(self)
