"""Tariff spread and TariffProvider (entity price wins, fixed fallback)."""

from __future__ import annotations

import pytest

from custom_components.victron_solar_optimizer.const import (
    CONF_EXPORT_PRICE,
    CONF_EXPORT_PRICE_ENTITY,
    CONF_IMPORT_PRICE,
    CONF_IMPORT_PRICE_ENTITY,
)
from custom_components.victron_solar_optimizer.shared.models.tariff import Tariff
from custom_components.victron_solar_optimizer.shared.services.state_reader import StateReader
from custom_components.victron_solar_optimizer.shared.services.tariff_provider import TariffProvider
from tests.fakes.fake_hass import FakeHass


class DictSettings:
    def __init__(self, values: dict) -> None:
        self._values = values

    def get(self, key: str, default: object = None) -> object:
        return self._values.get(key, default)


class TestTariff:
    def test_spread(self) -> None:
        assert Tariff(1.2, 0.4, "RON").spread() == pytest.approx(0.8)

    def test_equality_and_frozen(self) -> None:
        assert Tariff(1, 0.5, "RON") == Tariff(1, 0.5, "RON")


class TestTariffProvider:
    def test_fixed_prices(self) -> None:
        hass = FakeHass()
        p = TariffProvider(StateReader(hass), DictSettings({CONF_IMPORT_PRICE: 1.3, CONF_EXPORT_PRICE: 0.5}), "RON")
        assert p.current() == Tariff(1.3, 0.5, "RON")

    def test_entity_wins_when_available(self) -> None:
        hass = FakeHass()
        hass.states.set("sensor.import", "1.75")
        hass.states.set("sensor.export", "unavailable")
        settings = DictSettings({CONF_IMPORT_PRICE: 1.3, CONF_EXPORT_PRICE: 0.5,
                                 CONF_IMPORT_PRICE_ENTITY: "sensor.import",
                                 CONF_EXPORT_PRICE_ENTITY: "sensor.export"})
        t = TariffProvider(StateReader(hass), settings, "RON").current()
        assert t.import_per_kwh == 1.75 and t.export_per_kwh == 0.5

    def test_missing_settings_default_zero(self) -> None:
        assert TariffProvider(StateReader(FakeHass()), DictSettings({}), "EUR").current() == Tariff(0, 0, "EUR")
