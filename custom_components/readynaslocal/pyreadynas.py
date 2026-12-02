"""Client for the ReadyNAS OS 6 web administration API (NML over HTTP)."""

from __future__ import annotations

import asyncio
import re
import ssl
import xml.etree.ElementTree as ET

import aiohttp

NS = (
    'xmlns:xs="http://www.netgear.com/protocol/transaction/NMLSchema-0.9" '
    'xmlns="urn:netgear:nas:readynasd"'
)
FAN_MODES = ("cool", "balanced", "quiet")
KIB_PER_GIB = 1024 * 1024


class ReadyNASError(Exception):
    """Communication or protocol error."""


class ReadyNASAuthError(ReadyNASError):
    """Credentials refused."""


class ReadyNASAPI:
    """Talk to /admin/ (CSRF token) and /dbbroker (XML requests)."""

    def __init__(self, session, host, username, password, use_ssl=True, verify_ssl=False):
        self._session = session
        self._auth = aiohttp.BasicAuth(username, password, encoding="utf-8")
        base = f"{'https' if use_ssl else 'http'}://{host}"
        self._admin_url = f"{base}/admin/"
        self._broker_url = f"{base}/dbbroker"
        if verify_ssl:
            self._ssl = True
        else:
            # ReadyNAS ships with a self-signed certificate.
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
            self._ssl = context
        self._token = None
        self._lock = asyncio.Lock()

    async def _fetch_token(self):
        async with self._session.get(
            self._admin_url, auth=self._auth, ssl=self._ssl
        ) as response:
            if response.status == 401:
                raise ReadyNASAuthError("Invalid username or password")
            text = await response.text()
        match = re.search(r'csrfInsert\("csrfpId", "([^"]+)"\);', text)
        if not match:
            raise ReadyNASError(f"No CSRF token in /admin/ (HTTP {response.status})")
        self._token = match.group(1)

    async def _request(self, operation):
        """Send one NML operation and return the parsed response."""
        payload = (
            f'<?xml version="1.0" encoding="UTF-8"?><xs:nml {NS} src="ha" dst="nas">'
            f'<xs:transaction id="ha_t">{operation}</xs:transaction></xs:nml>'
        )
        async with self._lock:
            try:
                async with asyncio.timeout(30):
                    for attempt in (1, 2):
                        if self._token is None:
                            await self._fetch_token()
                        headers = {
                            "X-Requested-With": "XMLHttpRequest",
                            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                            "csrfpId": self._token,
                        }
                        async with self._session.post(
                            self._broker_url,
                            data=payload.encode(),
                            headers=headers,
                            auth=self._auth,
                            ssl=self._ssl,
                        ) as response:
                            if response.status in (401, 403):
                                self._token = None
                                if attempt == 1:
                                    continue
                                raise ReadyNASError(f"Refused (HTTP {response.status})")
                            if response.status != 200:
                                raise ReadyNASError(f"HTTP {response.status}")
                            body = await response.read()
                        break
                root = ET.fromstring(body.strip())
            except (aiohttp.ClientError, TimeoutError) as err:
                raise ReadyNASError(f"Cannot reach the NAS: {err!r}") from err
            except ET.ParseError as err:
                self._token = None
                raise ReadyNASError(f"Invalid XML: {err}") from err
        result = root.find(".//{*}response")
        if result is None or result.get("status") != "success":
            raise ReadyNASError("The NAS did not report success")
        return root

    async def _get(self, resource_id, resource_type):
        return await self._request(
            f'<xs:get id="ha_g" resource-id="{resource_id}" resource-type="{resource_type}"/>'
        )

    async def get_health(self):
        return parse_health(await self._get("HealthInfo", "Health_Collection"))

    async def get_volumes(self):
        return parse_volumes(await self._get("Volumes", "Volume_Collection"))

    async def get_system_info(self):
        return parse_system_info(await self._get("SystemInfo", "SystemInfo"))

    async def get_disks(self):
        return parse_disks(await self._get("DiskEnclosure", "DiskEnclosure_Collection"))

    async def get_status_flags(self):
        return parse_status_flags(
            await self._get("SystemStatusForAdminGui", "SystemStatusForGui")
        )

    async def get_fan_mode(self):
        element = (await self._get("FanConfig", "System")).find(".//FanConfig")
        return None if element is None else element.get("mode")

    async def set_fan_mode(self, mode):
        if mode not in FAN_MODES:
            raise ValueError(f"Invalid fan mode: {mode}")
        await self._request(
            '<xs:set id="ha_s" resource-id="FanConfig" resource-type="System">'
            f'<FanConfig mode="{mode}"/></xs:set>'
        )

    async def shutdown_nas(self):
        await self._request(
            '<xs:custom id="ha_c" name="Halt" resource-id="Shutdown" resource-type="System">'
            '<Shutdown halt="true" fsck="false"/></xs:custom>'
        )


