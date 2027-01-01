"""Event-driven observation of existing climate entities."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event

from .observation import summarize


async def async_setup_entry(hass, entry, async_add_entities):
    """Register a single sensor per configuration."""
    async_add_entities([HeatingZones(entry)])


class HeatingZones(SensorEntity):
    """Count zones reporting heating, independent of boiler state."""

    _attr_should_poll = False
    _attr_icon = "mdi:radiator"
    _attr_has_entity_name = True
    _attr_translation_key = "heating_zones"

    def __init__(self, entry):
        self._zones = entry.data["zones"]
        self._attr_unique_id = f"{entry.entry_id}_heating_zones"

    async def async_added_to_hass(self):
        """Subscribe before reading the initial state."""
        self.async_on_remove(
            async_track_state_change_event(self.hass, self._zones, self._changed)
        )
        self._refresh()

    @callback
    def _changed(self, event):
        self._refresh()
        self.async_write_ha_state()

    @callback
    def _refresh(self):
        actions = {}
        for zone in self._zones:
            state = self.hass.states.get(zone)
            if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
                actions[zone] = None
            else:
                actions[zone] = state.attributes.get("hvac_action")
        value, attributes = summarize(actions)
        self._attr_available = value is not None
        self._attr_native_value = value
        self._attr_extra_state_attributes = attributes
