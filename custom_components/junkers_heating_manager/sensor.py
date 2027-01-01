"""Event-driven observation of existing climate entities."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.helpers import entity_registry as er
from .boiler import discover, measure
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event

from .observation import summarize


async def async_setup_entry(hass, entry, async_add_entities):
    """Keep zone monitoring available independently of boiler discovery."""
    entities = [HeatingZones(entry)]
    sources = discover(er.async_get(hass).entities.values())
    if sources:
        entities.extend(BoilerSensor(entry, sources, key) for key in ("status", "delta"))
        if "recorder" in hass.config.components:
            from .daily import ICONS, DailyCoordinator, DailySensor

            coordinator = DailyCoordinator(hass, entry, sources)
            await coordinator.async_refresh()
            entities.extend(DailySensor(coordinator, entry, key) for key in ICONS)
    async_add_entities(entities)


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


class BoilerSensor(SensorEntity):
    """Read-only derived measurement using existing MQTT entities."""

    _attr_should_poll = False
    _attr_has_entity_name = True

    def __init__(self, entry, sources, key):
        self._sources = sources
        self._attr_unique_id = f"{entry.entry_id}_boiler_{key}"
        self._attr_translation_key = key
        if key == "delta":
            self._attr_native_unit_of_measurement = "K"
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_icon = "mdi:thermometer-lines"
        else:
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = ["flame", "pump_only", "idle"]
            self._attr_icon = "mdi:water-boiler"

    async def async_added_to_hass(self):
        """Read the initial values and track subsequent changes."""
        self.async_on_remove(
            async_track_state_change_event(self.hass, list(self._sources.values()), self._changed)
        )
        self._refresh()

    @callback
    def _changed(self, event):
        self._refresh()
        self.async_write_ha_state()

    @callback
    def _refresh(self):
        readings = {}
        for key, entity_id in self._sources.items():
            state = self.hass.states.get(entity_id)
            if state is not None:
                readings[key] = (state.state, state.attributes.get("unit_of_measurement"))
        mode, data, delta = measure(readings)
        if self._attr_translation_key == "status":
            self._attr_native_value = mode
            self._attr_extra_state_attributes = {**data, "sources": self._sources}
        else:
            self._attr_native_value = delta
        self._attr_available = self._attr_native_value is not None
