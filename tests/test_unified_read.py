"""Unified read tests use simulated devices and never enumerate real serial ports."""

import json

import pytest
from device import Device, MockLease

from cyclo_ai.dynamixel import reading
from cyclo_ai.tools import Tools

LIVE = {"dryRun": False, "confirmed": True}
WIRE = {"baud": 57600, "protocol": 2}


def rig(*ports, env=None, ids=(1, 2)):
    tools = Tools(
        env or {}, lease=MockLease, ports=lambda: [{"path": p, "product": "U2D2"} for p in ports]
    )
    device = Device(tools.reg, tools.reg.candidates(1200)[0], ids=ids)
    tools.connect = device.connect
    return tools, device


def read(tools, **args):
    return tools.call("dynamixel_read", {**LIVE, **args})


def test_preview_includes_discovery_and_validates_before_io():
    tools, d = rig()
    tools.ports = tools.lease = lambda *args: pytest.fail("Unexpected discovery or lease")
    r = read(tools, dryRun=True, items=["LED"])
    assert not r["executed"] and r["discoveryRequired"] and r["plan"]["broadcastPing"]
    r = read(tools, dryRun=True, ids=[2], port="COM5", **WIRE, address=0, length=1024)
    assert not r["discoveryRequired"] and len(r["packets"]) == 2
    for args in (
        {"port": "COM5", "ids": [1], "address": 65535, "length": 2},
        {"protocol": 1, "address": 255, "length": 2},
        {"target": "motor1", "items": ["LED"]},
        {"items": ["LED"], "confirmed": False},
        {"items": ["LED"], "protocol": 2, "ids": [253]},
    ):
        with pytest.raises(ValueError):
            read(tools, **args)
    assert not d.opens


def test_discover_then_reuse_ready_without_opening_other_ports():
    tools, d = rig("COM10")
    r = read(tools, items=["LED"], **WIRE)
    assert r["complete"] and [row["target"] for row in r["devices"]] == ["motor1", "motor2"]
    assert d.broadcasts == [(57600, 2)]
    tools.ports = lambda: pytest.fail("The session already has both targets")
    opens = d.opens
    r = read(tools, ids=[2, 1], items=["LED", "Torque Enable", "Present Position"])
    assert r["complete"] and r["instruction"] == "syncRead" and r["batchCount"] == 2
    assert [row["id"] for row in r["devices"]] == [2, 1]
    assert r["devices"][0]["items"]["LED"]["address"] == 65
    assert read(tools, items=["LED"])["complete"]
    assert d.opens == d.closes == opens + 2 and not d.writes


def test_ambiguous_id_and_multiple_buses():
    tools, d = rig("COM4", "COM5", ids=[1])
    with pytest.raises(ValueError, match="Ambiguous ID"):
        read(tools, ids=[1], items=["LED"], **WIRE)
    assert d.opens == 2
    with pytest.raises(ValueError, match="Ambiguous ID"):
        read(tools, ids=[1], items=["LED"])
    assert d.opens == 2
    r = read(tools, port="COM4", ids=[1], items=["LED"])
    assert r["complete"] and len(r["devices"]) == 1 and d.opens == 3
    assert {row["port"] for row in read(tools, items=["LED"])["devices"]} == {"COM4", "COM5"}
    assert d.opens == d.closes == 5


def test_missing_id_and_invalid_item_preserve_observations():
    tools, d = rig("COM6")
    key = "Secondary(Shadow) ID"
    d.set(key, 1, 2)
    r = read(tools, ids=[1, 2, 3], items=["Absent", key], **WIRE)
    assert r["outcome"] == "partial" and not r["complete"] and len(r["errors"]) == 3
    assert tools.session.describe("motor1")["knownSecondaryListeners"] == ["motor2"]
    errors = [e["error"] for e in r["errors"] if "item" in e]
    assert len(errors) == 2 and all("Check the Control Table for this model" in e for e in errors)
    opens = d.opens
    r = read(tools, dryRun=True, items=["Absent"])
    assert r["errors"] and not r["items"] and r["outcome"] == "failed"
    assert read(tools, items=["Absent"])["outcome"] == "failed"
    assert d.opens == opens


def test_discovery_failure_does_not_resolve_numeric_id_from_partial_scan():
    tools, d = rig("COM4", "COM5")

    def connect(port, *args):
        if port == "COM5":
            raise OSError("No access")
        return d.connect(port, *args)

    tools.connect = connect
    r = read(tools, ids=[1], items=["LED"], **WIRE)
    assert r["outcome"] == "failed" and not r["devices"] and r["errors"]
    assert d.opens == d.closes == 1


