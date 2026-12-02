"""ReadyNAS sensors. Unique IDs of version 1.3.1 are preserved."""

from datetime import datetime, timedelta, timezone

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfInformation,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.helpers.entity import EntityCategory

from .const import DOMAIN
from .coordinator import ReadyNASEntity

DIAG = EntityCategory.DIAGNOSTIC
MEASURE = SensorStateClass.MEASUREMENT
SIZE = SensorDeviceClass.DATA_SIZE
GIB = UnitOfInformation.GIBIBYTES
TEMP = SensorDeviceClass.TEMPERATURE
CELSIUS = UnitOfTemperature.CELSIUS
STAMP = SensorDeviceClass.TIMESTAMP


class ReadyNASSensor(ReadyNASEntity, SensorEntity):
    """A sensor described by a function of the coordinator data."""

    def __init__(self, coordinator, key, name, value, *, unit=None, device_class=None,
                 state_class=None, category=None, icon=None, attributes=None):
        super().__init__(coordinator)
        self._attr_unique_id = f"readynas_{coordinator.host}_{key}"
        self._attr_name = name
        self._value = value
        self._attributes = attributes
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = state_class
        self._attr_entity_category = category
        self._attr_icon = icon

    @property
    def native_value(self):
        return self._value(self.coordinator.data)

    @property
    def extra_state_attributes(self):
        return self._attributes(self.coordinator.data) if self._attributes else None


def format_uptime(seconds):
    if seconds is None:
        return None
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes = remainder // 60
    parts = []
    if days:
        parts.append(f"{days} {'Day' if days == 1 else 'Days'}")
    if hours:
        parts.append(f"{hours} {'Hour' if hours == 1 else 'Hours'}")
    if minutes and not days:
        parts.append(f"{minutes} {'Minute' if minutes == 1 else 'Minutes'}")
    return " ".join(parts) or "Just Started"


def uptime_attributes(data):
    seconds = data["system"].get("uptime")
    if seconds is None:
        return None
    boot = datetime.now(timezone.utc) - timedelta(seconds=seconds)
    return {"boot_time": boot.replace(second=0, microsecond=0).isoformat(),
            "uptime_seconds": seconds}


def timestamp(value):
    return datetime.fromtimestamp(value, timezone.utc) if value else None


