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
    return tools.call("dynamixel_" + op, validate("dynamixel_" + op, kwargs))


LIVE = dict(confirmed=True, dryRun=False)
QUERY = dict(port="/MOCK-ONLY", ids=[1, 2], bauds=[57600], protocols=[2], **LIVE)


def setup(ids=(1, 2), env=None):
    tools = Tools(env or {}, lease=MockLease)
    d = Device(tools.reg, tools.reg.candidates(1200)[0], ids=ids)
    tools.connect = d.connect
    return tools, d


def select(tools, **kwargs):
    scan = call(tools, "scan", **{**QUERY, **kwargs})
    candidates = [
        dict(name=f"m{c['id']}", candidateId=c["candidateId"]) for c in scan["candidates"]
    ]
    return call(
        tools,
        "select_many",
        confirmed=True,
        addressingVerified=True,
        scanId=scan["scanId"],
        candidates=candidates,
    )["targets"]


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
    a = dict(
        name="one",
        candidateId=scan["candidates"][0]["candidateId"],
        scanId=scan["scanId"],
        confirmed=True,
        addressingVerified=True,
    )
    assert not call(tools, "select", **a)["target"]["allowConfigure"]
    with pytest.raises(PermissionError):
        call(tools, "write", target="one", item="LED", value=1, **LIVE)
    with pytest.raises(ValueError):
        call(tools, "read_raw", target="one", ids=[2], address=1, length=2, **LIVE)
    assert call(tools, "read", target="one", item="LED", **LIVE)["outcome"] == "read"
    assert not d.writes


def test_atomic_selection_expiry_and_replacement():
    tools, d = setup()
    tools.session.clock = lambda: 10
    r = call(tools, "scan", **QUERY)
    args = dict(scanId=r["scanId"], confirmed=True)
    a = dict(name="one", candidateId=r["candidates"][0]["candidateId"])
    with pytest.raises(ValueError):
        call(tools, "select_many", **args, candidates=[a, dict(a, name="two")])
    assert not tools.session.targets
    tools.session.clock = lambda: 310
    with pytest.raises(ValueError, match="expired"):
        call(tools, "select", **args, **a)
    select(tools)
    with pytest.raises(ValueError):
        call(tools, "select", **args, **a)
    tools.session.retire(d.target["port"], "reconcile")
    assert len(select(tools)) == 2


def test_session_and_group():
    tools, d = setup()
    select(tools)
    r = call(tools, "read_many", targets=["m1", "m2"], item="LED", **LIVE)
    assert r["outcome"] == "read" and r["instruction"] == "syncRead"
    args = dict(targets=[dict(target="m1", value=1), dict(target="m2", value=0)], item="LED")
    assert call(tools, "write_many", **args)["instruction"] == "syncWrite"
    d.write_group = lambda request: dict(outcome="uncertain", transmission=dict(attempted=True))
    assert call(tools, "write_many", **args, **LIVE)["outcome"] == "uncertain"
    assert all(t["status"] == "reconciliation-required" for t in tools.session.details())


def test_swap_and_occupied():
    tools, d = setup()
    select(tools)
    args = dict(targetA="m1", targetB="m2", temporaryId=4)
    assert call(tools, "swap_ids", **args)["stages"] == [[1, 4], [2, 1], [4, 2]]
    assert call(tools, "swap_ids", **args, **LIVE)["outcome"] == "verified"
    assert tools.session.target("m1")["id"] == 2 and len(d.writes) == 3
    d.memory[4] = d.memory[1].copy()
    assert call(tools, "swap_ids", **args, **LIVE)["outcome"] == "not_written"
    assert len(d.writes) == 3


