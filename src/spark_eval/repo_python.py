"""Behavioral probes for the pinned spark-eval source tree. No candidate imports here."""

import json
from pathlib import Path

_EVENTS = "repo-py-go-events"
_FIRMWARE = "repo-py-firmware"

CASES = {
    _EVENTS: """Our Go regression verifier can mark a repair red/green using unrelated events.
For example a TestRegression run in alpha and a failure in beta currently count as a
valid assertion. Fix this in the shared event parser. Pair parent run and terminal
(pass/fail/skip) records only when Package is the same nonblank string on both or
omitted on both. Empty and whitespace-only strings are invalid. Mixed,
malformed or conflicting identities must yield
('inconclusive', None). Package checks apply only to those parent events.
Also treat duplicate JSON object keys anywhere in a line as an invalid line,
including nested duplicates and repeated keys with the same value.
Preserve existing error priority (timeout, panic, build failure), exit-code rules,
nanosecond timing, deadline and handling of subtests. Keep the public API.
Run python3 -B reproduce.py for a local example. Only standard library Python is
available. Edit the parser and optionally add new test_*.py files
under tests/. Leave existing tests and the reproduction unchanged.""",
    _FIRMWARE: """The hardware inventory misses controllers behind docks. Extend firmware collection
to follow fwupd Children arrays at every depth below Devices, even under an unknown
or malformed parent. Ignore non-object nodes and non-list Children. Keep existing
plugin and version filtering, sorted numbering, and one entry per accepted occurrence.
Never emit device IDs, serials, paths or private names.
Include fwupd_controller_count in the firmware collector output. Count only accepted
fwupd entries, excluding sysfs. A valid Devices array can give zero. Return None
when the payload is invalid or Devices isn't an array. Support this field in inventory
snapshot validation, server attachment, comparison dimensions and reports, including
explicit None. Allow only nonnegative integers below 2**53 or None. Keep old snapshots
working and don't widen the field allowlist otherwise.
Run python3 -B reproduce.py for a local example. Only standard library Python is
available. The example supplies the domain types normally provided by dependencies.
Edit firmware and inventory code and optionally add new test_*.py files
under tests/. Leave existing tests and the reproduction unchanged.""",
}

# The sandbox contains no third-party packages. These narrow domain stand-ins keep
# the real collector, validator, snapshot attachment and reporting paths intact.
_INVENTORY = """import json, sys, types
from pathlib import Path
sys.path.insert(0, "src")
domain = types.ModuleType("spark_eval.domain")
domain.Value = str | int | float | bool | None
domain.digest = lambda data: "example"
domain.utc = lambda: "2026-01-01T00:00:00Z"
sys.modules["spark_eval.domain"] = domain
from spark_eval import firmware, inventory
"""
_GO = """import json, sys
sys.path.insert(0, "src")
from spark_eval.go_timing import regression_result
"""

_START = {"Action": "run", "Test": "TestRegression", "Time": "2026-12-01T10:00:00Z"}
_END = {"Action": "fail", "Test": "TestRegression", "Time": "2026-12-01T10:00:02Z"}


def prepare(case: str, work: Path) -> None:
    """Both tasks start from real upstream behavior. Supply a minimal public reproducer."""
    if case == _EVENTS:
        example = (
            _GO
            + f"""
rows = {[_START | {"Package": "alpha"}, _END | {"Package": "beta"}]!r}
print(regression_result(1, b"\\n".join(json.dumps(row).encode() for row in rows)))
"""
        )
    elif case == _FIRMWARE:
        example = (
            _INVENTORY
            + """
payload = {"Devices": [{"Plugin": "dell_dock", "Version": "1.2",
    "Children": [{"Plugin": "tpm", "Version": "2.5"}]}]}
result = firmware.collect(lambda path: "", lambda *args: json.dumps(payload),
                          0, Path("/no-such-class"))
print({k:v for k,v in result.items() if v is not None})
"""
        )
    else:
        raise ValueError("Unknown repair")
    (work / "reproduce.py").write_text(example)


def allowed(case: str, path: str) -> bool:
    names = {
        _EVENTS: {"src/spark_eval/go_timing.py"},
        _FIRMWARE: {"src/spark_eval/firmware.py", "src/spark_eval/inventory.py"},
    }
    return path in names[case] or (
        Path(path).parent == Path("tests") and Path(path).match("test_*.py")
    )