def sensor_attributes(group):
    return lambda data: {k: data[group].get(k) for k in ("status", "normal_min", "normal_max")}


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = hass.data[DOMAIN][entry.entry_id]
    data = coordinator.data
    entities = []

    def add(key, name, value, **kwargs):
        entities.append(ReadyNASSensor(coordinator, key, name, value, **kwargs))

    add("cpu_temp", "CPU Temperature", lambda d: d["cpu"].get("value"), unit=CELSIUS,
        device_class=TEMP, state_class=MEASURE, attributes=sensor_attributes("cpu"))
    add("fan_speed", "Fan Speed", lambda d: d["fan"].get("value"), unit="RPM",
        state_class=MEASURE, icon="mdi:fan", attributes=sensor_attributes("fan"))

    def system(key, field, name, convert=lambda v: v, **kwargs):
        add(key, name,
            lambda d: None if d["system"].get(field) is None else convert(d["system"][field]),
            category=DIAG, **kwargs)

    system("model", "model", "Model", icon="mdi:nas")
    system("firmware_name", "firmware_name", "OS Name", icon="mdi:package-variant-closed")
    system("firmware_version", "firmware_version", "Firmware Version",
           icon="mdi:package-variant-closed")
    system("serial_number", "serial_number", "Serial Number", icon="mdi:counter")
    system("uptime", "uptime", "Uptime", format_uptime, icon="mdi:clock",
           attributes=uptime_attributes)
    system("memory", "memory_mb", "Installed Memory", unit=UnitOfInformation.MEBIBYTES,
           device_class=SIZE, icon="mdi:memory")
    system("cpu_count", "cpu_count", "CPU Count", icon="mdi:cpu-64-bit")
    system("firmware_time", "firmware_time", "Firmware Date", timestamp, device_class=STAMP)
    system("antivirus_version", "antivirus_version", "Antivirus Definitions",
           icon="mdi:shield-bug")
    system("antivirus_updated", "antivirus_updated", "Antivirus Last Update", timestamp,
           device_class=STAMP)
    system("read_only_volumes", "read_only_volumes", "Read-Only Volumes",
           icon="mdi:database-lock")
    for index in range(len(data["system"].get("mac_addresses", []))):
        add(f"mac_address_{index + 1}", "Mac Address",
            lambda d, i=index: (d["system"].get("mac_addresses", []) + [None] * (i + 1))[i],
            category=DIAG, icon="mdi:lan")

    for index, disk in enumerate(data["disks"]):
        disk_id = disk["id"]
        number = index + 1

        def field(name, disk_id=disk_id):
            return lambda d: next(
                (x.get(name) for x in d["disks"] if x["id"] == disk_id), None)

        def attributes(d, disk_id=disk_id):
            item = next((x for x in d["disks"] if x["id"] == disk_id), None)
            if item is None:
                return None
            result = {k: item.get(k) for k in (
                "temperature", "model", "ata_errors", "serial", "firmware", "rpm",
                "disk_state", "slot", "interface", "pool", "bay")}
            gib = (item["capacity"] or 0) / 1024**3
            if gib > 1024:
                result["capacity_tb"] = round(gib / 1024, 2)
            else:
                result["capacity_gb"] = round(gib, 2)
            return result

        add(f"disk_{index}", f"Disk {number}", field("status"), icon="mdi:harddisk",
            attributes=attributes)
        add(f"disk_{index}_temperature", f"Disk {number} Temperature", field("temperature"),
            unit=CELSIUS, device_class=TEMP, state_class=MEASURE)
        add(f"disk_{index}_ata_errors", f"Disk {number} ATA Errors", field("ata_errors"),
            state_class=MEASURE, icon="mdi:harddisk-remove")

    for volume in data["volumes"]:
        name = volume["name"]

        def field(key, name=name):
            return lambda d: next((v.get(key) for v in d["volumes"] if v["name"] == name), None)

        def attributes(d, name=name):
            item = next((v for v in d["volumes"] if v["name"] == name), None)
            return None if item is None else {
                k: v for k, v in item.items() if k not in ("name", "health")}

        add(f"volume_{name}", f"Volume {name}", field("health"), category=DIAG,
            icon="mdi:nas", attributes=attributes)
        for key, label, kwargs in (
            ("capacity_gb", "Capacity", {"unit": GIB, "device_class": SIZE, "icon": "mdi:database"}),
            ("free_gb", "Free Space", {"unit": GIB, "device_class": SIZE, "icon": "mdi:database-check"}),
            ("used_gb", "Used Space", {"unit": GIB, "device_class": SIZE, "icon": "mdi:database-export"}),
            ("used_percentage", "Used Percentage", {"unit": PERCENTAGE, "icon": "mdi:percent"}),
            ("snapshots_gb", "Snapshot Space", {"unit": GIB, "device_class": SIZE, "icon": "mdi:camera"}),
            ("metadata_used_gb", "Metadata Used", {"unit": GIB, "device_class": SIZE}),
            ("unallocated_gb", "Unallocated Space", {"unit": GIB, "device_class": SIZE}),
            ("resilver_progress", "Resilver Progress", {"unit": PERCENTAGE, "icon": "mdi:progress-clock"}),
            ("resilver_time_remaining_min", "Resilver Time Remaining",
             {"unit": UnitOfTime.MINUTES, "icon": "mdi:timer-sand"}),
        ):
            add(f"volume_{name}_{key}", f"Volume {name} {label}", field(key),
                state_class=MEASURE, category=DIAG, **kwargs)
        add(f"volume_{name}_raid_level", f"Volume {name} RAID Level", field("raid_level"),
            category=DIAG, icon="mdi:nas")

    async_add_entities(entities)