@pytest.mark.parametrize("scenario", ["ack_lost", "disconnect", "fail_close", "occupied", "shadow"])
def test_write_failure(scenario):
    tools, d = setup()
    select(tools)
    setattr(d, scenario, True)
    args = dict(item="LED", target="m1", value=1, **LIVE)
    if scenario == "shadow":
        tools.session.targets["m2"]["secondaryId"] = 1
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
            Lease(f"udp://{host}:22")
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
            Lease("/dev/null")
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
    args = dict(port=port, id=1, baud=57600, protocol=2, **LIVE)

    async def run():
        task = asyncio.create_task(
            invoke(tools.call, "dynamixel_ping", args, timeout=2 if cancel else 0.15)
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
                Lease(port)
            other = Device(tools.reg, tools.reg.candidates(1200)[0])
            tools.connect = other.connect
            assert (
                await invoke(
                    tools.call,
                    "dynamixel_ping",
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
    assert not r["busReservationReleased"] and "scanId" not in r


@pytest.mark.parametrize("cancel", [True, False])
def test_interruption_after_transmission_blocks_next_write(cancel):
    tools, d = setup()
    tools.lease = Lease
    port = f"tcp://{uuid4().hex}.invalid:1234"
    select(tools, port=port)
    started, finish = threading.Event(), threading.Event()
    write = d.write

    def hold_after_send(*args, **kwargs):
        write(*args, **kwargs)
        started.set()
        assert finish.wait(4)

    d.write = hold_after_send
    args = dict(item="LED", target="m1", value=1, **LIVE)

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
                Lease(port)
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
    select(tools, ids=[1], protocols=[protocol])
    response = asyncio.run(
        invoke(tools.call, "dynamixel_write", dict(item="LED", target="m1", value=1, **LIVE))
    )
    assert response.structured_content["outcome"] == "verified", response
    assert f["get"]("LED") == 1
    assert call(tools, "read", target="m1", item="LED", **LIVE)["outcome"] == "read"


def test_selected_grant_cannot_change_endpoint():
    tools, d = setup()
    select(tools, ids=[1])
    scan = call(tools, "scan", target="m1", ids=[2], bauds=[57600], protocols=[2], **LIVE)
    with pytest.raises(ValueError, match="target-specific grant"):
        call(
            tools,
            "select",
            name="other",
            scanId=scan["scanId"],
            candidateId=scan["candidates"][0]["candidateId"],
            confirmed=True,
        )
    assert not d.writes


@pytest.mark.parametrize("issue", ["incomplete", "duplicate", "changed", "unreleased", "expired"])
def test_selection_requires_unambiguous_current_observation(issue):
    tools, d = setup()
    r = call(tools, "scan", **QUERY)
    s = tools.session
    record = s.scans[r["scanId"]]
    candidate = record["candidates"][0]
    if issue == "incomplete":
        candidate["identityComplete"] = False
    elif issue == "duplicate":
        record["candidates"].append(candidate.copy())
    elif issue == "changed":

        def changed():
            raise ValueError("binding changed")

        record["verify"] = changed
    elif issue == "unreleased":
        assert not s.record(record["bus"], dict(r, busReservationReleased=False), record["verify"])
        return
    else:
        record["verify"] = lambda: s.clear(d.target["port"])
    with pytest.raises(ValueError):
        call(
            tools,
            "select",
            name="one",
            scanId=r["scanId"],
            candidateId=candidate["candidateId"],
            confirmed=True,
        )
    assert not s.targets


def test_dual_axis_selection_requires_matching_observed_peer():
    tools = Tools({}, lease=MockLease)
    m = next(m for m in tools.reg.models if m["dualAxis"])
    d = Device(tools.reg, m)
    tools.connect = d.connect
    for ids in ([1], [1, 2]):
        r = call(tools, "scan", **dict(QUERY, ids=ids))
        args = dict(
            name="one",
            scanId=r["scanId"],
            candidateId=r["candidates"][0]["candidateId"],
            catalogId=m["catalogId"],
            confirmed=True,
        )
        with pytest.raises(ValueError, match="peer"):
            call(tools, "select", **args, peerIds=[2] if len(ids) == 1 else [])
    assert call(tools, "select", **args, peerIds=[2])["target"]["peerIds"] == [2]
