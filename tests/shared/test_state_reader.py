"""StateReader typed reads against a fake hass."""

from __future__ import annotations

from datetime import timedelta
from enum import StrEnum

from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from tests.fakes.builders import T0
from tests.fakes.fake_hass import FakeHass


class Color(StrEnum):
    RED = "red"
    BLUE = "blue"


def reader(**states: tuple[str, dict]) -> StateReader:
    hass = FakeHass()
    for eid, (state, attrs) in states.items():
        hass.states.set(eid.replace("__", "."), state, attrs, at=T0)
    return StateReader(hass)


class TestStateReader:
    def test_float_defaults(self) -> None:
        r = reader(sensor__a=("12.5", {}), sensor__b=("unavailable", {}), sensor__c=("abc", {}),
                   sensor__n=("nan", {}))
        assert r.float("sensor.a") == 12.5
        assert r.float("sensor.b", 3.0) == 3.0
        assert r.float("sensor.c") is None
        assert r.float("sensor.n", 1.0) == 1.0
        assert r.float("sensor.missing", 7.0) == 7.0
        assert r.float(None, 2.0) == 2.0

    def test_int_truncates(self) -> None:
        r = reader(sensor__a=("-7.9", {}))
        assert r.int("sensor.a") == -7

    def test_power_and_energy_units(self) -> None:
        r = reader(sensor__kw=("1.5", {"unit_of_measurement": "kW"}),
                   sensor__w=("200", {"unit_of_measurement": "W"}),
                   sensor__wh=("2500", {"unit_of_measurement": "Wh"}),
                   sensor__kwh=("3", {"unit_of_measurement": "kWh"}))
        assert r.power_w("sensor.kw") == 1500
        assert r.power_w("sensor.w") == 200
        assert r.energy_kwh("sensor.wh") == 2.5
        assert r.energy_kwh("sensor.kwh") == 3

    def test_bool(self) -> None:
        r = reader(a__on=("on", {}), a__home=("home", {}), a__off=("off", {}),
                   a__work=("work", {}), a__x=("unknown", {}))
        assert r.bool("a.on") is True and r.bool("a.home") is True
        assert r.bool("a.off") is False and r.bool("a.work") is False
        assert r.bool("a.x") is None and r.bool("a.x", False) is False

    def test_text_enum_attr(self) -> None:
        r = reader(s__c=("BLUE", {"max": 32, "bad": "x"}), s__u=("unknown", {}))
        assert r.text("s.c") == "BLUE" and r.text("s.u", "d") == "d"
        assert r.enum("s.c", Color, Color.RED) is Color.BLUE
        assert r.enum("s.u", Color, Color.RED) is Color.RED
        assert r.attr("s.c", "max") == 32 and r.attr("s.c", "nope", 1) == 1
        assert r.attr_float("s.c", "max") == 32.0 and r.attr_float("s.c", "bad", 0.0) == 0.0

    def test_sum_power(self) -> None:
        r = reader(p__1=("100", {}), p__2=("unavailable", {}), p__3=("0.2", {"unit_of_measurement": "kW"}))
        assert r.sum_power_w(["p.1", "p.2", "p.3"]) == 300
        assert r.sum_power_w(["p.2"]) is None
        assert r.sum_power_w([]) is None

    def test_availability_and_age(self) -> None:
        r = reader(s__a=("1", {}), s__b=("unavailable", {}))
        assert r.is_available("s.a") and not r.is_available("s.b") and not r.is_available("s.zz")
        assert r.age("s.a", T0 + timedelta(seconds=40)) == timedelta(seconds=40)
        assert r.age("s.zz", T0) is None
        assert r.last_changed("s.a") == T0
