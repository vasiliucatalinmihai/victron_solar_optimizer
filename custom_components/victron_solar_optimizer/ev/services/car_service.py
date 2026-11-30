"""Car cloud adapter: presses the refresh button at most every 15 min."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING

from ...shared.services.state_reader import StateReader
from ..domain.tuning import DEFAULT_TUNING, EvTuning
from .ev_settings import EvSettings

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)


class CarService:
    """Car cloud adapter: presses the refresh button (``button.press``) at most every 15 min.

    The last press is the newer of our own record and the button's state (a button's state is its
    last-pressed time), so presses from the YAML in shadow mode count too. Automatic presses are
    skipped in dry run (``CarController.should_refresh``: the YAML presses meanwhile); the user's
    refresh button (``force``) always presses.
    """

    def __init__(self, hass: HomeAssistant, reader: StateReader, settings: EvSettings,
                 tuning: EvTuning = DEFAULT_TUNING) -> None:
        self._hass = hass
        self._reader = reader
        self._s = settings
        self._t = tuning
        self._last: datetime | None = None

    @property
    def configured(self) -> bool:
        return bool(self._s.car_refresh)

    def restore(self, last: datetime | None) -> None:
        self._last = last

    def last_refresh(self) -> datetime | None:
        raw = self._reader.text(self._s.car_refresh)
        pressed: datetime | None = None
        if raw:
            try:
                pressed = datetime.fromisoformat(raw)
            except ValueError:
                pressed = None
        candidates = [d for d in (pressed, self._last) if d is not None]
        return max(candidates) if candidates else None

    def can_refresh(self, now: datetime) -> bool:
        last = self.last_refresh()
        return self.configured and (last is None or now - last > self._t.refresh_min_interval)

    async def async_refresh(self, now: datetime, force: bool = False) -> bool:
        """Press the refresh button if allowed (``force``: user button, no rate limit); True if pressed."""
        if not self.configured or (not force and not self.can_refresh(now)):
            return False
        try:
            await self._hass.services.async_call("button", "press",
                                                 {"entity_id": self._s.car_refresh}, blocking=True)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Car refresh failed: %s", err)
            return False
        self._last = now
        return True
