"""One shared recorder query for all configured rooms every 15 minutes."""
from datetime import timedelta
import logging

from homeassistant.components.recorder import get_instance, history
from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .boiler import celsius
from .thermal import room_trends

_LOGGER = logging.getLogger(__name__)


class RoomHistory(DataUpdateCoordinator):
    """Rebuild the rolling window after a restart without duplicating samples."""

    def __init__(self, hass, entry):
        super().__init__(
            hass, _LOGGER, name="Junkers room trends", config_entry=entry,
            update_interval=timedelta(minutes=15), always_update=False,
        )
        self.zones = list(entry.data["zones"])
        self.unit = hass.config.units.temperature_unit

    async def _async_update_data(self):
        return await get_instance(self.hass).async_add_executor_job(self._read)

    def _read(self):
        end = dt_util.utcnow() - timedelta(seconds=10)
        start = end - timedelta(hours=72)
        records = history.get_significant_states(
            self.hass, start, end, entity_ids=self.zones,
            include_start_time_state=False, significant_changes_only=False,
            no_attributes=False,
        )
        data = {}
        for zone in self.zones:
            samples = []
            for item in records.get(zone, []):
                attrs = item.attributes
                unit = attrs.get("temperature_unit") or self.unit
                action = attrs.get("hvac_action")
                if item.state in ("unavailable", "unknown"):
                    action = None
                elif item.state == "off":
                    action = "off"
                samples.append((
                    item.last_updated.timestamp(),
                    celsius(attrs.get("current_temperature"), unit),
                    celsius(attrs.get("temperature"), unit),
                    action,
                ))
            data[zone] = room_trends(samples, start.timestamp(), end.timestamp())
            data[zone]["peak_goal"] = max((goal for _,_,goal,action in samples
                if goal is not None and 5 <= goal <= 30 and action in ("heating","idle")), default=None)
        return data


class RoomTrend(CoordinatorEntity, SensorEntity):
    """Separate signed rates for warm-up and periods without a heat call."""

    _attr_has_entity_name = True
    _attr_native_unit_of_measurement = "K/h"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry, zone, name, key):
        super().__init__(coordinator)
        self.zone = zone
        self.key = key
        self._attr_translation_key = "room_" + key
        self._attr_translation_placeholders = {"room": name}
        self._attr_unique_id = f"{entry.entry_id}_{zone}_{key}"
        self._attr_icon = "mdi:thermometer-plus" if key == "warming" else "mdi:thermometer-minus"

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get(self.zone, {}).get(self.key)

    @property
    def extra_state_attributes(self):
        row = (self.coordinator.data or {}).get(self.zone, {})
        return {"zone": self.zone, "windows": row.get(self.key + "_windows"),
                "hours": row.get(self.key + "_hours")}


class RoomSummary(CoordinatorEntity, SensorEntity):
    """Number of rooms with both kinds of evidence and per-room sample sizes."""

    _attr_has_entity_name = True
    _attr_translation_key = "room_summary"
    _attr_icon = "mdi:home-analytics"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_room_summary"

    @property
    def native_value(self):
        if self.coordinator.data is None:
            return None
        return sum(
            bool(row["warming_windows"] and row["idle_windows"])
            for row in self.coordinator.data.values()
        )

    @property
    def extra_state_attributes(self):
        return {"window_hours": 72, "rooms": self.coordinator.data or {}}
