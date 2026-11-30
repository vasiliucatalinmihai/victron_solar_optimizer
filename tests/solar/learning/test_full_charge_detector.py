"""FullChargeDetector: crossing 98.8 % for 30 min, or >= 99 % stable 30 min and >= 2 h since last."""

from __future__ import annotations

from datetime import timedelta

from custom_components.victron_solar_optimizer.solar.domain.learning.full_charge_detector import FullChargeDetector
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING
from tests.solar.solar_builders import at

M = timedelta(minutes=1)


def run(det: FullChargeDetector, start, minutes: int, soc: float, changed=None, last_full=None):  # noqa: ANN001, ANN201
    fired = []
    for i in range(minutes):
        now = start + i * M
        if (hit := det.observe(now, soc, changed or now, last_full)) is not None:
            fired.append(hit)
    return fired


class TestCrossing:
    def test_fires_once_after_30_min_above(self) -> None:
        det = FullChargeDetector(DEFAULT_TUNING)
        det.observe(at(10), 98.0, at(10), None)                      # arms
        fired = run(det, at(10, 1), 45, 98.9)                         # changed=now: stable path off
        assert fired == [at(10, 31)]

    def test_drop_rearms(self) -> None:
        det = FullChargeDetector(DEFAULT_TUNING)
        det.observe(at(10), 98.0, at(10), None)
        run(det, at(10, 1), 31, 99.0)
        det.observe(at(11), 98.5, at(11), None)
        assert run(det, at(11, 1), 31, 99.0) == [at(11, 31)]

    def test_not_armed_after_restart_with_full_battery(self) -> None:
        det = FullChargeDetector(DEFAULT_TUNING)
        assert run(det, at(10), 40, 99.2) == []                      # SoC keeps "changing"

    def test_short_spike_does_not_fire(self) -> None:
        det = FullChargeDetector(DEFAULT_TUNING)
        det.observe(at(10), 98.0, at(10), None)
        run(det, at(10, 1), 20, 99.0)
        assert det.observe(at(10, 21), 98.0, at(10, 21), None) is None
        assert run(det, at(10, 22), 20, 99.0) == []


class TestStable:
    def test_stable_99_for_30_min(self) -> None:
        det = FullChargeDetector(DEFAULT_TUNING)
        assert det.observe(at(12), 99.0, at(11, 31), None) is None   # 29 min
        assert det.observe(at(12, 1), 99.0, at(11, 31), None) == at(12, 1)

    def test_needs_two_hours_since_last_full(self) -> None:
        det = FullChargeDetector(DEFAULT_TUNING)
        assert det.observe(at(12), 99.5, at(10), at(10, 30)) is None
        assert det.observe(at(12, 30), 99.5, at(10), at(10, 30)) == at(12, 30)

    def test_unknown_soc(self) -> None:
        assert FullChargeDetector(DEFAULT_TUNING).observe(at(12), None, None, None) is None
