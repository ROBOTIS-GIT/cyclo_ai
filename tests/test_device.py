"""Device tool contracts and automatic port discovery with simulated actuators."""

import json

import pytest
from device import Device, MockLease

from cyclo_ai.server import TOOLS, validate
from cyclo_ai.tools import Tools

NAME = "dynamixel_device"
LIVE = {"dryRun": False, "confirmed": True}


def call(tools, action, **args):
    return tools.call(NAME, validate(NAME, {"action": action, **args}))


def adapter(path="COM3"):
    return {"path": path, "product": "U2D2", "description": "USB Serial Port"}


def mock(ports, env=None):
    tools = Tools(env or {}, ports=lambda: ports, lease=MockLease)
    device = Device(tools.reg, tools.reg.candidates(1200)[0])
    tools.connect = device.connect
    return tools, device


def test_device_schema():
    assert {t.name for t in TOOLS.tools} == {
        NAME,
        "robotis_source",
        "dynamixel_read_raw",
        "dynamixel_read",
        "dynamixel_write",
        "dynamixel_read_many",
        "dynamixel_write_many",
        "dynamixel_swap_ids",
    }
    for args in (
        {},
        {"action": "select"},
        {"action": "targets", "confirmed": True},
        {"action": "ports", "port": "COM3"},
        {"action": "ping", "id": 1},
        {"action": "ping", "port": "COM3", "target": "a"},
        {"action": "ping", "target": "motor1", "ids": [1]},
        {"action": "scan", "bus": "x", "port": "COM3"},
        {"action": "scan", "target": "x", "addressingVerified": True},
        {"action": "scan", "isolatedBus": True},
        {"action": "scan", "mode": "fast"},
        {"action": "scan", "ids": []},
        {"action": "scan", "protocols": [3]},
        {"action": "scan", "bauds": [57600, 57600]},
        {"action": "scan", "peerIds": [1, 1]},
        {"action": "write", "item": "LED", "target": "m", "value": 1},
    ):
        with pytest.raises(ValueError):
            validate(NAME, args)
    for op in ("select", "select_many", "ping", "scan", "targets", "ports", "registry"):
        with pytest.raises(ValueError, match="Unknown tool"):
            Tools({}).call("dynamixel_" + op, {})


@pytest.mark.parametrize(
    "args",
    [
        {"action": "ports", "confirmed": True},
        {"action": "targets"},
        {"action": "ping", "target": "motor1"},
        {"action": "scan"},
    ],
)
def test_normalized_device_arguments_are_valid(args):
    validated = validate(NAME, args)
    assert validate(NAME, validated) == validated


def test_no_detection_during_preview_or_unauthorized_scan():
    tools, d = mock([])
    tools.ports = lambda: pytest.fail("OS discovery")
    preview = call(tools, "scan")
    assert not preview["executed"] and preview["plan"]["broadcastPing"]
    assert preview["plan"]["bauds"] == [57600, 1000000]
    assert preview["plan"]["protocol1Ids"] == list(range(1, 6))
    full = call(tools, "scan", mode="full")["plan"]
    assert full["protocol1Ids"] == list(range(254))
    assert set(full["bauds"]) | set(full["skippedBauds"]) == tools.reg.bauds
    with pytest.raises(ValueError):
        call(tools, "scan", dryRun=False)
    tools.enabled = False
    with pytest.raises(PermissionError):
        call(tools, "scan", **LIVE)
    assert not call(tools, "targets")["targets"] and not d.opens


