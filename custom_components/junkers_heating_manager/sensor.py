"""Event-driven observation of existing climate entities."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.helpers import entity_registry as er
from .boiler import discover, measure
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_state_change_event

from .observation import summarize
from .insights import number


async def async_setup_entry(hass, entry, async_add_entities):
    """Keep zone monitoring available independently of boiler discovery."""
    entities = [HeatingZones(entry), Demand(entry, "deficit"), Demand(entry, "priority")]
    sources = discover(er.async_get(hass).entities.values())
    if sources:
        entities.extend(BoilerSensor(entry, sources, key) for key in ("status", "delta"))
        if "recorder" in hass.config.components:
            from .daily import ICONS, DailyCoordinator, DailySensor

            coordinator = DailyCoordinator(hass, entry, sources)
            await coordinator.async_refresh()
            entities.extend(DailySensor(coordinator, entry, key) for key in ICONS)
    if "recorder" in hass.config.components and entry.data["zones"]:
        from .room_history import RoomHistory, RoomSummary, RoomTrend

        rooms = RoomHistory(hass, entry)
        await rooms.async_refresh()
        entities.append(RoomSummary(rooms, entry))
        for zone in rooms.zones:
            current = hass.states.get(zone)
            name = current.name if current else zone.split(".", 1)[-1].replace("_", " ")
            entities.extend(RoomTrend(rooms, entry, zone, name, key)
                            for key in ("warming", "idle"))
        if sources:
            from .shadow import FIELDS, Simulation, SimulationSensor

            model = Simulation(hass, entry, sources, rooms)
            await model.async_refresh()
            entities.extend(SimulationSensor(model, entry, key) for key in FIELDS)
            from .monitor import FIELDS as METRICS, Monitor, MonitorSensor

            monitor = Monitor(hass, entry, sources, model)
            await monitor.async_refresh()
            entities.extend(MonitorSensor(monitor, entry, k) for k in METRICS)
    async_add_entities(entities)


class HeatingZones(SensorEntity):
    """Count zones reporting heating, independent of boiler state."""

    _attr_should_poll = False
    _attr_icon = "mdi:radiator"
    _attr_has_entity_name = True
    _attr_translation_key = "heating_zones"

    def __init__(self, entry):
        self._zones = entry.data["zones"]
        self._priority = set(entry.options.get("priority", []))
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


class Demand(HeatingZones):
    """Report temperature deficits separately from actual heat calls."""

    def __init__(self, entry, key):
        super().__init__(entry)
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_icon = "mdi:home-thermometer-outline"
        if key == "deficit":
            self._attr_native_unit_of_measurement = "K"
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @callback
    def _refresh(self):
        gaps = {}
        heating = []
        observed = []
        for zone in self._zones:
            s = self.hass.states.get(zone)
            if not s or s.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
                continue
            attrs = s.attributes
            target = number(attrs.get("temperature"))
            current = number(attrs.get("current_temperature"))
            if target is not None and current is not None and s.state != "off":
                scale = 5 / 9 if self.hass.config.units.temperature_unit == "°F" else 1
                gaps[zone] = round((target - current) * scale, 2)
            if zone in self._priority and attrs.get("hvac_action") in ("idle", "heating", "off"):
                observed.append(zone)
                if attrs["hvac_action"] == "heating":
                    heating.append(zone)
        if self._attr_translation_key == "priority":
            self._attr_native_value = len(heating) if observed else None
            self._attr_extra_state_attributes = {
                "selected": sorted(self._priority), "heating": heating,
                "missing": sorted(self._priority.difference(observed)),
            }
        else:
            self._attr_native_value = max(0, max(gaps.values())) if gaps else None
            self._attr_extra_state_attributes = {"target_minus_actual": gaps}
        self._attr_available = self._attr_native_value is not None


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
            self._attr_options = ["flame", "pump_only", "idle", "water"]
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