def _number(value, cast=int):
    try:
        return cast(value)
    except (TypeError, ValueError):
        return None


def _sensor(element, value_tag):
    if element is None:
        return {}
    return {
        "value": _number(element.findtext(value_tag)),
        "status": element.findtext("status"),
        "normal_min": _number(element.get("normal-min")),
        "normal_max": _number(element.get("normal-max")),
    }


def parse_health(root):
    return {
        "fan": _sensor(root.find(".//Fan"), "fan_speed"),
        "cpu": _sensor(root.find(".//Temperature"), "temp_value"),
        "disks": [
            {
                "id": disk.get("resource-id"),
                "bay": _number(disk.findtext("device_id")),
                "model": disk.findtext("disk_model", "Unknown"),
                "temperature": _number(disk.findtext("disk_temperature")),
                "capacity": _number(disk.findtext("disk_capacity")),
                "status": disk.findtext("disk_status", "Unknown"),
            }
            for disk in root.findall(".//Enclosure_Health/Disk")
        ],
    }


def parse_disks(root):
    """Return disk details keyed by device name (sda, sdb...)."""
    return {
        disk.get("resource-id"): {
            "serial": disk.get("Serial"),
            "firmware": disk.get("FirmwareVersion"),
            "rpm": _number(disk.get("RPM")),
            "ata_errors": _number(disk.get("ATAError")),
            "disk_state": disk.get("DiskState"),
            "slot": disk.get("SlotName"),
            "interface": disk.get("HardwareInterface"),
            "pool": disk.get("PoolName"),
        }
        for disk in root.findall(".//Disk_Collection/Disk")
        if disk.get("Present") != "0"
    }


def parse_volumes(root):
    volumes = []
    for volume in root.findall(".//Volume"):
        props = volume.find("Property_List")
        if props is None:
            continue

        def gib(tag):
            kib = _number(props.findtext(tag), float)
            return None if kib is None else round(kib / KIB_PER_GIB, 2)

        capacity = _number(props.findtext("Capacity"), float)
        used = _number(props.findtext("DataUsedKB"), float)
        encryption = props.find("Encryption")
        volumes.append(
            {
                "name": props.findtext("Volume_Name", "Unknown"),
                "raid_level": props.findtext("RAID_Level", "Unknown"),
                "health": props.findtext("Health", "Unknown"),
                "capacity_gb": gib("Capacity"),
                "free_gb": gib("Free"),
                "used_gb": gib("DataUsedKB"),
                "used_percentage": (
                    round(100 * used / capacity, 1) if capacity and used is not None else None
                ),
                "snapshots_gb": gib("UsedBySnapShotKB"),
                "metadata_used_gb": gib("MetadataUsedKB"),
                "unallocated_gb": gib("UnallocatedKB"),
                "read_only": props.findtext("Read_Only") == "1",
                "checksum": props.findtext("Checksum") == "on",
                "encryption_enabled": encryption is not None and encryption.get("enabled") == "1",
                "auto_expand": props.findtext("AutoExpand") == "on",
                "quota_enabled": props.findtext("Quota") == "on",
                "resilver_progress": _number(props.findtext("ResilverProgress"), float),
                "resilver_time_remaining_min": _number(
                    props.findtext("ResilverTimeRemainingInMinutes"), float
                ),
                "raid_configs": [
                    {
                        "level": raid.get("LEVEL", "Unknown"),
                        "id": raid.get("ID", "Unknown"),
                        "disks": [disk.get("resource-id") for disk in raid.findall("Disk")],
                    }
                    for raid in volume.findall(".//RAID")
                ],
            }
        )
    return volumes


def parse_system_info(root):
    info = root.find(".//SystemInfo/Model/..")
    if info is None:
        raise ReadyNASError("No SystemInfo in the response")
    text = info.findtext
    return {
        "model": text("Model", "Unknown"),
        "firmware_name": text("Firmware_Name", "Unknown"),
        "firmware_version": text("Firmware_Version", "Unknown"),
        "serial_number": text("Serial", "Unknown"),
        "uptime": _number(text("System_Uptime")),
        "mac_addresses": [m.strip() for m in text("MAC_Address", "").split(",") if m.strip()],
        "memory_mb": _number(text("Memory")),
        "cpu_count": _number(text("CPU_Number")),
        "firmware_time": _number(text("Firmware_Time")),
        "antivirus_version": text("Anti-Virus-Def-Version"),
        "antivirus_updated": _number(text("Anti-Virus-Last-Updated")),
        "safe_mode": text("Safe_Mode") == "1",
        "os_root_corrupt": text("OS_Root_Corrupt") == "1",
        "read_only_volumes": _number(text("Read-Only-Data-Volumes")),
    }


def parse_status_flags(root):
    return {
        "firmware_update": _number(root.findtext(".//FirmwareUpdateFlag")),
        "firmware_reset": _number(root.findtext(".//FirmwareResetFlag")),
    }