def test_auto_scan_skips_generic_serial_then_reads_cached_target():
    generic = {"path": "COM5", "product": "FT232R USB UART", "vid": 0x0403, "pid": 0x6001}
    tools, d = mock([generic, adapter(), adapter()])
    ports = call(tools, "ports", confirmed=True)["ports"]
    assert [p["dynamixelCandidate"] for p in ports] == [False, True, True]
    assert not d.opens
    result = call(tools, "scan", **LIVE)
    assert result["complete"] and result["registeredTargets"] == ["motor1"]
    assert d.broadcasts == [(57600, 2), (1000000, 2)]
    assert d.opens == d.closes == 4
    tools.ports = lambda: pytest.fail("re-enumeration")
    target = call(tools, "targets")["targets"][0]
    assert target["port"] == "COM3" and not target["addressingVerified"]
    assert d.opens == 4
    assert call(tools, "ping", target="motor1", **LIVE)["identities"][0]["id"] == 1
    assert (
        tools.call("dynamixel_read", {"target": "motor1", "item": "LED", **LIVE})["outcome"]
        == "read"
    )
    assert not d.writes
    tools, d = mock([generic])
    with pytest.raises(ValueError, match="No recognized"):
        call(tools, "scan", **LIVE)
    assert not d.opens


def test_automatic_scan_distinguishes_same_id_on_different_ports():
    tools, d = mock([adapter("COM4"), adapter("COM7")])
    args = {"ids": [1], "bauds": [57600], "protocols": [2], **LIVE}
    result = call(tools, "scan", **args)
    assert result["complete"] and not d.broadcasts
    assert {row["port"] for row in result["devices"]} == {"COM4", "COM7"}
    names = {r["port"]: r["target"] for r in result["devices"]}
    assert len(set(names.values())) == 2
    again = call(tools, "scan", **args)
    assert names == {r["port"]: r["target"] for r in again["devices"]}
    assert len(call(tools, "targets")["targets"]) == 2


def test_configured_auto_scan_cannot_expand_bus_grants(tmp_path):
    cfg = tmp_path / "policy.json"
    cfg.write_text(
        json.dumps(
            {
                "allowPortDiscovery": False,
                "buses": {
                    "blocked": {"port": "COM2", "allowScan": False},
                    "bench": {"port": "COM3", "allowConfigure": False},
                },
            }
        )
    )
    tools, d = mock([], {"CYCLO_PRODUCTS_CONFIG": str(cfg)})
    tools.ports = lambda: pytest.fail("operator disallows OS discovery")
    result = call(tools, "scan", ids=[1], protocols=[2], bauds=[57600], **LIVE)
    assert result["complete"] and d.opens == 1
    t = call(tools, "targets")["targets"][0]
    assert t["port"] == "COM3" and not t["allowConfigure"]
    with pytest.raises(PermissionError):
        call(tools, "scan", bus="blocked", **LIVE)
    with pytest.raises(ValueError):
        call(tools, "scan", port="COM2", **LIVE)
    assert d.opens == 1


def test_auto_scan_reports_busy_ports_without_io():
    from cyclo_ai.dynamixel.bus import BusBusy

    tools, d = mock([adapter("COM3"), adapter("COM4")])

    def busy(port):
        raise BusBusy(f"{port} is busy")

    tools.lease = busy
    result = call(tools, "scan", **LIVE)
    assert result["outcome"] == "failed" and result["errorCode"] == "BUS_BUSY"
    assert [e["port"] for e in result["errors"]] == ["COM3", "COM4"]
    assert not result["complete"] and not d.opens


def test_minimum_budget_allows_first_port():
    tools, d = mock([adapter("COM3"), adapter("COM4")])
    result = call(tools, "scan", ids=[1], protocols=[2], bauds=[57600], budgetMs=100, **LIVE)
    assert d.opens and result["devices"][0]["port"] == "COM3"


def ftdi(path, **metadata):
    return {"path": path, "vid": 0x0403, "pid": 0x6014, **metadata}


@pytest.mark.parametrize(
    "port",
    [
        ftdi(
            "/dev/ttyUSB7",
            manufacturer="FTDI",
            product="USB <-> Serial Converter",
            description="USB <-> Serial Converter - USB <-> Serial Converter",
            interface="USB <-> Serial Converter",
        ),
        ftdi("COM17", description="USB Serial Port (COM17)", product=None),
        ftdi("COM56", description="USB Serial Port", product="FT232H"),
        ftdi("/dev/cu.usbserial-example", product="USB Serial Converter", description="n/a"),
        ftdi("COM9", product="FT232H USB UART"),
    ],
)
def test_single_ftdi_serial_candidate(port):
    tools, device = mock([port])
    info = call(tools, "ports", confirmed=True)["ports"][0]
    assert info["dynamixelCandidate"] and info["dynamixelCandidateReason"] == "ftdi-0403-6014"
    assert not device.opens
    result = call(tools, "scan", ids=[1], protocols=[2], bauds=[57600], **LIVE)
    assert result["devices"][0]["port"] == port["path"]
    assert not result["devices"][0]["addressingVerified"]
    assert device.opens == device.closes == 1


