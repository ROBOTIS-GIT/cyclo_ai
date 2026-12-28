"""Exercise the public write tool with in-memory motors and packet handlers."""

import json

import pytest
from device import Device, MockLease

from cyclo_ai.dynamixel import motion
from cyclo_ai.tools import Tools

LIVE = {"dryRun": False, "confirmed": True}
WIRE = {"port": "COM4", "baud": 57600, "protocol": 2}
PROFILE = {"Goal Position": 500, "Profile Velocity": 10, "Profile Acceleration": 5}


def write(tools, **args):
    return tools.call("dynamixel_write", {**LIVE, **args})


def register(tools, ids):
    return tools.call(
        "dynamixel_device",
        dict(
            action="scan",
            port=WIRE["port"],
            ids=list(ids),
            bauds=[57600],
            protocols=[2],
            addressingVerified=True,
            **LIVE,
        ),
    )


def rig(ids=(1, 2), registered=None):
    tools = Tools({}, lease=MockLease, ports=lambda: [{"path": WIRE["port"], "product": "U2D2"}])
    d = Device(tools.reg, tools.reg.candidates(1020)[0], ids=ids)
    tools.connect = d.connect
    d.groups = []

    def write_group(request):
        rows = []
        for entry in request["entries"]:
            name = entry["tableItem"].split("@", 1)[0]
            d.set(name, entry["value"], entry["id"])
            rows.append({"id": entry["id"], "item": name, "observed": d.get(name, entry["id"])})
        d.groups.append(request)
        return {"outcome": "verified", "items": rows, "transmission": {"attempted": True}}

    d.write_group = write_group
    selected = ids if registered is None else registered
    if selected:
        register(tools, selected)
    return tools, d


@pytest.mark.parametrize(
    "args",
    [
        {"items": {"LED": 1}},
        {"targets": ["motor1"], "items": {"LED": [0, 1]}},
        {"ids": [2, 1], "items": {"LED": [1]}},
        {"all": True, "items": {"LED": [1, 1]}},
        {"ids": [1], "items": {"Profile Acceleration": 1, "Goal Velocity": 3}},
        {"ids": [1], "items": {"Goal Position": 1, "Goal Position@116": 3}},
        {"ids": [1], "items": {"Goal Position": 1, "Torque Enable": 1}},
        {"ids": [1], "items": {"Goal Velocity": 10}, "waitForCompletion": True},
        {"ids": [1], "items": {"Goal Position": 10}, "waitForCompletion": False, "timeoutMs": 1},
        {"ids": [1], "items": {"LED": 1}, "timeoutMs": 1},
        {"ids": [253], "items": {"LED": 1}, "protocol": 2},
        {"swapIds": {"ids": [1, 2], "temporaryId": 2}},
    ],
)
def test_invalid_request_rejected_before_discovery(args):
    tools, d = rig(registered=())
    tools.ports = tools.lease = lambda *a: pytest.fail("No discovery or bus claim expected")
    with pytest.raises(ValueError):
        write(tools, **args)
    assert not d.opens


def test_preview_and_discovery_do_not_grant_address_verification():
    tools, d = rig(registered=())
    args = {"ids": [1], "items": {"LED": 1}, **WIRE}
    preview = write(tools, **args, dryRun=True)
    assert not preview["executed"] and preview["discoveryRequired"] and not d.opens
    with pytest.raises(ValueError, match="addressingVerified"):
        write(tools, **args)
    assert not tools.session.target("motor1")["addressingVerified"]
    assert d.opens == 1 and not d.writes
    register(tools, [1])
    assert write(tools, **args)["complete"] and d.get("LED") == 1


def test_numeric_ids_and_arrays_preserve_request_order():
    tools, d = rig()
    tools.ports = lambda: pytest.fail("Unexpected discovery")
    r = write(tools, ids=[2, 1], items={"LED": [1, 0]})
    assert r["complete"] and r["instruction"] == "syncWrite"
    assert [row["id"] for row in r["devices"]] == [2, 1]
    assert [d.get("LED", i) for i in (1, 2)] == [0, 1]
    assert len(d.groups) == 1


