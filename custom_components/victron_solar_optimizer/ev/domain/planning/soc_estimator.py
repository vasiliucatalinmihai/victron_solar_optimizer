"""Car SoC estimate: last real reading plus the energy charged since, per % of capacity."""

from __future__ import annotations


class SocEstimator:
    """Car SoC estimate (spec 2.0 ``ev_car_soc_estimate``, quirk 2).

    ``min(last_real_soc + kwh_since_reading / (capacity_kwh / 100), 100)``. Readings <= 0 % and
    non-numbers are not real readings (the Mazda reports 0 % for minutes after a charge stop,
    quirk 1) and must not replace the last real one: use ``is_real_reading``.
    """

    DEFAULT_CAPACITY_KWH = 36.0

    @staticmethod
    def is_real_reading(raw: float | None) -> bool:
        return raw is not None and raw == raw and raw > 0

    def estimate(self, last_real_soc: float | None, kwh_since: float,
                 capacity_kwh: float | None) -> float | None:
        """Estimated SoC in % (unrounded), or None when there was never a real reading."""
        if last_real_soc is None:
            return None
        cap = capacity_kwh if capacity_kwh and capacity_kwh > 0 else self.DEFAULT_CAPACITY_KWH
        return min(last_real_soc + max(kwh_since, 0.0) / (cap / 100), 100.0)
