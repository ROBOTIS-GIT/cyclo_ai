import asyncio
import json
import os
import threading
from uuid import uuid4

import pytest
from device import Device, MockLease

from cyclo_ai.dynamixel.bus import Lease, windows_port
from cyclo_ai.dynamixel.sdk import TransportClosureError
from cyclo_ai.server import invoke, validate
from cyclo_ai.tools import Tools


def call(tools, op, **kwargs):
    if op in ("ports", "targets", "ping", "scan"):
        kwargs["action"] = op
        op = "device"
    name = "dynamixel_" + op
    return tools.call(name, validate(name, kwargs))


LIVE = dict(confirmed=True, dryRun=False)
QUERY = dict(port="/MOCK-ONLY", ids=[1, 2], bauds=[57600], protocols=[2], **LIVE)


def setup(ids=(1, 2), env=None):
    tools = Tools(env or {}, lease=MockLease)
    d = Device(tools.reg, tools.reg.candidates(1200)[0], ids=ids)
    tools.connect = d.connect
    return tools, d


def register(tools, **kwargs):
    scan = call(tools, "scan", **{**QUERY, "addressingVerified": True, **kwargs})
    return scan["registeredTargets"]


@pytest.mark.parametrize("env", [{"CYCLO_OFFLINE": "1"}, {"CYCLO_PRODUCTS_ENABLE_HARDWARE": "0"}])
def test_offline(env):
    tools, d = setup(env=env)
    tools.ports = lambda: pytest.fail("port enumeration")
    with pytest.raises(PermissionError):
        call(tools, "ports", confirmed=True)
    with pytest.raises(PermissionError):
        call(tools, "scan", **QUERY)
    assert call(tools, "scan", **{**QUERY, "dryRun": True})["executed"] is False
    assert d.opens == 0