def test_all_rescans_and_refuses_unverified_or_missing_devices():
    tools, d = rig(registered=[1])
    with pytest.raises(ValueError, match="addressingVerified"):
        write(tools, all=True, items={"LED": 1}, **WIRE)
    assert d.broadcasts == [(57600, 2)] and not d.groups and not d.writes
    register(tools, [1, 2])
    r = write(tools, all=True, items={"LED": 1}, **WIRE)
    assert r["complete"] and len(d.groups) == 1
    del d.memory[2]
    r = write(tools, all=True, items={"LED": 0}, **WIRE)
    assert r["outcome"] == "not_written" and len(d.groups) == 1 and not d.writes


def test_missing_id_cannot_turn_a_group_request_into_a_single_write():
    tools, d = rig(ids=[1])
    r = write(tools, ids=[1, 2], items={"LED": 1}, **WIRE)
    assert not r["complete"] and r["outcome"] == "not_written"
    assert not d.groups and not d.writes


def test_ambiguous_id_and_cross_bus_group_are_rejected():
    tools, d = rig()
    t = tools.session.target("motor1")
    tools.session.targets["other"] = dict(t, port="COM5", _busKey="COM5")
    with pytest.raises(ValueError, match="Ambiguous"):
        write(tools, ids=[1], items={"LED": 1})
    with pytest.raises(ValueError, match="one selected bus"):
        write(tools, targets=["other", "motor2"], items={"LED": 1})
    assert not d.writes and not d.groups


def test_configured_write_permission_is_independent_of_port_discovery(tmp_path):
    tools, d = rig()
    cfg = tmp_path / "operator.json"
    target = dict(d.target, allowScan=False)
    cfg.write_text(
        json.dumps(
            {
                "targets": {
                    "a": target,
                    "b": dict(target, id=2, allowScan=True, allowConfigure=False),
                }
            }
        )
    )
    tools = Tools({"CYCLO_PRODUCTS_CONFIG": str(cfg)}, lease=MockLease, connect=d.connect)
    r = write(tools, targets=["a"], items={"LED": 1})
    assert r["complete"]
    with pytest.raises(PermissionError):
        write(tools, targets=["a", "b"], items={"LED": 0})
    assert d.get("LED") == 1 and not d.groups


def test_single_profile_set_uses_real_sdk_in_canonical_order(monkeypatch):
    from table_packet_fixture import api, fixture

    f = fixture("x_series/xm_series/xm430-w350")
    monkeypatch.setattr(api, "PortHandler", f["Port"])
    tools = Tools({}, lease=MockLease)
    register(tools, [1])
    r = write(tools, ids=[1], items=PROFILE, waitForCompletion=False)
    assert r["outcome"] == "verified" and r["complete"]
    assert [frame[8] for frame in f["state"]["frames"] if frame[7] == 3] == [108, 112, 116]
    assert [s["observed"] for s in r["steps"]] == [5, 10, 500]


def test_multi_motor_profile_preflights_last_target_and_goal():
    tools, d = rig()
    d.set("Max Position Limit", 499, 2)
    r = write(tools, ids=[1, 2], items=PROFILE, waitForCompletion=False)
    assert r["outcome"] == "not_written" and not r["complete"]
    assert not d.groups and not d.writes and d.opens == d.closes