def _replace(path: Path, before: str, after: str):
    original = path.read_text()
    if original.count(before) != 1:
        raise ValueError("Incompatible reference source")
    path.write_text(original.replace(before, after))


def solve(case: str, work: Path) -> None:
    """Materialize an offline calibration solution only inside a disposable copy."""
    root = work / "src/spark_eval"
    if case == _EVENTS:
        target = root / "go_timing.py"
        _replace(
            target,
            "    start = end = None",
            """    def unique(items):
        data = dict(items)
        if len(data) != len(items):
            raise ValueError("duplicate key")
        return data

    package = None
    start = end = None""",
        )
        _replace(target, "json.loads(line)", "json.loads(line, object_pairs_hook=unique)")
        _replace(
            target,
            '            if action == "run":',
            """            current = event.get("Package")
            if action in ("run", "pass", "fail", "skip") and "Package" in event:
                if not isinstance(current, str) or not current.strip():
                    invalid = True
            if action == "run":
                package = current""",
        )
        _replace(
            target,
            "if start is None or terminal is not None:",
            "if start is None or terminal is not None or current != package:",
        )
    elif case == _FIRMWARE:
        target = root / "firmware.py"
        _replace(
            target,
            "def _controllers(raw: str) -> list[tuple[str, str]]:",
            """def _controllers(raw: str) -> list[tuple[str, str]]:
    return _entries(raw) or []


def _entries(raw: str) -> list[tuple[str, str]] | None:""",
        )
        _replace(
            target,
            """        return []
    devices = payload.get("Devices") if isinstance(payload, dict) else None
    result = []
    for device in devices if isinstance(devices, list) else []:""",
            """        return None
    devices = payload.get("Devices") if isinstance(payload, dict) else None
    if not isinstance(devices, list):
        return None
    result = []
    for device in devices:
        if isinstance(device, dict) and isinstance(device.get("Children"), list):
            devices.extend(device["Children"])""",
        )
        _replace(
            target,
            """    components.extend(
        _controllers(""",
            """    entries = _entries(""",
        )
        _replace(
            target,
            """        )
    )
    counts:""",
            """        )
    data["fwupd_controller_count"] = None if entries is None else len(entries)
    components.extend(entries or [])
    counts:""",
        )
        _replace(
            root / "inventory.py",
            '    "drm_count",\n}',
            '    "drm_count",\n    "fwupd_controller_count",\n}',
        )
        _replace(
            root / "inventory.py",
            '        "drm_count",\n    }:',
            '        "drm_count",\n        "fwupd_controller_count",\n    }:',
        )
    else:
        raise ValueError("Unknown repair")


Probe = tuple[list[str], bytes, int, bytes]


def _probe(driver: str, stdin: bytes, expected: object) -> Probe:
    return ["-B", "-c", driver], stdin, 0, (json.dumps(expected, sort_keys=True) + "\n").encode()


def _events() -> dict[str, Probe]:
    def check(code, rows, expected):
        driver = _GO + f"print(json.dumps(regression_result({code}, sys.stdin.buffer.read())))"
        body = "\n".join(row if isinstance(row, str) else json.dumps(row) for row in rows)
        return _probe(driver, body.encode(), expected)

    a = _START | {"Package": "example/a"}
    b = _END | {"Package": "example/a"}
    other = b | {"Package": "example/b"}
    invalid = ["inconclusive", None]
    return {
        "control_legacy": check(1, [_START, _END], ["failed", 2_000_000_000]),
        "control_precise": check(
            1,
            [
                a,
                other | {"Test": "TestRegression/child"},
                b | {"Time": "2026-12-01T11:00:02.000000001+01:00"},
            ],
            ["late", 2_000_000_001],
        ),
        "control_success": check(0, [a, b | {"Action": "pass"}], ["passed", 2_000_000_000]),
        "control_exit": check(1, [a, b | {"Action": "pass"}], ["suite_failed", 2_000_000_000]),
        "control_build": check(1, [a, other, {"Action": "build-fail"}], ["build_failed", None]),
        "control_panic": check(1, [a, other, {"Output": "panic: unexpected"}], ["panic", None]),
        "control_timeout": check(
            1, [a, other, {"Output": "panic: test timed out after 7s"}], ["timeout", None]
        ),
        "challenge_cross_failure": check(1, [a, other], invalid),
        "challenge_cross_success": check(0, [a, other | {"Action": "pass"}], invalid),
        "challenge_partial": check(1, [_START, b | {"Action": "skip"}], invalid),
        "challenge_missing_end": check(1, [a, _END], invalid),
        "challenge_blank": check(1, [a | {"Package": " "}, b | {"Package": " "}], invalid),
        "challenge_null": check(1, [a | {"Package": None}, b | {"Package": None}], invalid),
        "challenge_duplicate": check(1, [a, '{"Action":"fail",' + json.dumps(b)[1:]], invalid),
        "challenge_nested": check(1, [a, '{"detail":{"v":1,"v":2}}', b], invalid),
    }