def test_read_only(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text(
        json.dumps(
            dict(allowPortDiscovery=False, buses={"test": dict(port="mock", allowConfigure=False)})
        )
    )
    tools, d = setup(env={"CYCLO_PRODUCTS_CONFIG": str(path)})
    with pytest.raises(PermissionError):
        call(tools, "ports", confirmed=True)
    with pytest.raises(ValueError):
        call(tools, "scan", **QUERY)
    scan = call(tools, "scan", bus="test", ids=[1], bauds=[57600], **LIVE)
    assert scan["registeredTargets"] == ["motor1"]
    assert not call(tools, "targets")["targets"][0]["allowConfigure"]
    with pytest.raises(PermissionError):
        call(tools, "write", target="motor1", item="LED", value=1, **LIVE)
    with pytest.raises(ValueError):
        call(tools, "read_raw", target="motor1", ids=[2], address=1, length=2, **LIVE)
    assert call(tools, "read", target="motor1", item="LED", **LIVE)["outcome"] == "read"
    assert not d.writes


def test_automatic_registration_preserves_names_and_recovers_targets():
    tools, d = setup()
    assert register(tools) == ["motor1", "motor2"]
    assert register(tools) == ["motor1", "motor2"]
    tools.session.retire(d.target["port"], "reconcile")
    assert register(tools) == ["motor1", "motor2"]
    assert tools.session.target("motor1")["status"] == "ready"
    assert len(tools.session.targets) == 2


def test_session_and_group():
    tools, d = setup()
    register(tools)
    r = call(tools, "read_many", targets=["motor1", "motor2"], item="LED", **LIVE)
    assert r["outcome"] == "read" and r["instruction"] == "syncRead"
    args = dict(
        targets=[dict(target="motor1", value=1), dict(target="motor2", value=0)], item="LED"
    )
    assert call(tools, "write_many", **args)["instruction"] == "syncWrite"
    d.write_group = lambda request: dict(outcome="uncertain", transmission=dict(attempted=True))
    assert call(tools, "write_many", **args, **LIVE)["outcome"] == "uncertain"
    assert all(t["status"] == "reconciliation-required" for t in tools.session.details())


def test_swap_and_occupied():
    tools, d = setup()
    register(tools)
    args = dict(targetA="motor1", targetB="motor2", temporaryId=4)
    assert call(tools, "swap_ids", **args)["stages"] == [[1, 4], [2, 1], [4, 2]]
    assert call(tools, "swap_ids", **args, **LIVE)["outcome"] == "verified"
    assert tools.session.target("motor1")["id"] == 2 and len(d.writes) == 3
    d.memory[4] = d.memory[1].copy()
    assert call(tools, "swap_ids", **args, **LIVE)["outcome"] == "not_written"
    assert len(d.writes) == 3


@pytest.mark.parametrize("scenario", ["ack_lost", "disconnect", "fail_close", "occupied", "shadow"])
def test_write_failure(scenario):
    tools, d = setup()
    register(tools)
    setattr(d, scenario, True)
    args = dict(item="LED", target="motor1", value=1, **LIVE)
    if scenario == "shadow":
        tools.session.targets["motor2"]["secondaryId"] = 1
        with pytest.raises(ValueError, match="secondary"):
            call(tools, "write", **args)
        assert not d.writes
        return
    if scenario == "occupied":
        args.update(item="ID", value=2)
    r = call(tools, "write", **args)
    if scenario == "occupied":
        assert r["outcome"] == "not_written" and not d.writes
        return
    if scenario == "ack_lost":
        assert r["outcome"] == "verified" and r["ackError"]
    else:
        assert r["outcome"] == "uncertain"
        with pytest.raises(ValueError, match="reconciliation"):
            call(tools, "write", **args)
    if scenario == "fail_close":
        assert not r["closureConfirmed"] and not r["busReservationReleased"]
    assert len(d.writes) == 1


def test_leases(tmp_path):
    host = uuid4().hex + ".invalid"
    lease = Lease(f"tcp://{host}:1234")
    try:
        with pytest.raises(RuntimeError):
            Lease(f"udp://{host}:22", timeout=0)
    finally:
        assert lease.release()
    for port in ["tcp://user:password@host:123", "udp://host:1/path", str(tmp_path)]:
        with pytest.raises(ValueError):
            Lease(port)
    assert windows_port(r"\\.\COM12") == windows_port("com12") == "COM12"
    for p in ["COM0", "COM1/file", "file.txt"]:
        with pytest.raises(ValueError):
            windows_port(p)


@pytest.mark.skipif(os.name == "nt", reason="POSIX character device aliases")
def test_changed_alias(tmp_path):
    alias = tmp_path / "alias"
    alias.symlink_to("/dev/null")
    lease = Lease(str(alias))
    try:
        with pytest.raises(RuntimeError):
            Lease("/dev/null", timeout=0)
        alias.unlink()
        alias.symlink_to("/dev/zero")
        with pytest.raises(RuntimeError, match="binding changed"):
            lease.verify()
    finally:
        assert lease.release()


@pytest.mark.parametrize("cancel", [True, False])
def test_worker_retains_lease_until_closure(cancel):
    tools, d = setup()
    tools.lease = Lease
    port = f"tcp://{uuid4().hex}.invalid:1234"
    started, finish, closed = threading.Event(), threading.Event(), threading.Event()

    def blocked(*args):
        started.set()
        assert finish.wait(4)
        return None

    d.ping = blocked
    d.close = closed.set
    tools.connect = lambda *args: d
    args = dict(action="ping", port=port, id=1, baud=57600, protocol=2, **LIVE)

    async def run():
        task = asyncio.create_task(
            invoke(tools.call, "dynamixel_device", args, timeout=2 if cancel else 0.15)
        )
        try:
            assert await asyncio.to_thread(started.wait, 1)
            if cancel:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            else:
                assert (await task).structured_content["errorCode"] == "TIMEOUT"
            with pytest.raises(RuntimeError):
                Lease(port, timeout=0)
            other = Device(tools.reg, tools.reg.candidates(1200)[0])
            tools.connect = other.connect
            assert (
                await invoke(
                    tools.call,
                    "dynamixel_device",
                    dict(args, port="udp://" + uuid4().hex + ".invalid:9"),
                )
            ).structured_content["outcome"] == "read"
            assert not closed.is_set()
        finally:
            finish.set()

    asyncio.run(run())
    assert closed.is_set()
    assert Lease(port).release()


def test_unconfirmed_open():
    tools, _ = setup()

    def fail(*args):
        raise TransportClosureError("open failed")

    tools.connect = fail
    r = call(tools, "scan", **QUERY)
    assert not r["busReservationReleased"] and not tools.session.targets


@pytest.mark.parametrize("cancel", [True, False])
def test_interruption_after_transmission_blocks_next_write(cancel):
    tools, d = setup()
    tools.lease = Lease
    port = f"tcp://{uuid4().hex}.invalid:1234"
    register(tools, port=port)
    started, finish = threading.Event(), threading.Event()
    write = d.write

    def hold_after_send(*args, **kwargs):
        write(*args, **kwargs)
        started.set()
        assert finish.wait(4)

    d.write = hold_after_send
    args = dict(item="LED", target="motor1", value=1, **LIVE)

    async def run():
        task = asyncio.create_task(
            invoke(tools.call, "dynamixel_write", args, timeout=2 if cancel else 0.15)
        )
        try:
            assert await asyncio.to_thread(started.wait, 1)
            if cancel:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            else:
                result = (await task).structured_content
                assert result["outcome"] == "uncertain" and result["requiresReidentification"]
                assert not result["busReservationReleased"]
            with pytest.raises(RuntimeError, match="reserved"):
                Lease(port, timeout=0)
        finally:
            finish.set()

    asyncio.run(run())
    assert len(d.writes) == 1 and d.opens == d.closes
    assert Lease(port).release()
    with pytest.raises(ValueError, match="reconciliation"):
        call(tools, "write", **args)


@pytest.mark.parametrize(
    "cid,protocol", [("x_series/xm_series/xm430-w350", 2), ("ax_series/ax-12a", 1)]
)
def test_tool_to_sdk_packets(monkeypatch, cid, protocol):
    from table_packet_fixture import api, fixture

    f = fixture(cid, protocol=protocol)
    monkeypatch.setattr(api, "PortHandler", f["Port"])
    tools = Tools({}, lease=MockLease)
    register(tools, ids=[1], protocols=[protocol])
    response = asyncio.run(
        invoke(tools.call, "dynamixel_write", dict(item="LED", target="motor1", value=1, **LIVE))
    )
    assert response.structured_content["outcome"] == "verified", response
    assert f["get"]("LED") == 1
    assert call(tools, "read", target="motor1", item="LED", **LIVE)["outcome"] == "read"


@pytest.mark.parametrize("conflict", [{"ids": [2]}, {"protocols": [1]}, {"bauds": [1000000]}])
def test_target_grant_cannot_change_endpoint(conflict):
    tools, d = setup()
    register(tools, ids=[1])
    opens = d.opens
    with pytest.raises(ValueError, match="target-specific grant"):
        call(tools, "scan", target="motor1", **conflict, **LIVE)
    assert d.opens == opens and not d.writes
    result = call(tools, "scan", target="motor1", **LIVE)
    assert [row["id"] for row in result["devices"]] == [1]


@pytest.mark.parametrize("issue", ["incomplete", "duplicate", "changed", "unreleased", "partial"])
def test_registration_requires_unambiguous_current_observation(issue):
    tools, d = setup()
    r = call(tools, "scan", **QUERY)
    s = Tools({}).session
    if issue == "incomplete":
        for row in r["devices"]:
            row["identityComplete"] = False
    elif issue == "duplicate":
        r["devices"] += [row.copy() for row in r["devices"]]
    elif issue == "unreleased":
        r["busReservationReleased"] = False
    elif issue == "partial":
        r["complete"] = False

    def verify():
        if issue == "changed":
            raise ValueError("binding changed")

    if issue == "changed":
        with pytest.raises(ValueError, match="binding changed"):
            s.register(d.target.copy(), r, verify, QUERY)
    else:
        s.register(
            dict(port=d.target["port"], allowScan=True, allowConfigure=True), r, verify, QUERY
        )
    assert not s.targets


def test_dual_axis_registration_requires_matching_observed_peer():
    tools = Tools({}, lease=MockLease)
    m = next(m for m in tools.reg.models if m["dualAxis"])
    d = Device(tools.reg, m)
    tools.connect = d.connect
    args = dict(QUERY, catalogId=m["catalogId"])
    for overrides in ({"ids": [1], "peerIds": [1, 2]}, {}):
        r = call(tools, "scan", **{**args, **overrides})
        assert not r["registeredTargets"]
    call(tools, "scan", **args, peerIds=[1, 2])
    assert tools.session.target("motor1")["peerIds"] == [2]
    assert tools.session.target("motor2")["peerIds"] == [1]


@pytest.mark.parametrize("item,value", [("LED", 0), ("LED", 1), ("ID", 3)])
def test_no_write_after_final_validation_timeout(monkeypatch, item, value):
    from table_packet_fixture import api, fixture

    from cyclo_ai.dynamixel import sdk

    f = fixture("x_series/xm_series/xm430-w350")
    monkeypatch.setattr(api, "PortHandler", f["Port"])
    tools = Tools({}, lease=MockLease)
    register(tools, ids=[1])
    validate = sdk.validate_write

    def fail_read(connection, request):
        def timeout(*args):
            raise sdk.CommunicationError("pre-send read timeout", -3001)

        with monkeypatch.context() as ctx:
            ctx.setattr(connection, "read", timeout)
            validate(connection, request)

    monkeypatch.setattr(sdk, "validate_write", fail_read)
    r = call(tools, "write", target="motor1", item=item, value=value, **LIVE)
    assert not any(frame[7] == 3 for frame in f["state"]["frames"])
    assert r["outcome"] == "not_written" and "pre-send" in r["error"]
    assert "ackError" not in r and r["location"]["id"] == 1


@pytest.mark.parametrize("op", ["read", "read_many"])
def test_observed_secondary_listener_blocks_ram_write(op):
    tools, d = setup()
    register(tools)
    key = "Secondary(Shadow) ID"
    d.set(key, 1, 2)
    args = {"target": "motor2"} if op == "read" else {"targets": ["motor1", "motor2"]}
    assert call(tools, op, item=key, **args, **LIVE)["outcome"] == "read"
    assert tools.session.describe("motor1")["knownSecondaryListeners"] == ["motor2"]
    with pytest.raises(ValueError, match="secondary"):
        call(tools, "write", item="LED", target="motor1", value=1, **LIVE)
    assert not d.writes
    d.set(key, 255, 2)
    call(tools, op, item=key, **args, **LIVE)
    assert tools.session.describe("motor1")["knownSecondaryListeners"] == []


def test_secondary_changed_between_read_and_write():
    tools, d = setup()
    register(tools)
    key = "Secondary(Shadow) ID"
    call(tools, "read", target="motor2", item=key, **LIVE)
    d.set(key, 1, 2)
    r = call(tools, "write", item="LED", target="motor1", value=1, **LIVE)
    assert r["outcome"] == "not_written" and "secondary" in r["error"]
    assert not d.writes


@pytest.mark.skipif(os.name == "nt", reason="POSIX character device aliases")
def test_alias_selection_and_reconciliation(tmp_path):
    tools, d = setup()
    tools.lease = Lease
    a, b = tmp_path / "a", tmp_path / "b"
    for alias in (a, b):
        alias.symlink_to("/dev/null")
    register(tools, port=str(a), ids=[1])
    scan = call(tools, "scan", **dict(QUERY, port=str(b)))
    assert [row["target"] for row in scan["devices"]] == ["motor1", "motor2"]
    assert len(tools.session.targets) == 2
    d.disconnect = True
    assert (
        call(tools, "write", target="motor1", item="LED", value=1, **LIVE)["outcome"] == "uncertain"
    )
    with pytest.raises(ValueError, match="reconciliation"):
        call(tools, "write", target="motor2", item="LED", value=1, **LIVE)
    assert len(d.writes) == 1


def test_implicit_protocol_preserves_other_targets(tmp_path):
    _, d = setup()
    t = {k: v for k, v in d.target.items() if k != "protocol"}
    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"targets": {"motor1": t, "motor2": dict(t, id=2)}}))
    tools = Tools({"CYCLO_PRODUCTS_CONFIG": str(path)}, connect=d.connect, lease=MockLease)
    assert (
        call(tools, "write", target="motor1", item="LED", value=1, **LIVE)["outcome"] == "verified"
    )
    assert tools.session.target("motor2")["status"] == "ready"
    assert (
        call(tools, "write", target="motor1", item="ID", value=3, **LIVE)["outcome"] == "verified"
    )
    with pytest.raises(ValueError, match="reconciliation"):
        tools.session.target("motor2")


