"""Choose one climate entity per zone."""
from ipaddress import IPv4Address
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    EntitySelector, EntitySelectorConfig, NumberSelector, NumberSelectorConfig, NumberSelectorMode,
)

from . import DOMAIN


class HeatingFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure local observation."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return AnalyticsOptions()

    async def async_step_user(self, user_input=None):
        """Require one or more distinct zones."""
        errors = {}
        if user_input is not None:
            zones = sorted(set(user_input["zones"]))
            if zones:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Junkers Heating Manager", data={"zones": zones}
                )
            errors["base"] = "empty"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required("zones"): EntitySelector(
                    EntitySelectorConfig(domain="climate", multiple=True)
                )
            }),
            errors=errors,
        )


class AnalyticsOptions(config_entries.OptionsFlowWithReload):
    """Keep local meter and priority settings out of the public repository."""

    async def async_step_init(self, user_input=None):
        zones = self.config_entry.data["zones"]
        errors = {}
        if user_input is not None:
            selected = set(user_input.get("priority", [])) | set(user_input.get("west", []))
            if user_input.get("watch"):
                selected.add(user_input["watch"])
            try:
                if user_input.get("controller"):
                    address = IPv4Address(user_input["controller"])
                    if not address.is_private or address.is_loopback or address.is_link_local or address.is_reserved or address.is_unspecified:
                        raise ValueError
            except ValueError:
                errors["controller"] = "invalid_host"
            if not selected.issubset(zones):
                errors["base"] = "invalid_priority"
            if not errors:
                return self.async_create_entry(title="", data=user_input)
        schema = vol.Schema({
            vol.Optional("meter"): EntitySelector(EntitySelectorConfig(domain="sensor")),
            vol.Optional("priority"): EntitySelector(EntitySelectorConfig(
                include_entities=zones, multiple=True
            )),
            vol.Optional("west"): EntitySelector(EntitySelectorConfig(
                include_entities=zones, multiple=True
            )),
            vol.Optional("irradiance"): EntitySelector(EntitySelectorConfig(domain="sensor")),
            vol.Optional("controller"): str,
            vol.Optional("watch"): EntitySelector(EntitySelectorConfig(include_entities=zones)),
            vol.Optional("goal", default=20.5): NumberSelector(NumberSelectorConfig(
                min=10, max=30, step=0.1, mode=NumberSelectorMode.BOX, unit_of_measurement="°C")),
            vol.Optional("weather"): EntitySelector(EntitySelectorConfig(domain="weather")),
            vol.Optional("max_step", default=0.10): NumberSelector(NumberSelectorConfig(
                min=0.001, max=100, step=0.001, mode=NumberSelectorMode.BOX,
                unit_of_measurement="m³",
            )),
        })
        return self.async_show_form(
            step_id="init", errors=errors,
            data_schema=self.add_suggested_values_to_schema(schema, self.config_entry.options),
        )
