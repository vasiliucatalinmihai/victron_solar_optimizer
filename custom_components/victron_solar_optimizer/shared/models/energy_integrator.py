"""Integrates power samples into energy with the real time between samples."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

_LOGGER = logging.getLogger(__name__)


class EnergyIntegrator:
    """Integrates power samples (W) into energy (kWh) with the real time between samples.

    Left Riemann sum: the interval [previous sample, this sample] is counted at the previous
    sample's power. Intervals longer than ``max_gap`` (restart, stalled loop) are skipped and
    logged instead of being extrapolated. Negative power is integrated as given; callers clamp or
    threshold (e.g. the EV 50 W floor) before ``add``.
    """

    def __init__(self, max_gap: timedelta = timedelta(seconds=120), name: str = "energy") -> None:
        self._max_gap = max_gap
        self._name = name
        self._total_kwh = 0.0
        self._last_at: datetime | None = None
        self._last_w: float | None = None

    @property
    def total_kwh(self) -> float:
        return self._total_kwh

    @property
    def last_at(self) -> datetime | None:
        return self._last_at

    @property
    def last_w(self) -> float | None:
        return self._last_w

    def add(self, at: datetime, power_w: float) -> float:
        """Add a power sample at ``at``; returns the kWh added by this step."""
        if self._last_at is not None and at < self._last_at:
            return 0.0  # out of order: ignore
        added = self._integrate_to(at)
        self._last_at = at
        self._last_w = power_w
        return added

    def reset(self, at: datetime) -> float:
        """Close the period at ``at`` (e.g. midnight) and start a new one from zero.

        The open interval up to ``at`` is first credited to the old period at the last power.
        Returns the final total of the closed period. The last power keeps holding into the new period.
        """
        if self._last_at is not None and at >= self._last_at:
            self._integrate_to(at)
            self._last_at = at
        closed = self._total_kwh
        self._total_kwh = 0.0
        if self._last_at is None:
            self._last_at = at
        return closed

    def restore(self, total_kwh: float, last_at: datetime | None, last_w: float | None) -> None:
        """Restore persisted state (after a restart; a long gap to the next sample is skipped)."""
        self._total_kwh = total_kwh
        self._last_at = last_at
        self._last_w = last_w

    def to_dict(self) -> dict[str, Any]:
        """JSON-friendly state (datetime as ISO string)."""
        return {
            "total_kwh": self._total_kwh,
            "last_at": self._last_at.isoformat() if self._last_at else None,
            "last_w": self._last_w,
        }

    def restore_from_dict(self, data: dict[str, Any]) -> None:
        """Inverse of ``to_dict``; missing keys are treated as empty."""
        last_at = data.get("last_at")
        self.restore(
            float(data.get("total_kwh") or 0.0),
            datetime.fromisoformat(last_at) if last_at else None,
            float(data["last_w"]) if data.get("last_w") is not None else None,
        )

    def _integrate_to(self, at: datetime) -> float:
        if self._last_at is None or self._last_w is None:
            return 0.0
        dt = at - self._last_at
        if dt > self._max_gap:
            _LOGGER.debug("%s: skipped %.0f s gap (> %.0f s)", self._name, dt.total_seconds(),
                          self._max_gap.total_seconds())
            return 0.0
        kwh = self._last_w * dt.total_seconds() / 3_600_000
        self._total_kwh += kwh
        return kwh
