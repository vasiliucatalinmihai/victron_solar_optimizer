"""The live and averaged signals the planner uses (replace the YAML statistics sensors)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SignalMeans:
    """PV 15/60-min means, house-without-EV now and its 60-min mean, W (None = no samples yet)."""

    pv_mean15_w: float | None = None
    pv_mean60_w: float | None = None
    house_no_ev_w: float | None = None
    house_no_ev_mean60_w: float | None = None
