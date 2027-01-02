"""Passive feed simulation. No service calls, actuators or MQTT publishing."""
from datetime import timedelta
import logging

from homeassistant.components.recorder import get_instance, history
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import device_registry as dr
from .adaptive import CURVE, curve, label_history, match_local, consensus, forecasts, wind_groups
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import DOMAIN
from .boiler import celsius, measure
from .insights import number
from .simulation import compare, propose, sunlight
from .learning import point, learn
from .trial import trial, summary
from .analysis import filter_storage
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_state_change_event

_LOGGER = logging.getLogger(__name__)
FIELDS = {
    "limited": ("°C", "mdi:thermometer-lines"),
    "offset": ("K", "mdi:delta"),
    "grouped": (None, "mdi:home-group"),
    "paired": (None, "mdi:chart-timeline-variant"),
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
        self.entry = entry
        self.rooms = rooms
        self.priority = set(entry.options.get("priority", []))
        self.west = set(entry.options.get("west", []))
        self.direct = entry.options.get("irradiance")
        self.uid = f"{entry.entry_id}_simulation_reason"
        self.charge_end = None
        self.options = entry.options
        self.weather = entry.options.get('weather')
        registry = er.async_get(hass)
        devices = dr.async_get(hass)
        zone_ids = {k:registry.async_get(k).device_id for k in rooms.zones if registry.async_get(k)}
        batteries, thermostats = {}, {}
        feed = registry.async_get(sources['feed'])
        prefix = feed.unique_id.removesuffix('feed_current')
        curve_ids = {}
        for item in registry.entities.values():
            if item.disabled_by or not item.device_id:
                continue
            if item.platform == 'mqtt' and item.device_id == feed.device_id and item.unique_id.startswith(prefix):
                curve_ids[item.unique_id[len(prefix):]] = item.entity_id
            if item.platform == 'tado_ce' and '_device_' in item.unique_id and item.unique_id.endswith('_battery'):
                serial = item.unique_id.split('_device_')[-1].removesuffix('_battery')
                batteries.setdefault(item.device_id,set()).add(serial)
            if item.platform == 'homekit_controller' and item.entity_id.startswith('climate.'):
                device = devices.async_get(item.device_id)
                if device and device.serial_number:
                    thermostats.setdefault(device.serial_number,[]).append(item.entity_id)
        self.local = match_local(zone_ids,batteries,thermostats)
        self.controls = [curve_ids.get(k) for k in CURVE]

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
        rows = filter_storage([r.attributes for r in records.get(entity_id, [])],
                              [(r.last_updated.timestamp(), r.state) for r in flags.get(buffer, [])])
        if all(self.controls) and any('curve' not in row and row.get('observed') for row in rows):
            params = history.get_significant_states(
                self.hass, start, now, entity_ids=self.controls, include_start_time_state=True,
                significant_changes_only=False, no_attributes=False)
            rows = label_history(rows, [[(s.last_updated.timestamp(),s.state)
                                        for s in params.get(k,[])] for k in self.controls])
        return rows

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
        used = []
        def read_room(entity):
            state = fresh(entity, 30)
            if not state:
                return None
            attrs = state.attributes
            unit = attrs.get("temperature_unit") or self.rooms.unit
            action = "off" if state.state == "off" else attrs.get("hvac_action")
            actual = celsius(attrs.get("current_temperature"), unit)
            target = celsius(attrs.get("temperature"), unit)
            return (actual, target, action)

        for zone in self.rooms.zones:
            zones[zone] = read_room(zone)
            if zones[zone] is None:
                zones[zone] = consensus([read_room(k) for k in self.local.get(zone,[])])
                if zones[zone]:
                    used.append(zone)
            if not zones[zone]:
                continue
            actual, target, action = zones[zone]
            if zone in self.west and action == "idle" and actual is not None and target is not None:
                idle[zone] = [actual, target]
        sun = fresh("sun.sun", 30)
        pos = sun.attributes if sun else {}
        sensor = fresh(self.direct, 90)
        direct = None
        if sensor and sensor.attributes.get("unit_of_measurement") in ("W/m²", "W/m2"):
            direct = number(sensor.state)
        light = sunlight(number(pos.get("azimuth")), number(pos.get("elevation")), direct)
        valid = {k:v for k,v in zones.items() if v}
        model_zones = valid if self.priority and self.priority <= valid.keys() else zones
        snapshot = propose(boiler, model_zones, self.priority, self.rooms.data or {})
        if len(valid) < len(zones) and snapshot.get("delta_k",0) < 0:
            snapshot.update(sim_c=snapshot["target_c"], delta_k=0, reason="hold")
        buffer = fresh(self.sources.get("hot_water"), None)
        if (buffer and buffer.state == "off" and self.charge_end
                and now-self.charge_end < timedelta(minutes=3)):
            snapshot = {"reason": "water"}
        controls = [fresh(k,None) for k in self.controls]
        profile = curve([s.state if s else None for s in controls])
        weather = fresh(self.weather, 90)
        bearing = number(weather.attributes.get("wind_bearing")) if weather else None
        speed = number(weather.attributes.get("wind_speed")) if weather else None
        wind = None
        if bearing is not None and speed and speed > 0:
            wind = 'west' if 225 <= bearing <= 315 else 'other'
        snapshot.update(sample_at=int(now.timestamp()), light=light, direct_wm2=direct,
                        west_rooms=idle, curve=profile, wind=wind, local_used=sorted(used),
                        incomplete=sorted(set(zones)-set(valid)))
        selected = self.priority or set(zones)
        snapshot["observed"] = point(snapshot, zones, selected, boiler.get("maximum"))
        entity_id = er.async_get(self.hass).async_get_entity_id("sensor", DOMAIN, self.uid)
        rows = []
        if entity_id:
            rows = await get_instance(self.hass).async_add_executor_job(self._read, entity_id, now)
        report = compare([*rows, snapshot], now.timestamp(), self.west)
        learning = learn([*rows, snapshot], now.timestamp(), selected)
        learning.update(local_rooms=len(self.local), local_devices=sum(map(len,self.local.values())),
                        wind_groups=wind_groups([*rows,snapshot],self.west),
                        forecasts=forecasts(valid, self.rooms.data or {}, self.options.get('watch'),
                                            self.options.get('goal',20.5)))
        if snapshot['incomplete'] and (learning.get('delta') or 0) < 0:
            learning.update(delta=0, recommendation=snapshot['target_c'])
        snapshot['trial'] = trial(snapshot, zones, self.rooms.data or {}, learning, rows,
                                  boiler.get('maximum'), self.options.get('watch'),
                                  self.entry.runtime_data['mode'] == 'simulate')
        paired = summary([*rows, snapshot], now.timestamp(), profile)
        return {"sample": snapshot, "report": report, "learning": learning, "paired": paired}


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
        if self.key in ("adjustment", "recommendation", "learning", "limited", "offset", "grouped"):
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
        if self.key == "paired":
            return self.coordinator.data["paired"]["samples"]
        if self.key in ("limited", "offset", "grouped"):
            if self.entry.runtime_data["mode"] != "simulate":
                return None
            decision = self.coordinator.data["sample"]["trial"]
            if self.key == "grouped" and not decision.get("complete"):
                return None
            return decision.get(self.key)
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
        if self.key == "paired":
            return data.get("paired")
        if self.key == "grouped" and self.entry.runtime_data["mode"] == "simulate":
            return data.get("sample", {}).get("trial")
        if self.key == "learning":
            return {k:v for k,v in data.get("learning", {}).items()
                    if k not in ("recommendation", "delta")}
        if self.key == "reason":
            return data.get("sample")
        if self.key == "comparison":
            return data.get("report")
        return None
