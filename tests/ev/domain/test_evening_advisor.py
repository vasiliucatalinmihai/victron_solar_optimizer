"""EveningAdvisor (spec 2.3 evening branch, B14 fix) and the notification texts."""

from __future__ import annotations

from datetime import datetime, timedelta

from custom_components.victron_solar_optimizer.ev.domain.models.charge_mode import ChargeMode as M
from custom_components.victron_solar_optimizer.ev.domain.models.daily_weather import DailyWeather
from custom_components.victron_solar_optimizer.ev.domain.notifications.notification_texts import NotificationTexts
from custom_components.victron_solar_optimizer.ev.domain.planning.evening_advice import AdviceKind
from custom_components.victron_solar_optimizer.ev.domain.planning.evening_advisor import EveningAdvisor
from tests.ev.ev_builders import TZ

NOW = datetime(2026, 11, 29, 20, 0, tzinfo=TZ)   # a Sunday
A = EveningAdvisor(NotificationTexts("MX-30", 0.36))


def wx(*conds: str) -> list[DailyWeather]:
    return [DailyWeather(NOW.date() + timedelta(days=i), c) for i, c in enumerate(conds)]


def advise(soc: float = 40, daily: float = 17, mode: M = M.AUTO, connected: bool = False,
           tomorrow: float | None = 1.0, weather: list[DailyWeather] | None = None):  # noqa: ANN201
    return A.advise(NOW, soc, daily, 25, 80, mode, connected, tomorrow, weather, 36.0)


class TestDaysToSun:
    def test_good_tomorrow_kwh(self) -> None:
        assert A.days_to_sun(NOW, 5.0, None) == 1

    def test_weather_from_day_2_when_kwh_known(self) -> None:
        assert A.days_to_sun(NOW, 1.0, wx("rainy", "sunny", "rainy", "partlycloudy")) == 3
        assert A.days_to_sun(NOW, 1.0, wx("rainy", "rainy", "sunny")) == 2

    def test_b14_weather_tomorrow_when_no_kwh(self) -> None:
        assert A.days_to_sun(NOW, None, wx("rainy", "sunny")) == 1

    def test_default_7(self) -> None:
        assert A.days_to_sun(NOW, 1.0, wx("rainy", "cloudy", "rainy")) == 7
        assert A.days_to_sun(NOW, None, None) == 7

    def test_sun_day_names(self) -> None:
        assert A.sun_day(NOW, 1) == "tomorrow"
        assert A.sun_day(NOW, 2) == "Tuesday"
        assert A.sun_day(NOW, 7) == "in a week or more"


class TestAdvice:
    def test_top_up_in_auto(self) -> None:
        a = advise(soc=40, tomorrow=1.0, weather=wx("rainy", "rainy", "rainy", "sunny"))
        # d = 3: soc_at_sun = 40 - 17*2.5 = -2.5 < 25 ; target = ceil(max(25+17*2.5+5, 45)) = 73
        assert (a.kind, a.grid_tonight, a.grid_target, a.days_to_sun) == (AdviceKind.TOP_UP, True, 73, 3)
        assert a.title == "🔌 MX-30 needs a top-up tonight"
        assert a.message == ("Car 40 %, about 0.9 days of driving left, next good sun Wednesday. "
                             "Plug in tonight: it charges from the grid after 21:00 up to 73 % "
                             "(~11.9 kWh); the sun does the rest.")

    def test_top_up_capped_at_target_and_plugged_text(self) -> None:
        a = advise(soc=30, daily=30, connected=True, tomorrow=0.0)
        assert a.grid_target == 80 and "Plugged in: it" in a.message

    def test_now_mode_also_tops_up(self) -> None:
        assert advise(mode=M.NOW_GRID, tomorrow=0.0).kind is AdviceKind.TOP_UP

    def test_solar_only_warns_and_leaves_switch_b13(self) -> None:
        a = advise(mode=M.SOLAR_ONLY, tomorrow=0.0)
        assert (a.kind, a.grid_tonight, a.grid_target) == (AdviceKind.LOW_NO_GRID, None, None)
        assert a.title == "🔋 MX-30 running low"
        assert "EV optimizer mode is Solar only, so it won't use the grid" in a.message

    def test_sunny_tomorrow(self) -> None:
        a = advise(soc=60, tomorrow=8.4)
        assert (a.kind, a.grid_tonight) == (AdviceKind.SUNNY_TOMORROW, False)
        assert a.message.startswith("About 8 kWh of solar for the car tomorrow. Car 60 %")

    def test_sunny_tomorrow_from_weather_b14(self) -> None:
        a = advise(soc=60, tomorrow=None, weather=wx("rainy", "sunny"))
        assert a.kind is AdviceKind.SUNNY_TOMORROW and a.message.startswith("Sunny weather forecast")

    def test_sunny_but_plugged_or_high_soc_clears(self) -> None:
        assert advise(soc=60, tomorrow=8.0, connected=True).kind is AdviceKind.NONE
        a = advise(soc=70, tomorrow=8.0)
        assert (a.kind, a.grid_tonight, a.title) == (AdviceKind.NONE, False, "")


