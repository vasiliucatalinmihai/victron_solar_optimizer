"""Config and options flow: Cerbo GX, modules, tariff, solar settings, EV charger + car, notifications."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback

from .const import CONF_CERBO_DEVICE, CONF_INVERTER_MAX_W, DOMAIN, NAME
from .ev.config.car_step_schema import CarStepSchema
from .ev.config.charger_step_schema import ChargerStepSchema
from .shared.config.cerbo_step_schema import CerboStepSchema
from .shared.config.flow_steps import FlowSteps
from .shared.config.modules_step_schema import ModulesStepSchema
from .shared.config.notify_step_schema import NotifyStepSchema
from .shared.config.step_schema import StepSchema
from .shared.config.tariff_step_schema import TariffStepSchema
from .shared.victron.cerbo_discovery import CerboDiscovery
from .shared.victron.system_capabilities import SystemCapabilities, SystemCapabilitiesReader
from .solar.config.solar_step_schema import SolarStepSchema


class StepCatalog:
    """Creates the StepSchema for a step id and the text shown above it."""

    def __init__(self, hass: HomeAssistant, values: dict[str, Any]) -> None:
        self._hass = hass
        self._values = values

    def schema(self, step_id: str) -> StepSchema:
        """StepSchema for a step id."""
        match step_id:
            case "user":
                return CerboStepSchema()
            case "modules" | "init":
                return ModulesStepSchema()
            case "tariff":
                return TariffStepSchema(self._hass.config.currency)
            case "solar":
                return SolarStepSchema(self.capabilities().inverter_max_w)
            case "ev_charger":
                return ChargerStepSchema()
            case "ev_car":
                return CarStepSchema()
            case "notify":
                return NotifyStepSchema(sorted(self._hass.services.async_services().get("notify", {})))
        raise ValueError(step_id)

    def capabilities(self) -> SystemCapabilities:
        """Install facts read from the selected Cerbo."""
        cerbo = CerboDiscovery(self._hass).resolve(self._values[CONF_CERBO_DEVICE])
        return SystemCapabilitiesReader(self._hass, cerbo).read()

    def placeholders(self, step_id: str) -> dict[str, str]:
        """Values shown in the step description (what was deduced from the Cerbo)."""
        if step_id not in ("modules", "init", "solar") or CONF_CERBO_DEVICE not in self._values:
            return {}
        caps = self.capabilities()
        return {
            "battery_kwh": f"{caps.battery_kwh}" if caps.battery_kwh else "?",
            "inverter_w": f"{caps.inverter_max_w}" if caps.inverter_max_w else "?",
            "grid_w": f"{caps.grid_max_w}" if caps.grid_max_w else "?",
            "phases": str(caps.phases),
            "mppts": str(caps.mppt_count),
        }


class CerboValidator:
    """Checks that the chosen GX device has every required entity."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._discovery = CerboDiscovery(hass)

    def errors(self, device_id: str) -> tuple[dict[str, str], dict[str, str]]:
        """(errors, placeholders) for the Cerbo form."""
        try:
            missing = self._discovery.resolve(device_id).missing_required()
        except ValueError:
            return {"base": "not_a_gx_device"}, {}
        if missing:
            return {"base": "cerbo_missing_entities"}, {"missing": ", ".join(r.name.lower() for r in missing)}
        return {}, {}


class VictronSolarOptimizerConfigFlow(ConfigFlow, domain=DOMAIN):
    """First setup: walks through the forms in FlowSteps order."""

    VERSION = 1

    def __init__(self) -> None:
        self._values: dict[str, Any] = {}
        self._steps = FlowSteps()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            errors, placeholders = CerboValidator(self.hass).errors(user_input[CONF_CERBO_DEVICE])
            if errors:
                return self._form("user", errors, placeholders)
            await self.async_set_unique_id(user_input[CONF_CERBO_DEVICE])
            self._abort_if_unique_id_configured()
        return await self._handle("user", user_input)

    async def async_step_modules(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("modules", user_input)

    async def async_step_tariff(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("tariff", user_input)

    async def async_step_solar(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("solar", user_input)

    async def async_step_ev_charger(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("ev_charger", user_input)

    async def async_step_ev_car(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("ev_car", user_input)

    async def async_step_notify(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("notify", user_input)

    async def _handle(self, step_id: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        if user_input is None:
            return self._form(step_id)
        self._values.update(user_input)
        next_step = self._steps.next_after(step_id, self._values)
        if next_step is None:
            return self.async_create_entry(title=NAME, data=self._values)
        return self._form(next_step)

    def _form(self, step_id: str, errors: dict[str, str] | None = None,
              placeholders: dict[str, str] | None = None) -> ConfigFlowResult:
        catalog = StepCatalog(self.hass, self._values)
        return self.async_show_form(
            step_id=step_id,
            data_schema=catalog.schema(step_id).build(self._values),
            errors=errors or {},
            description_placeholders={**catalog.placeholders(step_id), **(placeholders or {})},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return VictronSolarOptimizerOptionsFlow()


class VictronSolarOptimizerOptionsFlow(OptionsFlow):
    """Change everything except the Cerbo device; same forms, pre-filled."""

    def __init__(self) -> None:
        self._values: dict[str, Any] = {}
        self._steps = FlowSteps(first="modules")

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if not self._values:
            self._values = {**self.config_entry.data, **self.config_entry.options}
        return await self._handle("modules", user_input, shown_as="init")

    async def async_step_tariff(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("tariff", user_input)

    async def async_step_solar(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("solar", user_input)

    async def async_step_ev_charger(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("ev_charger", user_input)

    async def async_step_ev_car(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("ev_car", user_input)

    async def async_step_notify(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._handle("notify", user_input)

    async def _handle(self, step_id: str, user_input: dict[str, Any] | None,
                      shown_as: str | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self._form(step_id, shown_as)
        self._values.update(user_input)
        if CONF_INVERTER_MAX_W not in user_input and step_id == "solar":
            self._values.pop(CONF_INVERTER_MAX_W, None)
        next_step = self._steps.next_after(step_id, self._values)
        if next_step is None:
            options = {k: v for k, v in self._values.items() if k != CONF_CERBO_DEVICE}
            return self.async_create_entry(data=options)
        return self._form(next_step)

    def _form(self, step_id: str, shown_as: str | None = None) -> ConfigFlowResult:
        catalog = StepCatalog(self.hass, self._values)
        return self.async_show_form(
            step_id=shown_as or step_id,
            data_schema=catalog.schema(step_id).build(self._values),
            description_placeholders=catalog.placeholders(step_id),
        )
