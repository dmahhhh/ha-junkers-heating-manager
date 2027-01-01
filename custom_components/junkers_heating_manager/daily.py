"""Read boiler, demand and meter histories off the event loop."""
from datetime import timedelta
import logging

from homeassistant.components.recorder import get_instance, history
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .cycles import summarize_day
from . import DOMAIN
from .boiler import celsius
from .insights import analyze, number

ICONS = {
    "starts": "mdi:counter",
    "runtime": "mdi:timer-outline",
    "average": "mdi:chart-bell-curve",
    "last_run": "mdi:timer-check-outline",
    "short_runs": "mdi:timer-alert-outline",
    "completed": "mdi:check-all",
    "coverage": "mdi:signal",
    "heat": "mdi:radiator",
    "water": "mdi:water",
    "unclassified": "mdi:help-circle-outline",
    "gas_today": "mdi:meter-gas",
    "gas_yesterday": "mdi:calendar-arrow-left",
    "gas_hour": "mdi:clock-outline",
    "gas_heat": "mdi:radiator",
    "gas_water": "mdi:water-boiler",
    "gas_other": "mdi:help-circle-outline",
    "gas_linked": "mdi:fire",
    "meter_age": "mdi:clock-check-outline",
    "anomalies": "mdi:alert-circle-outline",
    "hour_starts": "mdi:counter",
    "pause": "mdi:timer-pause-outline",
    "duty": "mdi:chart-donut",
    "no_demand": "mdi:radiator-off",
    "short_share": "mdi:timer-alert-outline",
}
_LOGGER = logging.getLogger(__name__)


class DailyCoordinator(DataUpdateCoordinator):
    """Use local midnight and elapsed UTC seconds, including DST changes."""

    def __init__(self, hass, entry, sources):
        super().__init__(
            hass, _LOGGER, name="Junkers burner history", config_entry=entry,
            update_interval=timedelta(minutes=1), always_update=False,
        )
        self.keys = {sources[k]: k for k in ("flame", "hot_water", "operation") if k in sources}
        self.outside = sources.get("outside")
        self.meter = entry.options.get("meter")
        self.max_step = entry.options.get("max_step", 0.10)
        self.zones = len(entry.data["zones"])
        self.uid = f"{entry.entry_id}_heating_zones"

    async def _async_update_data(self):
        zone_id = er.async_get(self.hass).async_get_entity_id("sensor", DOMAIN, self.uid)
        return await get_instance(self.hass).async_add_executor_job(self._read, zone_id)

    def _read(self, zone_id):
        now = dt_util.now()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0, fold=0)
        start = dt_util.as_utc(midnight)
        # Allow recent writes to reach the recorder before closing the interval.
        end = dt_util.as_utc(now) - timedelta(seconds=10)
        if end <= start:
            return summarize_day([], 0, 0)
        yesterday = dt_util.as_utc(midnight - timedelta(days=1))
        window = min(start, end - timedelta(hours=1)) - timedelta(seconds=1)

        def read(ids, since):
            return history.get_significant_states(
                self.hass, since, end, entity_ids=ids,
                include_start_time_state=True, no_attributes=False,
                significant_changes_only=False,
            )

        ids = list(self.keys) + [i for i in (zone_id, self.outside) if i]
        records = read(ids, window)
        events = [
            (item.last_changed.timestamp(), self.keys[entity_id], item.state)
            for entity_id, items in records.items() if entity_id in self.keys
            for item in items
        ]
        data = summarize_day(events, start.timestamp(), end.timestamp())
        count = data["completed"]
        data["short_share"] = round(100 * data["short_runs"] / count, 1) if count else None
        for item in records.get(zone_id, []):
            value = number(item.state) if item.attributes.get("observed_count") == self.zones else None
            events.append((item.last_updated.timestamp(), "zones", value))
        for item in records.get(self.outside, []):
            value = celsius(item.state, item.attributes.get("unit_of_measurement"))
            events.append((item.last_updated.timestamp(), "outside", value))
        if self.meter:
            gas = read([self.meter], yesterday - timedelta(seconds=1))
            for item in gas.get(self.meter, []):
                unit = item.attributes.get("unit_of_measurement")
                value = item.state if unit in ("m³", "m3") else None
                events.append((item.last_updated.timestamp(), "gas", value))
        data.update(analyze(events, yesterday.timestamp(), start.timestamp(),
                            end.timestamp(), self.max_step))
        return data


class DailySensor(CoordinatorEntity, SensorEntity):
    """Expose one daily metric without writing to heating devices."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key):
        super().__init__(coordinator)
        self._key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_daily_{key}"
        self._attr_icon = ICONS[key]
        if key.startswith("gas_"):
            self._attr_native_unit_of_measurement = "m³"
        elif key in ("coverage", "short_share", "duty"):
            self._attr_native_unit_of_measurement = "%"
        elif key in ("runtime", "average", "last_run", "heat", "water", "unclassified",
                     "pause", "meter_age"):
            self._attr_native_unit_of_measurement = "min"

    @property
    def extra_state_attributes(self):
        return (self.coordinator.data or {}).get("details", {}).get(self._key)

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get(self._key)
