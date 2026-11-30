"""The ONLY write gateway to the charger: set current, switch on/off, plug & charge."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime
from typing import TYPE_CHECKING

from ..domain.models.charger_command import ChargerCommand
from ..domain.models.command_kind import CommandKind
from ..domain.rules.start_retry_guard import StartRetryGuard
from ..domain.tuning import DEFAULT_TUNING, EvTuning
from .apply_result import ApplyResult
from .ev_settings import EvSettings

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


class ChargerService:
    """The ONLY write gateway to the charger (number.set_value, switch.turn_on / turn_off).

    - Dry run: never calls a service; every command is returned in ``would_write`` and logged
      (fixes the partial dry run, B10 EV part).
    - Set current, then wait 2 s, then switch on (the wallbox needs the limit first).
    - Bounded start retries (B11 fix) through ``StartRetryGuard``: each real switch-on counts as
      an attempt; after 3 attempts without the switch reporting on, further switch-ons are
      skipped and the guard latches a fault (the controller sends ``charger_fault`` once).
    - A failing service call is logged and reported in ``errors``; the other commands still run.
    """

    def __init__(self, hass: HomeAssistant, settings: EvSettings, guard: StartRetryGuard | None = None,
                 tuning: EvTuning = DEFAULT_TUNING,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        self._hass = hass
        self._s = settings
        self._t = tuning
        self.guard = guard or StartRetryGuard(tuning)
        self._sleep = sleep
        self.last_written: list[str] = []
        self.last_written_at: datetime | None = None

    async def async_apply(self, cmds: Sequence[ChargerCommand], dry_run: bool,
                          now: datetime) -> ApplyResult:
        result = ApplyResult()
        previous: ChargerCommand | None = None
        for cmd in cmds:
            text = cmd.describe()
            entity, domain, service, data = self._call_for(cmd)
            if entity is None:
                result.skipped.append(f"{text} (entity not configured)")
                continue
            if cmd.kind is CommandKind.SWITCH and cmd.value and not dry_run and not self.guard.allow(now):
                why = ("charger fault: start retries exhausted" if self.guard.faulted
                       else "waiting for the charger to react to the last start")
                result.skipped.append(f"{text} ({why})")
                continue
            if dry_run:
                result.would_write.append(text)
                _LOGGER.info("EV dry run: would write %s", text)
                previous = cmd
                continue
            if (cmd.kind is CommandKind.SWITCH and cmd.value and previous is not None
                    and previous.kind is CommandKind.SET_CURRENT):
                await self._sleep(self._t.set_current_delay.total_seconds())
            try:
                await self._hass.services.async_call(domain, service, data, blocking=True)
                result.written.append(text)
                _LOGGER.info("EV charger: %s", text)
            except Exception as err:  # noqa: BLE001 - report and continue
                result.errors.append(f"{text}: {err}")
                _LOGGER.warning("EV charger write %s failed: %s", text, err)
            if cmd.kind is CommandKind.SWITCH and cmd.value:
                self.guard.record_attempt(now)
            previous = cmd
        if result.written:
            self.last_written = list(result.written)
            self.last_written_at = now
        return result

    def _call_for(self, cmd: ChargerCommand) -> tuple[str | None, str, str, dict[str, object]]:
        if cmd.kind is CommandKind.SET_CURRENT:
            e = self._s.charger_max_current
            return e, "number", "set_value", {"entity_id": e, "value": int(cmd.value or 0)}
        e = self._s.charger_switch if cmd.kind is CommandKind.SWITCH else self._s.charger_autostart
        return e, "switch", "turn_on" if cmd.value else "turn_off", {"entity_id": e}