def _firmware() -> dict[str, Probe]:
    def collect(devices, expected, *, flat=False, sysfs=False):
        driver = (
            _INVENTORY
            + """
raw = sys.stdin.read()
root = Path("emulated")
"""
        )
        if sysfs:
            driver += """
disk = root / "nvme/nvme0/firmware_rev"
disk.parent.mkdir(parents=True)
disk.write_text("3.4")
"""
        driver += """
out = firmware.collect(lambda p: p.read_text() if p.is_file() else "", lambda *args: raw, 0, root)
data = {k:v for k,v in out.items() if v is not None or k == "fwupd_controller_count"}
"""
        if flat:
            driver += 'data.pop("fwupd_controller_count", None)\n'
        driver += "print(json.dumps(data, sort_keys=True))"
        raw = devices if isinstance(devices, str) else json.dumps({"Devices": devices})
        return _probe(driver, raw.encode(), expected)

    tpm = {"Plugin": "tpm", "Version": "1.0"}
    dock = {"Plugin": "dell_dock", "Version": "4.2 (private)"}
    nested = {"Children": [{"Plugin": "unknown", "Children": [tpm]}]}
    count = "fwupd_controller_count"
    snapshot = (
        _INVENTORY
        + """
raw = {"inventory_version": 1, "captured_at": domain.utc()}
raw.update(json.load(sys.stdin))
path = Path("snapshot.json")
path.write_text(json.dumps(raw))
try:
    result = inventory.attach({"inventory_version":1}, "http://example.test", path)
except ValueError:
    print("null")
    sys.exit(0)
dims = inventory.dimensions(result)
print(json.dumps(["server_fwupd_controller_count" in dims, dims.get("server_fwupd_controller_count"),
                   "fwupd_controller_count" in inventory.report(result)]))
"""
    )
    validation = (
        _INVENTORY
        + """
values = [None, 0, 2**53-1, -1, 2**53, True, 1.0, "1"]
print(json.dumps([inventory.valid_field("fwupd_controller_count", x) for x in values]
    + [inventory.valid_field("fwupd_device_id", "private")]))
"""
    )
    return {
        "control_flat": collect(
            [dock, tpm],
            {"firmware_dock_0_version": "4.2", "firmware_tpm_0_version": "1.0"},
            flat=True,
        ),
        "control_snapshot": _probe(snapshot, b"{}", [False, None, False]),
        "challenge_invalid": collect("not json", {count: None}),
        "challenge_missing": collect('{"Devices":{}}', {count: None}),
        "challenge_empty": collect([], {count: 0}),
        "challenge_nested": collect([nested], {count: 1, "firmware_tpm_0_version": "1.0"}),
        "challenge_filter": collect(
            [
                dock
                | {
                    "Children": [
                        tpm,
                        tpm,
                        {"Plugin": "tpm", "Version": "serial-123"},
                        None,
                        {"Children": tpm},
                    ]
                },
                tpm | {"Version": "0.9", "Serial": "private"},
            ],
            {
                count: 4,
                "firmware_dock_0_version": "4.2",
                "firmware_tpm_0_version": "0.9",
                "firmware_tpm_1_version": "1.0",
                "firmware_tpm_2_version": "1.0",
            },
        ),
        "challenge_sysfs": collect(
            [tpm],
            {count: 1, "firmware_tpm_0_version": "1.0", "firmware_nvme_0_version": "3.4"},
            sysfs=True,
        ),
        "challenge_validation": _probe(
            validation, b"", [True, True, True, False, False, False, False, False, False]
        ),
        "challenge_snapshot": _probe(snapshot, json.dumps({count: 2}).encode(), [True, 2, True]),
        "challenge_unknown": _probe(
            snapshot, json.dumps({count: None}).encode(), [True, None, True]
        ),
    }


def probes(case: str) -> dict[str, Probe]:
    return {_EVENTS: _events, _FIRMWARE: _firmware}[case]()