def test_profile_sequence_and_monitor_share_one_connection(monkeypatch):
    tools, d = rig()
    initial_opens = d.opens
    calls = []

    def observe(reg, c, targets, goals, args):
        assert c is d and d.opens == initial_opens + 1 and d.opens > d.closes
        assert WIRE["port"] in tools.busy
        assert [t["id"] for t in targets] == [2, 1] and goals == [1000, 2000]
        calls.append(True)
        return {
            "complete": False,
            "devices": [{"id": i, "motion": {"status": "timeout"}} for i in (2, 1)],
        }

    monkeypatch.setattr(motion, "monitor", observe)
    items = {**PROFILE, "Goal Position": [1000, 2000], "Profile Velocity": [12, 22]}
    r = write(tools, targets=["motor2", "motor1"], items=items, timeoutMs=25)
    assert calls and r["outcome"] == "verified" and not r["complete"]
    assert r["devices"][1]["motion"]["status"] == "timeout"
    assert not d.writes
    assert [request["entries"][0]["tableItem"] for request in d.groups] == [
        "Profile Acceleration@108",
        "Profile Velocity@112",
        "Goal Position@116",
    ]
    assert (
        len(d.groups) == 3
        and d.get("Profile Velocity", 2) == 12
        and d.get("Goal Position", 1) == 2000
    )
    assert d.opens == d.closes and not tools.busy


@pytest.mark.parametrize("sent", [False, True])
def test_sequence_halts_after_failure_without_retry_or_rollback(sent):
    tools, d = rig(ids=[1])
    original = d.write

    def interrupt(i, a, data, expect):
        if a == 112:
            d.write_attempted = sent
            raise RuntimeError("Disconnected")
        return original(i, a, data, expect)

    d.write = interrupt
    r = write(tools, ids=[1], items=PROFILE, waitForCompletion=False)
    assert r["outcome"] == ("uncertain" if sent else "partial")
    assert not r["complete"] and r["steps"][0]["outcome"] == "verified"
    assert len(d.writes) == 1 and d.get("Profile Acceleration") == 5 and d.get("Goal Position") == 0
    with pytest.raises(ValueError, match="reconciliation"):
        tools.session.target("motor1")


def test_swap_numeric_ids_uses_original_selection_order():
    tools, d = rig()
    args = {"swapIds": {"ids": [2, 1], "temporaryId": 3}, **WIRE}
    assert write(tools, **args, dryRun=True)["stages"] == [[2, 3], [1, 2], [3, 1]]
    r = write(tools, **args)
    assert r["complete"] and len(d.writes) == 3
    assert tools.session.target("motor1")["id"] == 2


def test_all_cannot_inherit_target_grant_on_a_read_only_bus(tmp_path):
    _, d = rig(ids=[1])
    policy = tmp_path / "policy.json"
    policy.write_text(
        json.dumps(
            {
                "targets": {"one": d.target},
                "buses": {"arm": {"port": d.target["port"], "allowConfigure": False}},
            }
        )
    )
    tools = Tools({"CYCLO_PRODUCTS_CONFIG": str(policy)}, lease=MockLease, connect=d.connect)
    with pytest.raises(PermissionError, match="read-only"):
        write(tools, all=True, items={"LED": 1})
    assert not d.writes
    assert write(tools, targets=["one"], items={"LED": 1})["complete"]


def test_group_uncertainty_preserves_verified_rows_only():
    tools, d = rig()
    d.write_group = lambda req: {
        "outcome": "uncertain",
        "items": [
            {"id": 1, "observed": 1, "verification": "verified"},
            {"id": 2, "observed": 0, "verification": "mismatch"},
        ],
    }
    r = write(tools, ids=[1, 2], items={"LED": 1})
    first, second = r["devices"]
    assert first["items"]["LED"] == {"requested": 1, "written": 1, "observed": 1}
    assert second["items"]["LED"] == {"requested": 1, "written": None, "observed": 0}
    assert not r["complete"]


def test_profile_preview_lists_each_motor_and_value():
    tools, d = rig()
    opens = d.opens
    args = {"ids": [2, 1], "items": {**PROFILE, "Profile Acceleration": [5, 10]}}
    r = write(tools, dryRun=True, **args)
    assert r["targets"] == ["motor2", "motor1"]
    assert [step["instruction"] for step in r["steps"]] == ["syncWrite"] * 3
    assert [(row["id"], row["value"]) for row in r["steps"][0]["items"]] == [(2, 5), (1, 10)]
    assert not r["executed"] and d.opens == opens


