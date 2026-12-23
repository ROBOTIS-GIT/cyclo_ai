"""Exercise the status transitions without moving any hardware."""

import asyncio

import pytest
from device import Device
from test_policy import LIVE, call, register, setup

from cyclo_ai.dynamixel import motion
from cyclo_ai.server import invoke

POSITION = {"items": {"Goal Position": 2048}}


@pytest.fixture
def clock(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(motion, "monotonic", lambda: now[0])
    monkeypatch.setattr(motion, "sleep", lambda seconds: now.__setitem__(0, now[0] + seconds))
    return now


def simulate(d, traces):
    read = d.read

    def sample(i, address, size):
        if address == d.rows.get("Moving", d.rows["Moving Status"])["address"]:
            samples = traces[i]
            moving, status = samples.pop(0) if len(samples) > 1 else samples[0]
            d.set("Moving", moving, i)
            d.set("Moving Status", status, i)
        return read(i, address, size)

    d.read = sample


@pytest.mark.parametrize(
    "trace,expected",
    [
        ([(1, 0x32), (1, 0x30), (0, 0x39)], "completed"),
        ([(1, 2), (0, 2), (0, 0)], "completed"),
        ([(1, 0), (0, 0)], "timeout"),
        ([(0, 2), (0, 0)], "timeout"),
        ([(1, 2)], "timeout"),
        ([(0, 1)], "unconfirmed"),
    ],
)
def test_completion_uses_both_transitions(clock, trace, expected):
    tools, d = setup()
    register(tools)
    simulate(d, {1: trace})
    d.set("Present Position", 4095 if expected == "completed" else 2048)
    args = dict(targets=["motor1"], timeoutMs=50, **POSITION, **LIVE)
    r = asyncio.run(invoke(tools.call, "dynamixel_write", args))
    result = r.structured_content
    assert result["outcome"] == "verified"
    device = result["devices"][0]
    assert device["motion"]["status"] == expected
    assert device["present"]["Present Position"] == d.get("Present Position")
    assert device["motion"]["completed"] == result["complete"] == (expected == "completed")
    assert bool(r.is_error) != result["complete"]
    assert len(d.writes) == 1 and d.opens == d.closes
    assert result["busReservationReleased"] and result["closureConfirmed"]


def test_group_observations_are_independent(clock):
    tools, d = setup()
    simulate(d, {1: [(1, 2), (0, 1)], 2: [(0, 0)]})
    sync = d.sync_read
    reads = []

    def record(ids, address, size):
        reads.append((ids, address, size))
        return sync(ids, address, size)

    d.sync_read = record
    r = motion.monitor(
        tools.reg,
        d,
        [dict(d.target, id=i) for i in (2, 1)],
        [100, 200],
        dict(POSITION, timeoutMs=40),
    )
    assert not r["complete"]
    assert [(v["id"], v["motion"]["status"]) for v in r["devices"]] == [
        (2, "unconfirmed"),
        (1, "completed"),
    ]
    assert ([2, 1], 122, 2) in reads


def test_late_status_cannot_confirm_motion(clock):
    tools, d = setup()
    simulate(d, {1: [(1, 2), (0, 1)]})
    read = d.read

    def late(i, address, size):
        if address == 122 and clock[0]:
            clock[0] += 0.05
        return read(i, address, size)

    d.read = late
    r = motion.monitor(tools.reg, d, [d.target], [2048], dict(POSITION, timeoutMs=20))
    assert not r["complete"] and r["devices"][0]["motion"]["status"] == "timeout"


@pytest.mark.parametrize("address,ok", [(70, False), (122, False), (132, True)])
def test_only_present_read_is_optional(clock, address, ok):
    tools, d = setup()
    simulate(d, {1: [(1, 2), (0, 0)]})
    read = d.read

    def fail(i, start, size):
        if start == address:
            raise OSError("No reply")
        return read(i, start, size)

    d.read = fail
    r = motion.monitor(tools.reg, d, [d.target], [2048], POSITION)
    assert r["complete"] == ok
    if ok:
        assert r["devices"][0]["presentError"] == "No reply"


def test_y_packed_flags_and_error_code(clock):
    tools, _ = setup()
    model = next(m for m in tools.reg.models if m["catalogId"].startswith("y_series/"))
    d = Device(tools.reg, model)
    simulate(d, {1: [(0, 6), (0, 1)]})
    assert motion.monitor(tools.reg, d, [d.target], [2048], POSITION)["complete"]
    d.set("Error Code", 2)
    r = motion.monitor(tools.reg, d, [d.target], [2048], POSITION)
    assert not r["complete"] and r["devices"][0]["hardwareError"] == 2


def test_unsupported_profile_bit_requires_explicit_register_only_preview():
    tools, _ = setup()
    model = next(m for m in tools.reg.models if m["catalogId"].startswith("p_series/"))
    d = Device(tools.reg, model)
    with pytest.raises(ValueError, match="motion signals"):
        motion.plan(tools.reg, [d.target], [2048], POSITION)
    assert not motion.plan(tools.reg, [d.target], [2048], dict(POSITION, waitForCompletion=False))[
        "waitForCompletion"
    ]


def test_velocity_and_continuous_goals(clock):
    tools, d = setup()
    simulate(d, {1: [(1, 0), (0, 0)]})
    r = motion.monitor(tools.reg, d, [d.target], [0], {"items": {"Goal Velocity": 0}})
    assert r["complete"] and r["devices"][0]["motion"]["completed"]
    for key in ("Goal Velocity", "Goal Current", "Goal PWM"):
        r = motion.monitor(tools.reg, d, [d.target], [20], {"items": {key: 20}})
        assert r["complete"] and r["devices"][0]["motion"]["status"] == "notRequested"


def test_no_wait_still_reports_hardware_fault():
    tools, d = setup()
    register(tools)
    d.set("Hardware Error Status", 32)
    r = call(tools, "write", targets=["motor1"], waitForCompletion=False, **POSITION, **LIVE)
    assert not r["complete"] and r["devices"][0]["hardwareError"] == 32


def test_motion_poll_stops_on_cancellation(monkeypatch):
    from threading import Event
    from time import monotonic

    from cyclo_ai.dynamixel.cancellation import current

    tools, d = setup()
    register(tools)
    stop = Event()
    monkeypatch.setattr(motion, "sleep", lambda _: stop.set())
    token = current.set((stop, monotonic() + 5))
    try:
        with pytest.raises(TimeoutError, match="interrupted"):
            call(tools, "write", targets=["motor1"], **POSITION, **LIVE)
    finally:
        current.reset(token)
    assert len(d.writes) == 1 and d.opens == d.closes and not tools.busy
    with pytest.raises(ValueError, match="reconciliation"):
        tools.session.target("motor1")
