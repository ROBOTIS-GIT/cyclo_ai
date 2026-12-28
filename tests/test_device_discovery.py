"""Discovery tests with the vendored packet handlers and memory-only devices."""

import json
from threading import Event
from time import monotonic

import pytest
from device import Device, MockLease
from test_sdk_packets import FakePort, api

from cyclo_ai.dynamixel import sdk
from cyclo_ai.dynamixel.bus import Link
from cyclo_ai.dynamixel.cancellation import current
from cyclo_ai.dynamixel.discovery import inspect_plan, scan, scan_plan
from cyclo_ai.dynamixel.registry import Registry
from cyclo_ai.dynamixel.transports import HOST_BAUDS
from cyclo_ai.tools import Tools


@pytest.fixture
def reg():
    return Registry()


def test_discovery_modes_and_explicit_filters(reg):
    quick = scan_plan(reg, {"_preferredBauds": [2000000, 57600]})
    assert quick["bauds"] == [2000000, 57600, 1000000]
    assert quick["protocols"] == [2, 1] and quick["broadcastPing"]
    assert quick["protocol1Ids"] == [1, 2, 3, 4, 5]
    full = scan_plan(reg, {"mode": "full"})
    assert set(full["bauds"]) == reg.bauds & HOST_BAUDS
    assert set(full["skippedBauds"]) == reg.bauds - HOST_BAUDS
    assert full["protocol1Ids"] == list(range(254))
    p1 = scan_plan(reg, {"protocols": [1]})
    assert p1["protocol1Ids"] == [1, 2, 3, 4, 5] and not p1["broadcastPing"]
    explicit = scan_plan(reg, {"ids": [0, 252], "bauds": [9600], "mode": "full"})
    assert explicit["bauds"] == [9600]
    assert explicit["protocol1Ids"] == [0, 252] and not explicit["broadcastPing"]
    with pytest.raises(ValueError, match="253"):
        scan_plan(reg, {"ids": [253], "protocols": [2]})


class BroadcastPort(FakePort):
    """Answer a single broadcast with one or more simulated Protocol 2 devices."""

    scenario = "valid"

    def writePort(self, packet):
        if packet[4] != 254:
            return super().writePort(packet)
        self.sent.append(list(packet))
        for i in {"empty": [], "duplicate": [1, 1], "corrupt": [1, 2]}.get(self.scenario, [1]):
            self.error = 4 if self.scenario == "status" else 0
            if self.scenario == "unknown":
                self.model = 65535
            prior = self.buffer
            self.corrupt = self.scenario == "corrupt" and i == 1
            super().writePort([*packet[:4], i, *packet[5:]])
            self.sent.pop()
            self.buffer = prior + self.buffer
        return len(packet)

    def isPacketTimeout(self):
        return self.scenario != "stuck" and not self.buffer


def wire_scan(reg, monkeypatch, scenario, **options):
    monkeypatch.setattr(api, "PortHandler", BroadcastPort)
    monkeypatch.setattr(BroadcastPort, "scenario", scenario)
    ports = []

    def connect(baud, timeout, protocol):
        c = sdk.Connection(api=api, registry=reg).open("mock", baud, timeout, protocol)
        ports.append(c.port)
        return c

    plan = scan_plan(reg, {"bauds": [57600], "protocols": [2], **options})
    result = scan(reg, Link(connect), plan)
    assert not ports[0].is_using and not ports[0].is_open
    return result, [(frame[4], frame[7]) for frame in ports[0].sent]


def test_broadcast_uses_one_ping_and_checks_firmware(reg, monkeypatch):
    result, packets = wire_scan(reg, monkeypatch, "valid")
    assert packets == [(254, 1), (1, 2)]
    assert result["complete"] and result["devices"][0]["identityComplete"]
    result, packets = wire_scan(reg, monkeypatch, "valid", ids=[1])
    assert result["complete"] and packets == [(1, 1), (1, 2)]


@pytest.mark.parametrize(
    "scenario", ["empty", "duplicate", "corrupt", "status", "unknown", "stuck"]
)
def test_broadcast_empty_damaged_and_timeout(reg, monkeypatch, scenario):
    result, packets = wire_scan(reg, monkeypatch, scenario, budgetMs=100)
    assert packets == [(254, 1)]
    if scenario == "empty":
        assert result["complete"] and not result["devices"]
    elif scenario == "unknown":
        assert result["complete"] and result["devices"][0]["modelNumber"] == 65535
        assert not result["devices"][0]["identityComplete"]
    else:
        assert not result["complete"] and result["errors"] and not result["devices"]


def test_cancel_while_broadcast_waits(reg, monkeypatch):
    stop = Event()
    token = current.set((stop, monotonic() + 5))

    def cancel(self, length):
        stop.set()
        return []

    monkeypatch.setattr(BroadcastPort, "readPort", cancel)
    try:
        with pytest.raises(TimeoutError, match="interrupted"):
            wire_scan(reg, monkeypatch, "stuck")
    finally:
        current.reset(token)


def discover(tools, device, **options):
    tools.connect = device.connect
    args = {
        "action": "scan",
        "port": "mock",
        "ids": [1],
        "bauds": [57600],
        "protocols": [2],
        "dryRun": False,
        "confirmed": True,
        **options,
    }
    return tools.call("dynamixel_device", args)