def test_id_transition_returns_the_recorded_new_identity():
    tools, d = rig(ids=[1])
    r = write(tools, ids=[1], items={"ID": 3})
    assert r["complete"] and r["devices"][0]["id"] == 3
    assert r["devices"][0]["items"]["ID"] == {"requested": 3, "written": 3, "observed": 3}
    assert tools.session.target("motor1")["id"] == 3
    assert len(d.writes) == 1


def test_indirect_readback_reports_the_selected_byte_and_whole_register():
    tools, d = rig(ids=[1])
    d.set("Goal Position", 513)
    for n in range(4):
        d.set(f"Indirect Address {n + 1}", 116 + n)
    r = write(tools, ids=[1], items={"Indirect Data 2": 3})
    assert r["complete"] and r["observed"] == 769
    assert r["devices"][0]["items"]["Indirect Data 2"] == {
        "requested": 3,
        "written": 3,
        "observed": 3,
    }


@pytest.fixture
def sdk_bus():
    from test_group_write_packets import GroupPackets

    test = GroupPackets()
    try:
        yield test
    finally:
        test.doCleanups()


XM = "x_series/xm_series/xm430-w350"
PH = "p_series/ph42-020-s300-r"
YM = "y_series/ym070-210-a051-rh"


def registered_bus(bus, catalogs):
    _, devices, frames, state = bus.bus(catalogs)
    for device in devices:
        device["put"]("Secondary(Shadow) ID", 255)
    tools = Tools({}, lease=MockLease)
    assert register(tools, range(1, len(devices) + 1))["complete"]
    frames.clear()
    return tools, devices, frames, state


@pytest.fixture
def profile_bus(sdk_bus):
    tools, devices, frames, state = registered_bus(
        sdk_bus, ["x_series/xl_series/xl330-m077", XM, "x_series/xm_series/xm540-w270"]
    )
    for device in devices:
        device["put"]("Drive Mode", 4)
        device["put"]("Operating Mode", 4)
    args = dict(
        ids=[3, 1, 2],
        items={
            "Goal Position": [-1, -11, -1],
            "Profile Velocity": 3000,
            "Profile Acceleration": [600, 400, 500],
        },
        waitForCompletion=False,
    )
    return tools, args, devices, frames, state


def test_profile_group_uses_one_packet_per_item(profile_bus):
    tools, args, devices, frames, _ = profile_bus
    result = write(tools, **args)
    assert result["complete"]
    assert [(f[7], f[8]) for f in frames if f[7] in (3, 0x83, 0x93)] == [
        (0x83, 108),
        (0x83, 112),
        (0x83, 116),
    ]
    assert [d["get"]("Profile Acceleration") for d in devices] == [400, 500, 600]
    assert [d["get"]("Profile Velocity") for d in devices] == [3000] * 3
    assert [d["items"]["Goal Position"]["observed"] for d in result["devices"]] == [-1, -11, -1]
    # The previous three-device path sent 378 requests including verification.
    assert len(frames) < 378


@pytest.mark.parametrize("failure", ["mode_change", "profile_mismatch"])
def test_profile_failure_blocks_goal(profile_bus, monkeypatch, failure):
    from test_sdk_packets import api

    tools, args, devices, frames, state = profile_bus
    if failure == "mode_change":
        add = api.GroupSyncWrite.addParam

        def change_mode(group, device_id, data):
            added = add(group, device_id, data)
            if group.start_address == 116 and device_id == args["ids"][-1]:
                # The first device now rejects the negative goal from preflight.
                devices[2]["put"]("Operating Mode", 3)
            return added

        monkeypatch.setattr(api.GroupSyncWrite, "addParam", change_mode)
    else:
        state["drop_address"] = 112

    result = write(tools, **args)
    assert not result["complete"]
    assert [f[8] for f in frames if f[7] in (3, 0x83, 0x93)] == [108, 112]
    assert [d["get"]("Goal Position") for d in devices] == [0] * 3
    assert result["closureConfirmed"] and result["busReservationReleased"]
    if failure == "mode_change":
        assert result["outcome"] == "partial" and "bounds" in result["error"]
    else:
        assert result["outcome"] == "uncertain"
        assert [d["items"]["Profile Velocity"]["written"] for d in result["devices"]] == [
            None,
            3000,
            3000,
        ]