def test_unregistered_raw_publishes_only_identified_devices():
    tools, d = rig()
    r = read(tools, ids=[1, 2], port="COM4", **WIRE, address=64, length=2)
    assert r["complete"] and r["instruction"] == "syncRead"
    assert [d["target"] for d in r["devices"]] == ["motor1", "motor2"]
    assert not tools.session.target("motor1")["addressingVerified"]
    assert d.opens == 1
    r = read(tools, targets=["motor1", "motor2"], address=64, length=2, synchronized=False)
    assert r["instruction"] == "read" and r["batchCount"] == 2
    assert r["devices"][0]["items"]["raw"]["bytes"] == [0, 0]


def test_protocol2_unknown_configured_target_uses_ping_identity(tmp_path):
    policy = tmp_path / "operator.json"
    cfg = dict(port="COM4", id=1, **WIRE, model=65001, firmware=52)
    policy.write_text(json.dumps({"targets": {"controller": cfg}}))
    tools, d = rig(env={"CYCLO_PRODUCTS_CONFIG": str(policy)})
    d.target["model"] = 65001
    r = read(tools, targets=["controller"], address=64, length=1)
    assert r["complete"] and r["identities"][0]["modelNumber"] == 65001
    d.target["firmware"] = 53
    r = read(tools, targets=["controller"], address=64, length=1)
    assert not r["complete"] and not r["devices"][0]["items"]
    with pytest.raises(ValueError, match="operator policy"):
        read(tools, ids=[1], port="COM4", address=64, length=1, **WIRE)
    assert d.opens == 2


def test_changed_identity_discards_only_its_data():
    tools, d = rig("COM3")
    read(tools, items=["LED"], **WIRE)
    ping = d.ping
    calls = []

    def changed(i):
        calls.append(i)
        reply = ping(i)
        if i == 2 and calls.count(i) > 1:
            reply.update(modelNumber=65001)
        return reply

    d.ping = changed
    r = read(tools, items=["LED"])
    assert r["outcome"] == "partial" and r["devices"][0]["items"]["LED"]["id"] == 1
    assert r["devices"][1]["items"] == {}


def test_partial_packet_errors_and_uncertain_close():
    tools, d = rig("COM3")
    read(tools, items=["LED"], **WIRE)
    sync = d.sync_read

    def partial(ids, a, n):
        if a == 65:
            raise RuntimeError("Device status error")
        return sync(ids, a, n)

    d.sync_read = partial
    r = read(tools, items=["LED", "Present Position"])
    assert r["outcome"] == "partial" and len(r["errors"]) == 2
    assert all(set(row["items"]) == {"Present Position"} for row in r["devices"])
    d.fail_close = True
    r = read(tools, items=["Present Position"])
    assert r["outcome"] == "failed" and not r["complete"]
    assert not r["closureConfirmed"] and not r["busReservationReleased"]


def test_mixed_models_bulk_and_individual_protocol1_reads():
    tools, d = rig()
    xl = Device(tools.reg, tools.reg.candidates(350)[0], ids=[3])
    tools.session.targets.update(
        {
            n: dict(device.target, id=i, revision=0, status="ready")
            for n, device, i in (("x", d, 1), ("xl", xl, 3))
        }
    )
    assignments = {1: d, 3: xl}
    old_ping = d.ping

    def connect(port, *args):
        for device in (d, xl):
            device.connect(port, *args)
        return d

    tools.connect = connect
    d.ping = lambda i: old_ping(i) if i == 1 else xl.ping(i)
    old_read = d.read
    d.read = lambda i, a, n: old_read(i, a, n) if i == 1 else xl.read(i, a, n)

    def bulk(entries):
        return [{"id": e["id"], "bytes": d.read(e["id"], e["address"], e["size"])} for e in entries]

    d.bulk_read = bulk
    r = read(tools, items=["LED"])
    assert r["complete"] and r["instruction"] == "bulkRead"
    for row in r["devices"]:
        assert row["items"]["LED"]["address"] == assignments[row["id"]].rows["LED"]["address"]
    ax = Device(tools.reg, tools.reg.candidates(12)[0], ids=[1, 2])
    tools.session.targets = {
        f"a{i}": dict(ax.target, id=i, revision=0, status="ready") for i in (1, 2)
    }
    tools.connect = ax.connect
    r = read(tools, items=["LED"])
    assert r["instruction"] == "read" and r["batchCount"] == 2 and r["complete"]


