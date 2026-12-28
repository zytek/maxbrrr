"""Read-only firmware probes. Keep versions and driver families, never device identities."""

import json
import re
import socket
import struct
import sys
import xml.etree.ElementTree as ET
from array import array
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from .domain import Value

_FIELDS = re.compile(
    r"firmware_(?:bios_(?:date|release|vendor|version)|ec_release|cpu_microcode|"
    r"gpu_[0-9]+_(?:vbios|gsp)|nic_[0-9]+_(?:driver|version|option_rom)|"
    r"(?:nvme|scsi|rdma|embedded_controller|uefi|system|thunderbolt|dock|tpm|bmc)_[0-9]+_version)"
)
_PLUGINS = {
    "thunderbolt": "thunderbolt",
    "dell_dock": "dock",
    "tpm": "tpm",
    "redfish": "bmc",
    "uefi_capsule": "uefi",
    "uefi_capsule_ux": "uefi",
}


def approved(key: str) -> bool:
    return _FIELDS.fullmatch(key) is not None


def valid(key: str, value: object) -> bool:
    if not approved(key):
        return False
    if value is None:
        return True
    if not isinstance(value, str) or re.search(
        r"sk-|hf_|bearer|serial|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}|(?:[a-f0-9]{2}-){5}[a-f0-9]{2}|^[a-f0-9]{12}$|[a-f0-9]{24,}",
        value,
        re.IGNORECASE,
    ):
        return False
    if key == "firmware_bios_vendor":
        return bool(re.fullmatch(r"[a-zA-Z][a-zA-Z0-9 .,+()-]{0,95}", value))
    if key.endswith("_driver"):
        return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,31}", value))
    if key == "firmware_bios_date":
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value))
    return bool(re.fullmatch(r"(?=.*[0-9])[A-Za-z0-9_][A-Za-z0-9.+_-]{0,79}", value))


def _revision(raw: str) -> str | None:
    # Drivers may append board-specific identifiers, build dates or file paths.
    value = raw.split(maxsplit=1)[0].split("(")[0] if raw.strip() else ""
    return value if valid("firmware_bios_version", value) else None


def _nic(name: str) -> tuple[str, str, str]:
    """Linux SIOCETHTOOL / ETHTOOL_GDRVINFO. No external executable required."""
    if sys.platform != "linux" or len(name.encode()) >= 16:
        return "", "", ""
    import fcntl

    # Fixed UAPI struct ethtool_drvinfo. The kernel writes the pointed-to buffer.
    buf = array("B", bytes(256))
    struct.pack_into("I", buf, 0, 3)
    args = struct.pack("16sP16x", name.encode(), buf.buffer_info()[0])
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            fcntl.ioctl(sock, 0x8946, args)
    except OSError:
        return "", "", ""

    def field(offset: int):
        return buf[offset : offset + 32].tobytes().partition(b"\0")[0].decode("ascii", "replace")

    return field(4), field(68), field(132)


def _controllers(raw: str) -> list[tuple[str, str]]:
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError):
        return []
    devices = payload.get("Devices") if isinstance(payload, dict) else None
    result = []
    for device in devices if isinstance(devices, list) else []:
        if not isinstance(device, dict) or not isinstance(device.get("Plugin"), str):
            continue
        category = _PLUGINS.get(device["Plugin"])
        if category == "uefi":
            category = {
                "Embedded Controller": "embedded_controller",
                "System Firmware": "system",
            }.get(str(device.get("Name")), "uefi")
        value = device.get("Version")
        if category and isinstance(value, str) and (revision := _revision(value)):
            result.append((category, revision))
    return result


def collect(
    read: Callable[[Path], str],
    probe: Callable[..., str],
    gpu_count: int,
    root: Path = Path("/sys/class"),
) -> dict[str, Value]:
    data: dict[str, Value] = {}
    dmi = root / "dmi/id"
    for field in ("bios_vendor", "bios_version", "bios_release", "ec_firmware_release"):
        key = "firmware_" + ("ec_release" if field == "ec_firmware_release" else field)
        raw = read(dmi / field)
        data[key] = raw if valid(key, raw) else None
    try:
        data["firmware_bios_date"] = (
            datetime.strptime(read(dmi / "bios_date"), "%m/%d/%Y").date().isoformat()
        )
    except ValueError:
        data["firmware_bios_date"] = None
    data["firmware_cpu_microcode"] = _revision(
        read(root.parent / "devices/system/cpu/cpu0/microcode/version")
    )
    if gpu_count:
        try:
            gpus = ET.fromstring(probe("nvidia-smi", "-q", "-x")).findall("gpu")
        except (ET.ParseError, ValueError):
            gpus = []
        for i in range(gpu_count):
            for field, tag in (("vbios", "vbios_version"), ("gsp", "gsp_firmware_version")):
                raw = gpus[i].findtext(tag) if len(gpus) == gpu_count else None
                data[f"firmware_gpu_{i}_{field}"] = _revision(raw or "")
    nics = []
    for path in (root / "net").glob("*"):
        if (path / "device").exists():
            driver, fw, rom = _nic(path.name)
            if not valid("firmware_nic_0_driver", driver):
                driver = ""
            nics.append((driver, _revision(fw) or "", _revision(rom) or ""))
    for i, (driver, fw, rom) in enumerate(sorted(nics)):
        data[f"firmware_nic_{i}_driver"] = driver or None
        data[f"firmware_nic_{i}_version"] = fw or None
        if rom:
            data[f"firmware_nic_{i}_option_rom"] = rom
    components = []
    for kind, pattern, fields in (
        ("nvme", "nvme/nvme*", ("firmware_rev",)),
        ("scsi", "scsi_host/host*", ("fwrev", "version_fw", "fw_version", "firmware_revision")),
        ("rdma", "infiniband/*", ("fw_ver",)),
    ):
        for path in root.glob(pattern):
            for field in fields:
                if raw := read(path / field):
                    if revision := _revision(raw):
                        components.append((kind, revision))
                    break
    components.extend(
        _controllers(
            probe(
                "fwupdmgr",
                "get-devices",
                "--json",
                "--no-unreported-check",
                "--no-metadata-check",
                "--no-remote-check",
            )
        )
    )
    counts: dict[str, int] = {}
    for kind, revision in sorted(components):
        index = counts.get(kind, 0)
        data[f"firmware_{kind}_{index}_version"] = revision
        counts[kind] = index + 1
    return data
