"""ReadyNAS problem indicators."""

import time

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import callback
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity

from .const import ATA_WINDOW_DAYS, DOMAIN
from .coordinator import ReadyNASEntity
from .history import update_history


class ReadyNASProblem(ReadyNASEntity, BinarySensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator, unique_id, name, is_on, attributes=None):
        super().__init__(coordinator)
        self._attr_unique_id = unique_id
        self._attr_name = name
        self._is_on = is_on
        self._attributes = attributes

    @property
    def is_on(self):
        return self._is_on(self.coordinator.data)

    @property
    def extra_state_attributes(self):
        return self._attributes(self.coordinator.data) if self._attributes else None


class StoredHistory(ExtraStoredData):
    def __init__(self, history):
        self.history = history

    def as_dict(self):
        return {"history": self.history}


class ReadyNASATAIncrease(ReadyNASEntity, BinarySensorEntity, RestoreEntity):
    """On while the ATA error count has grown within the last 30 days."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator, entry, index, disk_id):
        super().__init__(coordinator)
        self._disk_id = disk_id
        self._history = None
        self._increase = None
        self._attr_unique_id = f"{entry.entry_id}_disk_{index}_ata_increase"
        self._attr_name = f"Disk {index + 1} ATA Errors Increasing"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        stored = await self.async_get_last_extra_data()
        if stored:
            self._history = stored.as_dict().get("history")
        self._evaluate()

    def _evaluate(self):
        disk = self.disk(self._disk_id)
        if disk is None or disk.get("ata_errors") is None:
            self._increase = None
            return
        self._history, self._increase = update_history(
            self._history, disk.get("serial"), disk["ata_errors"],
            time.time(), ATA_WINDOW_DAYS * 86400)

    @callback
    def _handle_coordinator_update(self):
        if self.coordinator.last_update_success:
            self._evaluate()
        super()._handle_coordinator_update()

    @property
    def extra_restore_state_data(self):
        return StoredHistory(self._history)

    @property
    def is_on(self):
        return None if self._increase is None else self._increase > 0

    @property
    def extra_state_attributes(self):
        disk = self.disk(self._disk_id) or {}
        return {
            "increase_30_days": self._increase,
            "ata_errors": disk.get("ata_errors"),
            "above_netgear_threshold": None if self._increase is None else self._increase > 10,
        }


def resilvering(volume):
    progress = volume["resilver_progress"]
    remaining = volume["resilver_time_remaining_min"]
    return (progress is not None and 0 < progress < 100) or bool(remaining and remaining > 0)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    entities = []

    def add(key, name, is_on, attributes=None):
        entities.append(ReadyNASProblem(
            coordinator, f"{entry.entry_id}_{key}", name, is_on, attributes))

    add("health_status", "Health Status",
        lambda d: any(v["health"] != "REDUNDANT" for v in d["volumes"]) if d["volumes"] else None,
        lambda d: {"health_status": ", ".join(v["health"] for v in d["volumes"])})
    add("volume_low_space", "Volume Low Space",
        lambda d: any((v["used_percentage"] or 0) > 90 for v in d["volumes"]),
        lambda d: {"volumes": {v["name"]: v["used_percentage"] for v in d["volumes"]}})
    add("resilver_in_progress", "Resilver In Progress",
        lambda d: any(resilvering(v) for v in d["volumes"]))
    add("volume_read_only", "Volume Read Only",
        lambda d: any(v["read_only"] for v in d["volumes"]))
    for key, name, group in (("cpu_problem", "CPU Temperature Problem", "cpu"),
                             ("fan_problem", "Fan Problem", "fan")):
        add(key, name, lambda d, g=group:
            None if d[g].get("status") is None else d[g]["status"] != "ok")
    for key, name in (("safe_mode", "Safe Mode"), ("os_root_corrupt", "OS Root Corrupt")):
        add(key, name, lambda d, k=key: d["system"].get(k))
    for key, name in (("firmware_update", "Firmware Update Flag"),
                      ("firmware_reset", "Firmware Reset Flag")):
        add(key, name, lambda d, k=key:
            None if d["flags"].get(k) is None else d["flags"][k] != 0)

    entities.extend(
        ReadyNASATAIncrease(coordinator, entry, index, disk["id"])
        for index, disk in enumerate(coordinator.data["disks"]))
    async_add_entities(entities)
