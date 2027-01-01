"""Passive feed simulation. No service calls, actuators or MQTT publishing."""
from datetime import timedelta
import logging

from homeassistant.components.recorder import get_instance, history
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .boiler import celsius, measure
from .insights import number
from .simulation import compare, propose, sunlight
from .learning import point, learn
from .analysis import filter_storage
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_state_change_event

_LOGGER = logging.getLogger(__name__)
FIELDS = {
    "learning": (None, "mdi:school-outline"),
    "recommendation": ("°C", "mdi:chart-bell-curve"),
    "adjustment": ("K", "mdi:delta"),
    "sim_c": ("°C", "mdi:thermometer-auto"),
    "delta_k": ("K", "mdi:delta"),
    "reason": (None, "mdi:flask-outline"),
    "comparison": (None, "mdi:chart-timeline-variant"),
    "light": (None, "mdi:weather-sunset"),
}


class Simulation(DataUpdateCoordinator):
    """Sample current reports and recover comparisons from recorder attributes."""

    def __init__(self, hass, entry, sources, rooms):
        super().__init__(hass, _LOGGER, name="Junkers simulation", config_entry=entry,
                         update_interval=timedelta(minutes=5), always_update=False)
        self.sources = sources
        self.rooms = rooms
        self.priority = set(entry.options.get("priority", []))
        self.west = set(entry.options.get("west", []))
        self.direct = entry.options.get("irradiance")
        self.uid = f"{entry.entry_id}_simulation_reason"
        self.charge_end = None

    def _read(self, entity_id, now):
        start = now - timedelta(hours=72)
        records = history.get_significant_states(
            self.hass, start, now, entity_ids=[entity_id],
            include_start_time_state=False, significant_changes_only=False,
            no_attributes=False,
        )
        buffer = self.sources.get("hot_water")
        if not buffer:
            return []
        flags = history.get_significant_states(
            self.hass, start-timedelta(minutes=3), now, entity_ids=[buffer],
            include_start_time_state=True, significant_changes_only=False,
            no_attributes=False,
        )
        return filter_storage([r.attributes for r in records.get(entity_id, [])],
                              [(r.last_updated.timestamp(), r.state) for r in flags.get(buffer, [])])

    async def _async_update_data(self):
        now = dt_util.utcnow()

        def fresh(entity_id, minutes):
            state = self.hass.states.get(entity_id) if entity_id else None
            if (state and state.state not in ("unknown", "unavailable")
                    and (minutes is None or now - state.last_reported <= timedelta(minutes=minutes))):
                return state
            return None

        inputs = {}
        for key, source in self.sources.items():
            # MQTT may only publish changed setpoints and flags. The actual
            # feed reading is the freshness check for this boiler.
            state = fresh(source, 15 if key == "feed" else None)
            if state:
                inputs[key] = (state.state, state.attributes.get("unit_of_measurement"))
        _, boiler, _ = measure(inputs)
        zones = {}
        idle = {}
        for zone in self.rooms.zones:
            state = fresh(zone, 30)
            zones[zone] = None
            if not state:
                continue
            attrs = state.attributes
            unit = attrs.get("temperature_unit") or self.rooms.unit
            action = "off" if state.state == "off" else attrs.get("hvac_action")
            actual = celsius(attrs.get("current_temperature"), unit)
            target = celsius(attrs.get("temperature"), unit)
            zones[zone] = (actual, target, action)
            if zone in self.west and action == "idle" and actual is not None and target is not None:
                idle[zone] = [actual, target]
        sun = fresh("sun.sun", 30)
        pos = sun.attributes if sun else {}
        sensor = fresh(self.direct, 90)
        direct = None
        if sensor and sensor.attributes.get("unit_of_measurement") in ("W/m²", "W/m2"):
            direct = number(sensor.state)
        light = sunlight(number(pos.get("azimuth")), number(pos.get("elevation")), direct)
        snapshot = propose(boiler, zones, self.priority, self.rooms.data or {})
        buffer = fresh(self.sources.get("hot_water"), None)
        if (buffer and buffer.state == "off" and self.charge_end
                and now-self.charge_end < timedelta(minutes=3)):
            snapshot = {"reason": "water"}
        snapshot.update(sample_at=int(now.timestamp()), light=light, direct_wm2=direct,
                        west_rooms=idle)
        selected = self.priority or set(zones)
        snapshot["observed"] = point(snapshot, zones, selected, boiler.get("maximum"))
        entity_id = er.async_get(self.hass).async_get_entity_id("sensor", DOMAIN, self.uid)
        rows = []
        if entity_id:
            rows = await get_instance(self.hass).async_add_executor_job(self._read, entity_id, now)
        report = compare([*rows, snapshot], now.timestamp(), self.west)
        learning = learn([*rows, snapshot], now.timestamp(), selected)
        return {"sample": snapshot, "report": report, "learning": learning}


class SimulationSensor(CoordinatorEntity, SensorEntity):
    """Only derived sensors are exposed to Home Assistant."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key):
        super().__init__(coordinator)
        self.key = key
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_simulation_{key}"
        self._attr_translation_key = "simulation_" + key
        unit, self._attr_icon = FIELDS[key]
        if key == "reason":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = ["water", "off", "fault", "missing", "range", "zones",
                                  "idle", "raise", "lower", "hold", "limit"]
        if key == "light":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = ["night", "day", "possible", "west", "weak", "no_data"]
        if unit:
            self._attr_native_unit_of_measurement = unit
            self._attr_state_class = SensorStateClass.MEASUREMENT

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        buffer = self.coordinator.sources.get("hot_water")
        if self.key == "reason" and buffer:
            self.async_on_remove(async_track_state_change_event(
                self.hass, [buffer], self._buffer_changed))
        if self.key in ("adjustment", "recommendation", "learning"):
            self.async_on_remove(async_dispatcher_connect(
                self.hass, self.entry.entry_id+"_learning_mode", self.async_write_ha_state))

    async def _buffer_changed(self, event):
        old = event.data.get("old_state")
        new = event.data.get("new_state")
        if old and new and old.state == new.state:
            return
        if old and old.state == "on":
            self.coordinator.charge_end = dt_util.utcnow()
        if (new and new.state == "on") or (old and old.state == "on"):
            await self.coordinator.async_request_refresh()

    @property
    def native_value(self):
        if not self.coordinator.data:
            return None
        if self.key == "learning":
            return self.coordinator.data["learning"]["windows"]
        if self.key in ("recommendation", "adjustment"):
            if self.entry.runtime_data["mode"] == "observe":
                return None
            return self.coordinator.data["learning"]["delta" if self.key == "adjustment" else self.key]
        if self.key == "comparison":
            return self.coordinator.data["report"]["periods"]["72"]["samples"]
        return self.coordinator.data["sample"].get(self.key)

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data or {}
        if self.key == "learning":
            return {k:v for k,v in data.get("learning", {}).items()
                    if k not in ("recommendation", "delta")}
        if self.key == "reason":
            return data.get("sample")
        if self.key == "comparison":
            return data.get("report")
        return None
