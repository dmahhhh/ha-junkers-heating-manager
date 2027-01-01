"""Display mode only. No path to physical controls."""
from homeassistant.components.select import SelectEntity
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.dispatcher import async_dispatcher_send


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([LearningMode(entry)])


class LearningMode(SelectEntity, RestoreEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = 'learning_mode'
    _attr_icon = 'mdi:flask-outline'
    _attr_options = ['simulate', 'observe']
    _attr_current_option = 'simulate'

    def __init__(self, entry):
        self.entry = entry
        self._attr_unique_id = entry.entry_id+'_learning_mode'

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last and last.state in self._attr_options:
            await self.async_select_option(last.state)

    async def async_select_option(self, option):
        if option not in self._attr_options:
            raise ValueError(option)
        self._attr_current_option = option
        self.entry.runtime_data['mode'] = option
        async_dispatcher_send(self.hass, self._attr_unique_id)
        self.async_write_ha_state()
