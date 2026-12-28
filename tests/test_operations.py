import pytest
from device import Device, MockLease
from test_policy import LIVE, call, register, setup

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
        tools, "read", **args, ids=list(range(1, 55)), address=0, length=512, synchronized=True
    )
    assert r["batchCount"] == 7 and len(r["devices"]) == 54
    assert all(len(row["items"]["raw"]["bytes"]) == 512 for row in r["devices"])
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
    assert len(register(tools, bauds=[6000000])) == 2
    assert len(tools.reg.items["custom/synthetic"]) == 8
    args = dict(targets=["motor1"], items={"Homing Offset": -433}, **LIVE)
    assert call(tools, "write", **args)["observed"] == -433
    result = call(tools, "read", targets=["motor1", "motor2"], items=["Homing Offset"], **LIVE)
    assert result["devices"][0]["items"]["Homing Offset"]["value"] == -433
    d.set("Torque Enable", 1)
    assert call(tools, "write", **args)["outcome"] == "not_written"
    d.set("Torque Enable", 0)
    assert (
        call(tools, "write", swapIds=dict(targets=["motor1", "motor2"], temporaryId=3), **LIVE)[
            "outcome"
        ]
        == "verified"
    )


def test_dual_axis_peer():
    d, write = motor("x_series/xl_series/2xl430-w250")
    d.set("Secondary(Shadow) ID", 1, 2)
    assert write("LED", 1)["outcome"] == "not_written"
    d.set("Torque Enable", 1, 2)
    assert write("ID", 4)["outcome"] == "not_written"
    assert not d.writes


@pytest.mark.parametrize("protocol,kind", [(1, "read"), (2, "read"), (2, "sync"), (2, "bulk")])
@pytest.mark.parametrize("payload", [[42], [42, 43, 44]])
def test_wrong_payload_width(monkeypatch, protocol, kind, payload):
    from test_sdk_packets import FakePort, api

    from cyclo_ai.dynamixel.sdk import Connection

    class WrongWidth(FakePort):
        def writePort(self, frame):
            if protocol == 1:
                packet = [255, 255, 1, len(payload) + 2, 0, *payload]
                packet.append(~sum(packet[2:]) & 255)
            else:
                packet = [255, 255, 253, 0, 1, len(payload) + 4, 0, 85, 0, *payload]
                crc = api.Protocol2PacketHandler().updateCRC(0, packet, len(packet))
                packet.extend([crc & 255, crc >> 8])
            self.buffer = packet
            return len(frame)

    monkeypatch.setattr(api, "PortHandler", WrongWidth)
    c = Connection(api).open("MOCK", 57600, 100, protocol)
    try:
        with pytest.raises(RuntimeError, match="width"):
            if kind == "sync":
                c.sync_read([1], 0, 2)
            elif kind == "bulk":
                c.bulk_read([{"id": i, "address": 0, "size": 2} for i in (1, 2)])
            else:
                c.read(1, 0, 2)
    finally:
        c.close()


@pytest.mark.parametrize(
    "protocol,length,sync", [(1, 256, False), (2, 1024, False), (2, 1024, True)]
)
def test_raw_read_spans_packets(monkeypatch, protocol, length, sync):
    from test_sdk_packets import FakePort, api

    class Raw(FakePort):
        def writePort(self, frame):
            bytes(frame)
            if protocol == 1:
                if frame[4] == 1:
                    return super().writePort(frame)
                address, size = frame[5:7]
                assert size <= 248
                self.values[address] = list(range(address, address + size))
                return super().writePort(frame)
            if frame[7] == 1:
                return super().writePort(frame)
            address = int.from_bytes(frame[8:10], "little")
            size = int.from_bytes(frame[10:12], "little")
            assert size <= 1020
            packet = [255, 255, 253, 0, 1, (size + 4) & 255, (size + 4) >> 8, 85, 0]
            packet.extend(i % 256 for i in range(address, address + size))
            crc = api.Protocol2PacketHandler().updateCRC(0, packet, len(packet))
            self.buffer = packet + [crc & 255, crc >> 8]
            return len(frame)

    monkeypatch.setattr(api, "PortHandler", Raw)
    tools = Tools({}, lease=MockLease)
    args = {
        "port": "MOCK",
        "ids": [1],
        "baud": 57600,
        "protocol": protocol,
        "address": 0,
        "length": length,
        "synchronized": sync,
    }
    assert not call(tools, "read", **args)["executed"]
    r = call(tools, "read", **args, **LIVE)
    assert r["outcome"] == "read", r
    assert len(r["devices"]) == 1
    raw = r["devices"][0]["items"]["raw"]
    assert raw["id"] == 1 and raw["bytes"] == [i % 256 for i in range(length)]


def test_read_checks_length_after_removing_stuffing(monkeypatch):
    from test_sdk_packets import FakePort, api

    from cyclo_ai.dynamixel.sdk import Connection

    class Stuffed(FakePort):
        def writePort(self, frame):
            packet = [255, 255, 253, 0, 1, 9, 0, 85, 0, 255, 255, 253, 253, 42]
            crc = api.Protocol2PacketHandler().updateCRC(0, packet, len(packet))
            self.buffer = packet + [crc & 255, crc >> 8]
            return len(frame)

    monkeypatch.setattr(api, "PortHandler", Stuffed)
    c = Connection(api).open("MOCK", 57600, 100, 2)
    try:
        assert c.read(1, 0, 4) == [255, 255, 253, 42]
        with pytest.raises(RuntimeError, match="width"):
            c.read(1, 0, 5)
    finally:
        c.close()


def test_read_contiguous_fields_in_one_protocol2_packet(monkeypatch):
    from test_sdk_packets import FakePort, api

    ports = []

    class GroupPort(FakePort):
        def __init__(self, name):
            super().__init__(name)
            self.model = 1020
            self.values[6] = [self.firmware]
            ports.append(self)

        def writePort(self, packet):
            if packet[7] != 0x82:
                assert packet[7] in (1, 2)
                return super().writePort(packet)
            self.sent.append(list(packet))
            for device_id in packet[12:-2]:
                values = [device_id, 0, 2, 0, 0, 0, device_id, 8, 0, 0]
                reply = [255, 255, 253, 0, device_id, len(values) + 4, 0, 85, 0, *values]
                crc = api.PacketHandler(2).updateCRC(0, reply, len(reply))
                self.buffer.extend([*reply, crc & 255, crc >> 8])
            return len(packet)

    monkeypatch.setattr(api, "PortHandler", GroupPort)
    tools = Tools({}, lease=MockLease)
    register(tools)
    ports.clear()
    fields = ["Present Position", "Present Current", "Present Velocity"]
    result = call(tools, "read", targets=["motor1", "motor2"], items=fields, **LIVE)
    assert result["complete"] and result["batchCount"] == 1
    assert len(ports) == 1 and not ports[0].is_open
    assert [p[7:-2] for p in ports[0].sent if p[4] == 254] == [[0x82, 126, 0, 10, 0, 1, 2]]
    for row in result["devices"]:
        values = row["items"]
        assert values["Present Current"]["bytes"] == [row["id"], 0]
        assert values["Present Velocity"]["rawUnsigned"] == 2
        assert values["Present Position"]["rawUnsigned"] == 2048 + row["id"]
