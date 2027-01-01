"""Read the three binary histories together, once per minute."""
from datetime import timedelta
import logging

from homeassistant.components.recorder import get_instance, history
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .cycles import summarize_day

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

    async def _async_update_data(self):
        return await get_instance(self.hass).async_add_executor_job(self._read)

    def _read(self):
        now = dt_util.now()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0, fold=0)
        start = dt_util.as_utc(midnight)
        # Allow recent writes to reach the recorder before closing the interval.
        end = dt_util.as_utc(now) - timedelta(seconds=10)
        if end <= start:
            return summarize_day([], 0, 0)
        records = history.get_significant_states(
            self.hass, start - timedelta(seconds=1), end,
            entity_ids=list(self.keys), include_start_time_state=True,
            no_attributes=True,
        )
        events = [
            (item.last_changed.timestamp(), self.keys[entity_id], item.state)
            for entity_id, items in records.items() for item in items
        ]
        return summarize_day(events, start.timestamp(), end.timestamp())


class DailySensor(CoordinatorEntity, SensorEntity):
    """Expose one daily metric without writing to heating devices."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key):
        super().__init__(coordinator)
        self._key = key
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_daily_{key}"
        self._attr_icon = ICONS[key]
        if key == "coverage":
            self._attr_native_unit_of_measurement = "%"
        elif key not in ("starts", "short_runs", "completed"):
            self._attr_native_unit_of_measurement = "min"

    @property
    def native_value(self):
        return (self.coordinator.data or {}).get(self._key)
