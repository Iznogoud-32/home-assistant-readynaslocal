"""Fan mode selector."""

from homeassistant.components.select import SelectEntity
from homeassistant.helpers.entity import EntityCategory

from .const import DOMAIN
from .coordinator import ReadyNASEntity
from .pyreadynas import FAN_MODES


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ReadyNASFanMode(hass.data[DOMAIN][entry.entry_id], entry)])


class ReadyNASFanMode(ReadyNASEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_name = "Fan Mode"
    _attr_options = list(FAN_MODES)

    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_fan_mode"

    @property
    def current_option(self):
        mode = self.coordinator.data["fan_mode"]
        return mode if mode in FAN_MODES else None

    async def async_select_option(self, option):
        await self.coordinator.async_command(self.coordinator.api.set_fan_mode, option)
        await self.coordinator.async_request_refresh()
