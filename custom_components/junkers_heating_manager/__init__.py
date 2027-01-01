"""Read-only heating zone monitoring."""
from homeassistant.const import Platform

DOMAIN = "junkers_heating_manager"
PLATFORMS = [Platform.SENSOR, Platform.SELECT]


async def async_setup_entry(hass, entry):
    """Set up the selected zones."""
    entry.runtime_data = {"mode": "simulate"}
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    """Remove listeners and sensors."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
