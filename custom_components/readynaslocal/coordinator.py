"""Single polling coordinator shared by all platforms."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .const import DOMAIN, SCAN_INTERVAL_SECONDS
from .pyreadynas import ReadyNASError

_LOGGER = logging.getLogger(__name__)


class ReadyNASCoordinator(DataUpdateCoordinator):
    """Fetch everything once per cycle."""

    def __init__(self, hass, entry, api):
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"ReadyNAS {entry.data['host']}",
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
        )
        self.api = api
        self.host = entry.data["host"]
        self._failing = set()

    async def _optional(self, name, method, default):
        """A failure of a secondary resource must not hide the others."""
        try:
            result = await method()
        except ReadyNASError as err:
            if name not in self._failing:
                _LOGGER.warning("Cannot read %s: %s", name, err)
                self._failing.add(name)
            return default
        self._failing.discard(name)
        return result

    async def _async_update_data(self):
        try:
            health = await self.api.get_health()
            volumes = await self.api.get_volumes()
        except ReadyNASError as err:
            raise UpdateFailed(str(err)) from err
        details = await self._optional("DiskEnclosure", self.api.get_disks, {})
        for disk in health["disks"]:
            disk.update(details.get(disk["id"], {}))
        return {
            **health,
            "volumes": volumes,
            "system": await self._optional("SystemInfo", self.api.get_system_info, {}),
            "flags": await self._optional(
                "SystemStatusForAdminGui", self.api.get_status_flags, {}
            ),
            "fan_mode": await self._optional("FanConfig", self.api.get_fan_mode, None),
        }

    async def async_command(self, method, *args):
        try:
            await method(*args)
        except ReadyNASError as err:
            raise HomeAssistantError(str(err)) from err

    @property
    def device_info(self):
        system = (self.data or {}).get("system", {})
        info = DeviceInfo(
            identifiers={(DOMAIN, f"readynas_{self.host}")},
            name=f"ReadyNAS ({self.host})",
            manufacturer="NETGEAR",
        )
        if system:
            info["model"] = system["model"]
            info["sw_version"] = system["firmware_version"]
            info["serial_number"] = system["serial_number"]
        return info


class ReadyNASEntity(CoordinatorEntity):
    """Base entity."""

    _attr_has_entity_name = True

    def __init__(self, coordinator):
        super().__init__(coordinator)
        self._attr_device_info = coordinator.device_info

    def disk(self, disk_id):
        return next((d for d in self.coordinator.data["disks"] if d["id"] == disk_id), None)

    def volume(self, name):
        return next((v for v in self.coordinator.data["volumes"] if v["name"] == name), None)
