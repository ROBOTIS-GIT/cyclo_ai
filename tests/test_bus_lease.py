"""Exercise real bus locks without opening a serial port or network connection."""

import asyncio
import gc
import hashlib
import multiprocessing
import os
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import pytest
from device import Device

from cyclo_ai.dynamixel import bus
from cyclo_ai.server import invoke
from cyclo_ai.tools import Tools

PORT = "tcp://test-bus.invalid:1234"
ALIAS = "udp://test-bus.invalid:4321"


def ping(port=PORT):
    return {
        "action": "ping",
        "port": port,
        "id": 1,
        "baud": 57600,
        "protocol": 2,
        "confirmed": True,
        "dryRun": False,
    }


def mock_bus():
    tools = Tools({})
    device = Device(tools.reg, tools.reg.candidates(1200)[0])
    tools.connect = device.connect
    return tools, device


@pytest.fixture(autouse=True)
def isolated_locks(monkeypatch, tmp_path):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))


def hold_until_killed(directory, port, failed_close, ready, done):
    tempfile.tempdir = directory
    if failed_close:
        tools, device = mock_bus()
        device.fail_close = True
        result = tools.call("dynamixel_device", ping(port))
        assert not result["closureConfirmed"] and not result["busReservationReleased"]
        gc.collect()
    else:
        lease = bus.Lease(port)
    ready.set()
    done.wait(30)
    if not failed_close:
        lease.release()


@pytest.mark.parametrize("failed_close", [False, True])
def test_os_releases_lock_when_owner_dies(tmp_path, failed_close):
    port, alias = ("COM29", r"\\.\com29") if os.name == "nt" else (PORT, ALIAS)
    ctx = multiprocessing.get_context("spawn")
    ready, done = ctx.Event(), ctx.Event()
    owner = ctx.Process(
        target=hold_until_killed, args=(str(tmp_path), port, failed_close, ready, done)
    )
    owner.start()
    try:
        assert ready.wait(15)
        with pytest.raises(bus.BusBusy):
            bus.Lease(alias, timeout=0)
    finally:
        owner.kill()
        owner.join(10)
    assert not owner.is_alive()
    assert bus.Lease(alias).release()


def test_stale_marker_does_not_block_or_get_deleted(tmp_path):
    uid = os.getuid() if hasattr(os, "getuid") else "user"
    directory = tmp_path / f"cyclo-products-{uid}"
    directory.mkdir(mode=0o700)
    key = bus.port_binding(PORT)[2]
    marker = directory / (hashlib.sha256(key.encode()).hexdigest() + ".lock")
    marker.write_bytes(b"old marker")
    for _ in range(2):
        assert bus.Lease(PORT).release()
    assert marker.read_bytes() == b"old marker"


def test_busy_response_and_cancellation_do_not_open_port(monkeypatch):
    tools, device = mock_bus()
    assert bus.BUS_WAIT_SECONDS == 2
    lease = bus.Lease(PORT)
    try:
        monkeypatch.setattr(bus, "BUS_WAIT_SECONDS", 0.15)
        start = monotonic()
        response = asyncio.run(invoke(tools.call, "dynamixel_device", ping(ALIAS)))
        assert response.is_error and response.structured_content["errorCode"] == "BUS_BUSY"
        assert monotonic() - start >= 0.12
        monkeypatch.setattr(bus, "BUS_WAIT_SECONDS", 2)
        expired = asyncio.run(invoke(tools.call, "dynamixel_device", ping(), timeout=0.05))
        assert expired.structured_content["errorCode"] == "TIMEOUT"
        assert device.opens == 0
    finally:
        assert lease.release()
    assert tools.call("dynamixel_device", ping())["outcome"] == "read"
    assert device.opens == device.closes == 1


def test_waiter_allows_another_bus_and_proceeds_after_release():
    tools, device = mock_bus()
    waiting = threading.Event()

    def acquire(port):
        waiting.set()
        return bus.Lease(port)

    tools.lease = acquire
    owner = bus.Lease(PORT)
    with ThreadPoolExecutor(max_workers=2) as pool:
        try:
            first = pool.submit(tools.call, "dynamixel_device", ping())
            assert waiting.wait(3)
            other = pool.submit(tools.call, "dynamixel_device", ping("tcp://other.invalid:22"))
            assert other.result(timeout=1)["outcome"] == "read"
            assert device.opens == 1 and not first.done()
        finally:
            assert owner.release()
        assert first.result(timeout=3)["outcome"] == "read"
    assert device.opens == device.closes == 2


def test_late_wakeup_cannot_acquire_a_just_released_bus(monkeypatch):
    owner = bus.Lease(PORT)
    now = 100.0

    def wake_late(_):
        nonlocal now
        assert owner.release()
        now += 2.1

    monkeypatch.setattr(bus, "monotonic", lambda: now)
    monkeypatch.setattr(bus, "sleep", wake_late)
    try:
        with pytest.raises(bus.BusBusy):
            bus.Lease(PORT)
    finally:
        owner.release()
    assert bus.Lease(PORT).release()


@pytest.mark.parametrize("change", ["revision", "replacement", "permission"])
def test_waiting_write_rechecks_target_before_opening_bus(monkeypatch, change):
    tools, device = mock_bus()
    target = dict(device.target, port=PORT, revision=0, status="ready")
    tools.session.targets["motor"] = target
    owner = bus.Lease(PORT)

    def change_and_release(_):
        with tools.session.lock:
            if change == "revision":
                target.update(revision=1, id=42)
            elif change == "replacement":
                tools.session.targets["motor"] = dict(target, id=42)
            else:
                target["allowConfigure"] = False
        assert owner.release()

    monkeypatch.setattr(bus, "sleep", change_and_release)
    args = {"target": "motor", "item": "LED", "value": 1, "dryRun": False, "confirmed": True}
    try:
        with pytest.raises((ValueError, PermissionError), match="changed"):
            tools.call("dynamixel_write", args)
    finally:
        owner.release()
    assert device.opens == 0 and not device.writes
    assert bus.Lease(PORT, timeout=0).release()