def test_single_wide_item_is_split_and_overlap_is_merged():
    fields = {"wide": {"address": 15, "width": 1024}, "overlap": {"address": 25, "width": 2}}
    assert reading.spans(fields, 2) == [(15, 765), (780, 259)]


def test_keep_known_id_when_discovery_cannot_find_an_adapter():
    tools, d = rig()
    assert read(tools, port="COM6", ids=[1], items=["LED"], **WIRE)["complete"]
    r = read(tools, ids=[1, 2], items=["LED"])
    assert r["outcome"] == "partial" and r["errors"][0]["ids"] == [2]
    assert [x["id"] for x in r["devices"]] == [1]
    assert "items" not in r and d.opens == 3


def test_successful_bus_survives_other_bus_discovery_failure():
    tools, d = rig("COM4", "COM5")

    def connect(port, *args):
        if port == "COM5":
            raise OSError("Unavailable")
        return d.connect(port, *args)

    tools.connect = connect
    r = read(tools, items=["LED"], **WIRE)
    assert r["outcome"] == "partial" and r["errors"][0]["port"] == "COM5"
    assert {x["port"] for x in r["devices"]} == {"COM4"}


def test_mixed_protocols_with_id253():
    tools, d = rig("COM4", ids=[1])
    ax = Device(tools.reg, tools.reg.candidates(12)[0], ids=[253])
    tools.connect = lambda port, baud, timeout, protocol: (d if protocol == 2 else ax).connect(
        port, baud, timeout, protocol
    )
    r = read(tools, items=["LED"], ids=[253, 1], baud=57600)
    assert r["complete"] and [(v["id"], v["protocol"]) for v in r["devices"]] == [(253, 1), (1, 2)]


def test_changed_protocol_during_discovery_does_not_redirect_read():
    tools, d = rig("COM5", ids=[1])
    original = tools.session.target

    def changed(name):
        target = original(name)
        target["protocol"] = 1
        return target

    tools.session.target = changed
    with pytest.raises(ValueError):
        read(tools, ids=[1], items=["LED"], **WIRE)
    assert d.opens == 1


def test_serial_alias_cannot_bypass_target_permission(tmp_path, monkeypatch):
    from cyclo_ai import tools as tools_module

    policy = tmp_path / "operator.json"
    alias = r"\\.\com4"
    target = dict(port="COM4", id=1, **WIRE, model=1200, firmware=52, allowScan=False)
    policy.write_text(
        json.dumps({"targets": {"denied": target}, "buses": {"alias": {"port": alias}}})
    )
    tools, d = rig(env={"CYCLO_PRODUCTS_CONFIG": str(policy)})

    class Lease(MockLease):
        key = "serial:COM4"

    monkeypatch.setattr(tools_module, "Lease", Lease)
    monkeypatch.setattr(tools_module, "port_binding", lambda port: ("COM4", None, Lease.key))
    tools.lease = Lease
    with pytest.raises(PermissionError):
        read(tools, bus="alias", ids=[1], address=64, length=2, **WIRE)
    assert not d.opens
    r = read(tools, bus="alias", ids=[2], address=64, length=2, **WIRE)
    assert r["complete"] and d.opens == 1


@pytest.mark.parametrize("failure", [False, True])
@pytest.mark.parametrize(
    "first,second", [(WIRE, WIRE), ({}, WIRE), (WIRE, {}), ({"protocol": 2}, {"baud": 57600})]
)
def test_numeric_retry_remains_ambiguous_until_discovery_is_complete(failure, first, second):
    tools, d = rig("COM4", "COM5", ids=[1])
    other = Device(tools.reg, tools.reg.candidates(1200)[0])
    other.target["model"] = 65001

    def connect(port, *args):
        if port == "COM5" and failure:
            raise OSError("Unavailable")
        return (other if port == "COM5" else d).connect(port, *args)

    tools.connect = connect
    for filters in (first, second):
        if failure:
            assert read(tools, ids=[1], items=["LED"], **filters)["outcome"] == "failed"
        else:
            with pytest.raises(ValueError, match="Ambiguous"):
                read(tools, ids=[1], items=["LED"], **filters)
    opens = d.opens
    assert read(tools, ids=[1], items=["LED"], port="COM4", **WIRE)["complete"]
    assert d.opens == opens + 1