class TestTexts:
    t = NotificationTexts("MX-30", 0.36)

    def test_plug_sun(self) -> None:
        assert self.t.plug_sun(50, 7.2, 80) == (
            "☀️ Plug in the MX-30",
            "About 7 kWh of solar for the car until sunset. Car 50 % → about 70 %.")

    def test_plugged_variants(self) -> None:
        _, sunny = self.t.plugged(50, True, 3.6, None, 2.0, 80)
        assert sunny == "Charging on solar: about 4 kWh for the car today, car 50 % → about 60 %."
        _, wait = self.t.plugged(50, False, 0.0, 5.0, 2.0, 80)
        assert wait.startswith("Waiting for sun: tomorrow about 5 kWh for the car. About 2.0 days")
        _, little = self.t.plugged(50, False, 0.0, None, 2.0, 80)
        assert little.startswith("Waiting for sun, little sun tomorrow.")

    def test_summary_and_full_idle(self) -> None:
        assert self.t.session_summary(80, 12.34, 75)[1] == "Car about 80 % · 12.3 kWh · 75 % from solar."
        assert self.t.full_idle(96, 80)[0] == "🔋 MX-30 at 96 %"


class TestPartialSunSmoothing:
    """30 Nov: 4.47 kWh tomorrow (just under 5) gave a 90 % target where the YAML's 6.0 gave 42 %."""

    RAIN = wx("rainy", "rainy", "rainy", "rainy", "rainy", "rainy", "rainy")

    def target(self, tomorrow: float) -> int | None:
        a = A.advise(NOW, 21, 23.7, 25, 90, M.AUTO, True, tomorrow, self.RAIN, 36.0)
        return a.grid_target

    def test_good_day_unchanged(self) -> None:
        assert self.target(5.0) == 42 == self.target(8.0)       # ceil(25 + 23.7*0.5 + 5)

    def test_bad_day_unchanged(self) -> None:
        assert self.target(2.5) == 90 == self.target(0.0)       # min(ceil(25 + 23.7*2.5 + 5), 90)

    def test_partial_day_in_between_and_monotonic(self) -> None:
        values = [self.target(k) for k in (2.5, 3.0, 3.5, 4.0, 4.47, 4.9, 5.0)]
        assert values == sorted(values, reverse=True)
        # w = (4.47 - 2.5) / 2.5 = 0.788; d = 0.788 + 0.212 * 3 = 1.424
        assert self.target(4.47) == 52                          # ceil(25 + 23.7*0.924 + 5)

    def test_weight(self) -> None:
        assert (A.tomorrow_weight(None), A.tomorrow_weight(2.0), A.tomorrow_weight(3.75),
                A.tomorrow_weight(6.0)) == (0.0, 0.0, 0.5, 1.0)

    def test_need_grid_uses_uncapped_days_without_partial_sun(self) -> None:
        # d = 7 (no sun in the forecast): soc_at_sun = 60 - 10*6.5 = -5 < 25 -> top-up, as in the YAML
        a = A.advise(NOW, 60, 10, 25, 80, M.AUTO, False, 0.0, self.RAIN, 36.0)
        assert a.kind is AdviceKind.TOP_UP
