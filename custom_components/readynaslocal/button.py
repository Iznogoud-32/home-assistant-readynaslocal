"""Shutdown button."""

from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.entity import EntityCategory

from .const import DOMAIN
from .coordinator import ReadyNASEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ReadyNASShutdownButton(hass.data[DOMAIN][entry.entry_id])])


class ReadyNASShutdownButton(ReadyNASEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Shutdown"
    _attr_icon = "mdi:power"

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_unique_id = f"readynas_{coordinator.host}_shutdown"

    async def async_press(self):
        await self.coordinator.async_command(self.coordinator.api.shutdown_nas)