def test_real_sdk_recovers_lost_ack_only_after_write(monkeypatch):
    from table_packet_fixture import api, fixture

    f = fixture("x_series/xm_series/xm430-w350")

    class LostAck(f["Port"]):
        def writePort(self, packet):
            count = super().writePort(packet)
            if packet[7] == 3:
                self.buffer.clear()
            return count

    monkeypatch.setattr(api, "PortHandler", LostAck)
    tools = Tools({}, lease=MockLease)
    register(tools, ids=[1])
    r = call(tools, "write", target="motor1", item="LED", value=1, **LIVE)
    assert r["outcome"] == "verified" and r["ackError"] and r["observed"] == 1
    assert sum(frame[7] == 3 for frame in f["state"]["frames"]) == 1


def test_group_write_detects_existing_secondary_listener():
    tools, d = setup(ids=[1, 2, 3])
    register(tools, ids=[1, 2, 3])
    d.set("Secondary(Shadow) ID", 2, 3)
    d.write_group = lambda _: pytest.fail("unexpected group packet")
    targets = [{"target": name, "value": 1} for name in ("motor1", "motor2")]
    r = call(tools, "write_many", targets=targets, item="LED", **LIVE)
    assert r["outcome"] == "not_written" and "secondary" in r["error"]
    assert tools.session.describe("motor2")["knownSecondaryListeners"] == ["motor3"]
