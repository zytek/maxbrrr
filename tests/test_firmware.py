import json

import pytest

from spark_eval import firmware, history, inventory
from spark_eval.domain import Run


def test_firmware_roundtrip(tmp_path, monkeypatch):
    root = tmp_path / "class"

    def put(name, value):
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(value)

    put("dmi/id/bios_vendor", "Vendor Inc.")
    put("dmi/id/bios_version", "GX10DGX.0105.2026.0505.1153")
    put("dmi/id/bios_date", "05/05/2026")
    put("dmi/id/ec_firmware_release", "1.2")
    put("../devices/system/cpu/cpu0/microcode/version", "0xf1")
    put("nvme/nvme0/firmware_rev", "ERFM12.0")
    put("nvme/nvme0/serial", "secret")
    put("scsi_host/host7/version_fw", "16.2.3")
    put("infiniband/private/fw_ver", "28.45.4028")
    put("net/private0/device", "")
    put("net/private1/device", "")
    put("net/lo/address", "secret")

    def nic(name):
        return {
            "private0": ("wifi", "____000000-20261016233029", ""),
            "private1": ("mlx5_core", "28.45.4028 (private)", "2.0"),
        }[name]

    monkeypatch.setattr(firmware, "_nic", nic)

    def probe(*args):
        if args[0] == "nvidia-smi":
            return '<nvidia_smi_log><gpu id="private"><vbios_version>9A.00</vbios_version><gsp_firmware_version>620.85.02</gsp_firmware_version></gpu><gpu><vbios_version>80.01</vbios_version></gpu></nvidia_smi_log>'
        assert args[0:2] == ("fwupdmgr", "get-devices")
        return json.dumps(
            {
                "Devices": [
                    {
                        "Name": "Embedded Controller",
                        "Plugin": "uefi_capsule",
                        "Version": "0x02000006",
                        "Serial": "secret",
                    },
                    {"Name": "private", "Plugin": "uefi_capsule", "Version": "0x00516"},
                    {"Name": "private", "Plugin": "thunderbolt", "Version": "1.0"},
                    {"Name": "private", "Plugin": "unexpected", "Version": "secret1"},
                    {"Plugin": "tpm", "Version": {}},
                    None,
                ]
            }
        )

    data = firmware.collect(inventory.read, probe, 2, root)
    assert data["firmware_bios_date"] == "2026-05-05"
    assert data["firmware_ec_release"] == "1.2"
    assert data["firmware_cpu_microcode"] == "0xf1"
    assert data["firmware_nvme_0_version"] == "ERFM12.0"
    assert data["firmware_scsi_0_version"] == "16.2.3"
    assert data["firmware_rdma_0_version"] == "28.45.4028"
    assert data["firmware_nic_0_version"] == "28.45.4028"
    assert data["firmware_nic_0_option_rom"] == "2.0"
    assert data["firmware_nic_1_version"] == "____000000-20261016233029"
    assert data["firmware_embedded_controller_0_version"] == "0x02000006"
    assert data["firmware_thunderbolt_0_version"] == "1.0"
    assert data["firmware_gpu_0_vbios"] == "9A.00"
    assert data["firmware_gpu_1_vbios"] == "80.01"
    assert data["firmware_gpu_1_gsp"] is None
    assert "private" not in str(data) and "secret" not in str(data)
    snapshot = tmp_path / "spec.json"
    snapshot.write_text(
        json.dumps({"inventory_version": 1, "captured_at": "2026-12-23T12:00:00+00:00", **data})
    )
    attached = inventory.attach({"inventory_version": 1}, "http://example.test", snapshot)
    assert "ERFM12.0" in inventory.report(attached)
    a = Run(
        profile="test",
        engine="generic",
        model="model",
        settings={},
        protocol="speed-v1",
        evaluator="e",
        attempts=[],
        machine=attached,
    )
    b = a.model_copy(deep=True)
    b.machine["server_firmware_nic_0_version"] = "28.45.5000"
    assert "machine.server_firmware_nic_0_version · 28.45.4028 → 28.45.5000" in history.compare(
        a, b
    )


def test_missing_or_unparseable(tmp_path):
    data = firmware.collect(lambda path: "", lambda *args: "malformed", 1, tmp_path)
    assert all(v is None for v in data.values())
    assert firmware._controllers('{"Devices":null}') == []
    assert firmware._controllers("[]") == []


@pytest.mark.parametrize(
    "value",
    [
        "11:22:33:44:55:66",
        "11-22-33-44-55-66",
        "user@private",
        "/path/to/firmware",
        "serial-12",
        "bad\nvalue",
        ["3.4"],
    ],
)
def test_bad_firmware(value):
    assert not inventory.valid_field("firmware_nic_0_version", value)
    assert not inventory.valid_field("firmware_nic_0_serial", "123")


def test_network_driver_query(monkeypatch):
    """Exercise Linux drvinfo field offsets with a fake ioctl and no device access."""
    import ctypes
    import struct

    fcntl = pytest.importorskip("fcntl")
    if firmware.sys.platform != "linux":
        pytest.skip("SIOCETHTOOL is Linux-specific")

    def ioctl(sock, command, args):
        assert command == 0x8946
        name, pointer = struct.unpack("16sP16x", args)
        assert name.rstrip(b"\0") == b"test0"
        assert ctypes.c_uint32.from_address(pointer).value == 3
        for offset, part in (
            (4, b"testdriver"),
            (36, b"driver_version"),
            (68, b"1.0"),
            (100, b"private_bus"),
            (132, b"2.0"),
        ):
            ctypes.memmove(pointer + offset, part, len(part))

    monkeypatch.setattr(fcntl, "ioctl", ioctl)
    assert firmware._nic("test0") == ("testdriver", "1.0", "2.0")

    def denied(*args):
        raise PermissionError

    monkeypatch.setattr(fcntl, "ioctl", denied)
    assert firmware._nic("unavailable") == ("", "", "")
