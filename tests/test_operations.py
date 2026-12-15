from device import Device, MockLease
from test_policy import LIVE, call, select, setup

from cyclo_ai.dynamixel.bus import Link
from cyclo_ai.dynamixel.control import Write
from cyclo_ai.dynamixel.registry import Registry
from cyclo_ai.dynamixel.sdk import DeviceStatusError
from cyclo_ai.tools import Tools

REG = Registry()


def motor(cid="x_series/xm_series/xm430-w350"):
    model = next(m for m in REG.models if m["catalogId"] == cid)
    d = Device(REG, model)
    link = Link(lambda *args: d.connect("mock", *args))
    return d, lambda k, v: Write(REG, link, d.target, k, v).run()


def test_protocol_handoff_and_status():
    d, write = motor()
    for level in (1, 0):
        r = write("Status Return Level", level)
        assert r["outcome"] == ("verified" if level else "transmitted-unverifiable")
        assert not d.writes[-1][-1]
    assert write("LED", 1)["outcome"] == "transmitted-unverifiable"
    assert write("Status Return Level", 2)["outcome"] == "verified"
    r = write("Protocol Type", 1)
    assert r["outcome"] == "verified" and r["location"]["protocol"] == 1
    assert not d.writes[-1][-1]


def test_pending_watchdog():
    d, write = motor("y_series/ym070-210-a051-rh")
    d.pending = True
    assert write("Hybrid Save", 1)["outcome"] == "accepted-pending"
    d.set("Bus Watchdog", 65535)
    assert write("Goal Current", 0)["outcome"] == "not_written"
    assert write("Bus Watchdog", 0)["outcome"] == "verified"


def test_device_error():
    d, write = motor()

    def fail(*args):
        raise DeviceStatusError("refused")

    d.write = fail
    assert write("LED", 0)["outcome"] == "uncertain"


def test_alias_mapping_change_and_cycle():
    d, write = motor()
    key = "Indirect Address 1"
    d.set(key, d.rows["Indirect Data 1"]["address"])
    assert write("Indirect Data 1", 1)["outcome"] == "not_written"
    d.set(key, d.rows["LED"]["address"])
    d.bind = lambda b: d.set(key, d.rows["Torque Enable"]["address"])
    assert write("Indirect Data 1", 1)["outcome"] == "not_written"
    assert not d.writes


def test_raw_batched_and_unknown():
    tools, d = setup(range(1, 55))
    args = dict(port="mock", baud=57600, protocol=2, **LIVE)
    d.target["model"] = 65001
    r = call(
        tools, "read_raw", **args, ids=list(range(1, 55)), address=0, length=512, synchronized=True
    )
    assert r["batchCount"] == 7 and len(r["items"]) == 54
    assert call(tools, "ping", **args, id=1)["identities"][0]["modelNumber"] == 65001
    assert not tools.session.targets


def test_custom(tmp_path):
    from custom_fixture import profile

    path, _ = profile(tmp_path)
    tools = Tools({"CYCLO_PRODUCTS_CUSTOM_TABLES": str(path)}, lease=MockLease)
    d = Device(tools.reg, tools.reg.candidates(65000)[0], baud=6000000, ids=[1, 2])
    d.target["firmware"] = 6
    for i in (1, 2):
        d.set("Firmware Version", 6, i)
    tools.connect = d.connect
    assert len(select(tools, bauds=[6000000])) == 2
    assert call(tools, "table", catalogId="custom/synthetic")["totalMatched"] == 8
    args = dict(target="m1", item="Homing Offset", value=-433, **LIVE)
    assert call(tools, "write", **args)["observed"] == -433
    assert (
        call(tools, "read_many", targets=["m1", "m2"], item="Homing Offset", **LIVE)["items"][0][
            "value"
        ]
        == -433
    )
    d.set("Torque Enable", 1)
    assert call(tools, "write", **args)["outcome"] == "not_written"
    d.set("Torque Enable", 0)
    assert (
        call(tools, "swap_ids", targetA="m1", targetB="m2", temporaryId=3, **LIVE)["outcome"]
        == "verified"
    )


def test_dual_axis_peer():
    d, write = motor("x_series/xl_series/2xl430-w250")
    d.set("Secondary(Shadow) ID", 1, 2)
    assert write("LED", 1)["outcome"] == "not_written"
    d.set("Torque Enable", 1, 2)
    assert write("ID", 4)["outcome"] == "not_written"
    assert not d.writes