def test_scoped_rescan_and_replacement(reg):
    tools = Tools({}, lease=MockLease)
    d = Device(reg, reg.candidates(1200)[0], ids=[1, 2])
    first = discover(tools, d, ids=[1, 2], addressingVerified=True)
    assert first["registeredTargets"] == ["motor1", "motor2"]
    assert first["devices"][0]["model"] == d.model["name"]
    memory = d.memory.pop(1)
    assert discover(tools, d)["inactiveTargets"] == ["motor1"]
    assert tools.session.target("motor2")["status"] == "ready"
    d.memory[1] = memory
    assert discover(tools, d)["registeredTargets"] == ["motor1"]
    assert not tools.session.target("motor1")["addressingVerified"]
    replacement = Device(reg, next(m for m in reg.models if m["name"] == "XM430-W350"))
    changed = discover(tools, replacement)
    assert changed["registeredTargets"] == ["motor1_2"]
    assert discover(tools, replacement)["registeredTargets"] == ["motor1_2"]
    assert discover(tools, d, port="mock2")["registeredTargets"] == ["motor1_3"]


def test_reused_serial_path_drops_previous_bus_assertions(reg):
    tools = Tools({}, lease=MockLease)
    d = Device(reg, reg.candidates(1200)[0])
    discover(tools, d, addressingVerified=True, isolatedBus=True)
    assert discover(tools, d)["devices"][0]["configurationSupported"]

    def changed_binding():
        raise RuntimeError("Physical serial binding changed")

    tools.session.target("motor1").update(verify=changed_binding, secondaryId=3)
    result = discover(tools, d)
    assert result["registeredTargets"] == ["motor1"]
    assert not result["devices"][0]["configurationSupported"]
    target = tools.session.target("motor1")
    assert not target["addressingVerified"] and not target["isolatedBus"]
    assert "secondaryId" not in target


def test_no_implicit_address_or_peer_grant(reg):
    tools = Tools({}, lease=MockLease)
    d = Device(reg, reg.candidates(1200)[0], ids=[1, 2])
    r = discover(tools, d, ids=[1, 2], isolatedBus=True)
    assert all(not row["configurationSupported"] for row in r["devices"])
    assert not tools.session.target("motor1")["isolatedBus"]
    unknown = Device(reg, reg.candidates(1070)[0])
    r = discover(tools, unknown)
    assert r["devices"][0]["status"] == "ambiguous" and not r["registeredTargets"]
    assert discover(tools, unknown, catalogId=unknown.model["catalogId"])["registeredTargets"]


def test_partial_scan_preserves_previous_targets(reg):
    tools = Tools({}, lease=MockLease)
    d = Device(reg, reg.candidates(1200)[0])
    discover(tools, d)
    prior = tools.session.target("motor1")
    d.memory.clear()
    d.fail_close = True
    result = discover(tools, d)
    assert not result["complete"] and not result["inactiveTargets"]
    assert tools.session.target("motor1") is prior


def test_changing_catalog_never_leaves_two_active_names(reg):
    tools = Tools({}, lease=MockLease)
    a, b = reg.candidates(1070, 2)
    d = Device(reg, a)
    for model in (a, b, a):
        r = discover(tools, d, catalogId=model["catalogId"], addressingVerified=True)
        ready = [name for name, t in tools.session.targets.items() if t["status"] == "ready"]
        assert ready == r["registeredTargets"] and len(ready) == 1
        assert tools.session.target(ready[0])["catalogId"] == model["catalogId"]


def test_implicit_target_protocol_is_enforced_for_ping(reg):
    d = Device(reg, reg.candidates(1200)[0])
    target = d.target.copy()
    target.pop("protocol")
    assert inspect_plan(reg, target, {"target": "arm"})["protocol"] == 2
    with pytest.raises(ValueError, match="target-specific"):
        inspect_plan(reg, target, {"target": "arm", "protocol": 1})


def test_configured_name_and_permissions_survive_bus_scan(reg, tmp_path):
    d = Device(reg, reg.candidates(1200)[0])
    operator = dict(d.target, port="mock", allowConfigure=False, addressingVerified=False)
    operator.pop("protocol")
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps({"buses": {"bench": {"port": "mock"}}, "targets": {"operator": operator}})
    )
    tools = Tools({"CYCLO_PRODUCTS_CONFIG": str(path)}, lease=MockLease, connect=d.connect)
    args = {
        "action": "scan",
        "bus": "bench",
        "ids": [1],
        "protocols": [2],
        "bauds": [57600],
        "dryRun": False,
        "confirmed": True,
        "addressingVerified": True,
    }
    result = tools.call("dynamixel_device", args)
    assert result["registeredTargets"] == ["operator"]
    target = tools.session.target("operator")
    assert not target["allowConfigure"] and not target["addressingVerified"]
    tools.connect = Device(reg, next(m for m in reg.models if m["name"] == "XM430-W350")).connect
    changed = tools.call("dynamixel_device", args)
    assert not changed["registeredTargets"] and changed["devices"][0]["status"] == "restricted"
    assert tools.session.target("operator") is target
