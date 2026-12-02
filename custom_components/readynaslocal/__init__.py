"""ReadyNAS integration for Home Assistant."""

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .const import DOMAIN
from .coordinator import ReadyNASCoordinator
from .pyreadynas import ReadyNASAPI

PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SELECT, Platform.SENSOR]


def create_api(hass, data):
    """Build a client from config entry data."""
    return ReadyNASAPI(
        async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar()),
        data["host"],
        data["username"],
        data["password"],
        use_ssl=data.get("use_ssl", True),
        # Opt-in: version 1.3.1 never verified certificates, whatever the setting.
        verify_ssl=data.get("verify_ssl", False),
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = ReadyNASCoordinator(hass, entry, create_api(hass, entry.data))
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unloaded
