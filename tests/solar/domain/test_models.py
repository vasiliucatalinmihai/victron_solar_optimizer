"""SolarMemory / DayRecord serialisation, SystemLimits fallbacks, tuning settings."""

from __future__ import annotations

from datetime import date

from custom_components.victron_solar_optimizer.solar.domain.models.day_record import DayRecord
from custom_components.victron_solar_optimizer.solar.domain.models.solar_memory import SolarMemory
from custom_components.victron_solar_optimizer.solar.domain.models.system_limits import SystemLimits
from custom_components.victron_solar_optimizer.solar.domain.solar_tuning import DEFAULT_TUNING
from custom_components.victron_solar_optimizer.solar.solar_tuning import DEFAULT_TUNING as REEXPORTED
from tests.solar.solar_builders import at


class TestSolarMemory:
    def test_round_trip(self) -> None:
        mem = SolarMemory(pv_scale=1.43, consumption_scale=0.8,
                          history=(DayRecord(date(2026, 11, 28), 12.0, 8.8, 14.5, 24.7),),
                          last_full_charge=at(13, 5), balancing_active=True,
                          house_meter={"day": "2026-11-29", "total_kwh": 3.2}, migrated=True)
        assert SolarMemory.from_dict(mem.to_dict()) == mem

    def test_defaults_and_bad_values(self) -> None:
        assert SolarMemory.from_dict(None) == SolarMemory()
        mem = SolarMemory.from_dict({"pv_scale": "x", "history": [{"day": "bad"}, {}],
                                     "last_full_charge": "never"})
        assert mem.pv_scale == 1.0 and mem.last_full_charge is None
        assert len(mem.history) == 1                                     # {} parses as zeros


class TestDayRecord:
    def test_legacy_row(self) -> None:
        r = DayRecord.from_legacy([12.04, 8.8, 14.5, 24.7], date(2026, 11, 1))
        assert r.as_legacy() == [12.04, 8.8, 14.5, 24.7]
        assert DayRecord.rounded(None, 12.04, 8.86, 1.0, 2.0).pv_actual == 12.0

    def test_legacy_row_needs_four(self) -> None:
        import pytest

        with pytest.raises(ValueError):
            DayRecord.from_legacy([1, 2, 3])


class TestLimitsAndTuning:
    def test_fallbacks(self) -> None:
        assert SystemLimits.from_values(None, None) == SystemLimits(16.0, 4000.0)
        assert SystemLimits.from_values(15.92, 5000) == SystemLimits(15.92, 5000.0)
        assert SystemLimits.from_values(0, -1, 10, 3000) == SystemLimits(10.0, 3000.0)

    def test_settings_override(self) -> None:
        t = DEFAULT_TUNING.with_settings({"reserve_soc": 25.0, "balance_days": "7"})
        assert (t.reserve_soc, t.balance_days) == (25, 7)
        assert DEFAULT_TUNING.with_settings({}) is DEFAULT_TUNING
        assert DEFAULT_TUNING.with_settings({"reserve_soc": "bad"}).reserve_soc == 20
        assert REEXPORTED is DEFAULT_TUNING
