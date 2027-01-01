"""Choose one climate entity per zone."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from . import DOMAIN


class HeatingFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure local observation."""

    VERSION = 1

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