@pytest.mark.parametrize(
    "item, address", [("Profile Acceleration", 108), ("Profile Velocity", 112)]
)
def test_standalone_group_profile_uses_one_sync_packet(sdk_bus, item, address):
    tools, devices, frames, _ = registered_bus(sdk_bus, [XM, XM])
    r = write(tools, ids=[2, 1], items={item: [123, 456]})
    assert r["complete"] and r["instruction"] == "syncWrite"
    assert [(f[7], f[8]) for f in frames if f[7] in (3, 0x83, 0x93)] == [(0x83, address)]
    assert [d["get"](item) for d in devices] == [456, 123]
    assert [d["items"][item]["observed"] for d in r["devices"]] == [123, 456]


def test_mixed_profiles_use_bulk_for_each_layout(sdk_bus):
    tools, devices, frames, _ = registered_bus(sdk_bus, [PH, XM])
    requests = {
        "Goal Position": [2000, 1000],
        "Profile Acceleration": [10, 20],
        "Profile Velocity": [25, 50],
    }
    r = write(tools, targets=["motor2", "motor1"], items=requests, waitForCompletion=False)
    assert r["complete"] and [s["instruction"] for s in r["steps"]] == ["bulkWrite"] * 3
    assert [frame[7] for frame in frames if frame[7] in (3, 0x83, 0x93)] == [0x93] * 3
    for name, values in requests.items():
        assert [d["get"](name) for d in reversed(devices)] == values


@pytest.mark.parametrize(
    "name,value", [("Velocity Limit", 9), ("Acceleration Limit", 4), ("Bus Watchdog", 255)]
)
def test_group_preflight_checks_every_item_before_first_profile_packet(sdk_bus, name, value):
    tools, devices, frames, _ = registered_bus(sdk_bus, [XM, PH])
    devices[1]["put"](name, value)
    r = write(tools, ids=[1, 2], items=PROFILE, waitForCompletion=False)
    assert r["outcome"] == "not_written" and not r["complete"]
    assert not [f for f in frames if f[7] in (3, 0x83, 0x93)]


@pytest.mark.parametrize("item", ["Profile Acceleration", "Profile Velocity", "Profile Time"])
def test_group_profile_does_not_expand_hybrid_access(sdk_bus, item):
    b, devices, frames, _ = sdk_bus.bus([YM, YM])
    result = b.command(sdk_bus.request(devices, item=item))
    assert result["outcome"] == "not_written" and not result["transmission"]["attempted"]
    assert not sdk_bus.group_frames(frames, 2)


def test_direct_sdk_rechecks_drive_mode_after_snapshot(sdk_bus, monkeypatch):
    b, devices, frames, _ = sdk_bus.bus([XM, XM])
    request = sdk_bus.request(devices, item="Profile Velocity", values=[10, 32767])
    read = b.read

    def change(i, a, n):
        result = read(i, a, n)
        if i == 2 and a == 112:
            devices[1]["put"]("Drive Mode", 4)
        return result

    monkeypatch.setattr(b, "read", change)
    r = b.command(request)
    assert r["outcome"] == "not_written" and not r["transmission"]["attempted"]
    assert not sdk_bus.group_frames(frames, 2)


def test_profile_group_packet_limit_prevents_implicit_splitting():
    tools, d = rig(ids=[1])
    t = tools.session.target("motor1")
    opens = d.opens
    tools.session.targets = {f"motor{i}": dict(t, id=i) for i in range(203)}
    args = {"items": {"Profile Velocity": 10}}
    preview = write(tools, ids=list(range(202)), **args, dryRun=True)
    assert preview["packetBytes"] == 1024
    with pytest.raises(ValueError, match="exceeds one SDK packet"):
        write(tools, ids=list(range(203)), **args)
    assert d.opens == opens and not d.writes and not d.groups
