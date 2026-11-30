"""English notification titles and messages (spec 2.3 texts, car name configurable)."""

from __future__ import annotations

from ..models.charge_mode import ChargeMode

_MODE_LABELS = {
    ChargeMode.AUTO: "Auto",
    ChargeMode.SOLAR_ONLY: "Solar only",
    ChargeMode.SCHEDULED: "Scheduled",
    ChargeMode.NOW_GRID: "Now - grid + solar",
    ChargeMode.NOW_BATTERY: "Now - grid + solar + battery",
    ChargeMode.OFF: "Off",
}


class NotificationTexts:
    """English notification titles and messages (spec 2.3; ``car`` replaces "MX-30").

    Every method returns ``(title, message)``. ``kpp`` = kWh per % of car SoC (capacity / 100).
    """

    def __init__(self, car: str = "MX-30", kpp: float = 0.36) -> None:
        self.car = car
        self.kpp = kpp if kpp > 0 else 0.36

    def _soc_after(self, soc: int, kwh: float, target: float) -> int:
        return int(min(soc + kwh / self.kpp, target))

    def plug_sun(self, soc: int, today_kwh: float, target: float) -> tuple[str, str]:
        return (f"☀️ Plug in the {self.car}",
                f"About {int(round(today_kwh))} kWh of solar for the car until sunset. "
                f"Car {soc} % → about {self._soc_after(soc, today_kwh, target)} %.")

    def evening_top_up(self, soc: int, days_left: float, sun_day: str, connected: bool,
                       grid_target: int, grid_kwh: float) -> tuple[str, str]:
        plug = "Plugged in: it" if connected else "Plug in tonight: it"
        return (f"🔌 {self.car} needs a top-up tonight",
                f"Car {soc} %, about {days_left:.1f} days of driving left, next good sun {sun_day}. "
                f"{plug} charges from the grid after 21:00 up to {grid_target} % (~{grid_kwh} kWh); "
                f"the sun does the rest.")

    def evening_low(self, soc: int, days_left: float, sun_day: str,
                    mode: ChargeMode) -> tuple[str, str]:
        return (f"🔋 {self.car} running low",
                f"Car {soc} %, about {days_left:.1f} days left and no good sun until {sun_day}. "
                f"EV optimizer mode is {_MODE_LABELS[mode]}, so it won't use the grid: "
                f"switch to Auto or Now to top up tonight.")

    def evening_sunny(self, soc: int, tomorrow_kwh: float | None) -> tuple[str, str]:
        lead = (f"About {int(round(tomorrow_kwh))} kWh of solar for the car tomorrow."
                if tomorrow_kwh is not None else "Sunny weather forecast for tomorrow.")
        return ("☀️ Sunny tomorrow",
                f"{lead} Car {soc} %: no need to plug in tonight, plug in when you're home around midday.")

    def plugged(self, soc: int, sun_up: bool, today_kwh: float, tomorrow_kwh: float | None,
                days_left: float, target: float, min_kwh: float = 2.0) -> tuple[str, str]:
        title = f"🔌 {self.car} plugged in"
        if sun_up and today_kwh >= min_kwh:
            return (title, f"Charging on solar: about {int(round(today_kwh))} kWh for the car today, "
                           f"car {soc} % → about {self._soc_after(soc, today_kwh, target)} %.")
        tomorrow = (f": tomorrow about {int(round(tomorrow_kwh))} kWh for the car"
                    if tomorrow_kwh is not None and tomorrow_kwh >= min_kwh else ", little sun tomorrow")
        return (title, f"Waiting for sun{tomorrow}. About {days_left:.1f} days of driving left. "
                       f"Set EV optimizer mode to Now to charge right away.")

    def session_summary(self, soc: int, total_kwh: float, solar_pct: int) -> tuple[str, str]:
        return (f"✅ {self.car} charging done",
                f"Car about {soc} % · {total_kwh:.1f} kWh · {solar_pct} % from solar.")

    def full_idle(self, soc: int, target: float) -> tuple[str, str]:
        return (f"🔋 {self.car} at {soc} %",
                f"The car has been at {soc} % for 2 hours. That's fine right before a trip; "
                f"for everyday use {int(target)} % is easier on the battery.")

    def charger_fault(self, attempts: int) -> tuple[str, str]:
        return (f"⚠️ {self.car} charger did not start",
                f"The charger did not start after {attempts} attempts. EV optimizer stops retrying "
                f"for 30 minutes; check the cable, the car and the charger.")