def test_reject_unrelated_ports_and_dedicated_ftdi_products():
    ports = [
        {"path": "COM1", "vid": 0x0403, "pid": 0x6001, "description": "USB Serial Port"},
        {"path": "COM2", "vid": 0x1234, "pid": 0x6014, "product": "FT232H"},
        {"path": "COM3", "description": "USB Serial Port"},
        ftdi("COM4", product="FT232H JTAG", description="USB Serial Port (COM4)"),
        ftdi("COM5", product="USB Serial Converter", interface="JTAG"),
        ftdi("COM6", description="USB Serial Port", product="Logic Analyzer"),
        ftdi("COM7", description="n/a", manufacturer="FTDI"),
        ftdi("COM8", description="FT232H - JTAG"),
        ftdi(None, product="USB Serial Converter"),
        ftdi(" ", product="FT232H"),
        ftdi("tcp://bridge.invalid:1234", product="USB Serial Converter"),
        adapter("udp://bridge.invalid:1234"),
    ]
    tools, device = mock(ports)
    listed = call(tools, "ports", confirmed=True)["ports"]
    assert all(
        not row["dynamixelCandidate"] and row["dynamixelCandidateReason"] is None for row in listed
    )
    with pytest.raises(ValueError, match="No recognized"):
        call(tools, "scan", **LIVE)
    assert not device.opens


@pytest.mark.parametrize("reverse", [False, True])
def test_conflicting_descriptions_block_automatic_ftdi_selection(reverse):
    ports = [
        ftdi("COM31", description="USB Serial Port (COM31)"),
        ftdi(r"\\.\COM31", product="JTAG"),
    ]
    tools, device = mock(ports[::-1] if reverse else ports)
    with pytest.raises(ValueError, match="No recognized"):
        call(tools, "scan", **LIVE)
    assert not device.opens


def test_named_adapters_take_priority_over_ftdi_and_windows_aliases():
    ports = [
        ftdi("COM4", product="FT232H"),
        ftdi("COM5", description="USB Serial Port"),
        adapter("COM6"),
        adapter(r"\\.\com6"),
        {"path": "COM7", "product": "USB2DYNAMIXEL"},
        {"path": "COM8", "description": "DYNAMIXEL adapter"},
    ]
    tools, device = mock(ports)
    reasons = [p["dynamixelCandidateReason"] for p in call(tools, "ports", confirmed=True)["ports"]]
    assert reasons == ["ftdi-0403-6014"] * 2 + ["product-name"] * 4
    result = call(tools, "scan", ids=[1], protocols=[2], bauds=[57600], **LIVE)
    assert [row["port"] for row in result["devices"]] == ["COM6", "COM7", "COM8"]
    assert device.opens == 3


def test_multiple_ftdi_paths_require_explicit_selection():
    ports = [ftdi(path, description="USB Serial Port") for path in ("COM11", "com11", r"\\.\COM11")]
    tools, device = mock(ports)
    args = {"ids": [1], "protocols": [2], "bauds": [57600], **LIVE}
    result = call(tools, "scan", **args)
    assert result["devices"][0]["port"] == "COM11" and device.opens == 1
    ports.append(ftdi("COM12", product="USB Serial Converter"))
    with pytest.raises(ValueError, match="COM11, COM12.*port"):
        call(tools, "scan", **args)
    assert device.opens == 1
    tools.ports = lambda: pytest.fail("explicit ports bypass enumeration")
    result = call(tools, "scan", port="COM12", **args)
    assert result["devices"][0]["port"] == "COM12" and device.opens == 2
