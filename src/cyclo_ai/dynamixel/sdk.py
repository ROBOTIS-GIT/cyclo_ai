"""One direct, synchronous connection to the pinned ROBOTIS packet handlers."""

import os
from functools import lru_cache
from time import monotonic, sleep

from .cancellation import checkpoint
from .registry import Registry, write_request
from .transports import TransportClosureError, port_class
from .validation import packet_layout, require_group_item, validate_write

# The SDK limits the status length field to 250 (P1) or 1024 (P2).
# P2 can add a stuffing byte for every three payload bytes.
MAX_PAYLOAD = {1: 250 - 2, 2: 1024 - 4}
RAW_CHUNK = {1: 244, 2: MAX_PAYLOAD[2] * 3 // 4}
WRITE_INSTRUCTIONS = {0x03, 0x83, 0x93}  # WRITE, SYNC_WRITE, BULK_WRITE


class DeviceStatusError(RuntimeError):
    kind = "device-status"


class CommunicationError(RuntimeError):
    def __init__(self, message, result):
        super().__init__(message)
        self.result = result
        self.kind = "no-response" if result == -3001 else "communication"


def sdk():
    from .upstream import dynamixel_sdk

    return dynamixel_sdk


def ports():
    checkpoint()
    from serial.tools import list_ports

    return [
        {
            "path": p.device,
            "description": p.description,
            "serialNumber": p.serial_number,
            "manufacturer": p.manufacturer,
            "product": p.product,
            "interface": p.interface,
            "location": p.location,
            "vid": p.vid,
            "pid": p.pid,
        }
        for p in list_ports.comports()
    ]


def raw_ping(handler, port, device_id, protocol):
    """Use SDK packet parsing; P1 presence must not depend on its extra model READ."""
    if protocol not in [1, 2] or not 0 <= device_id <= (253 if protocol == 1 else 252):
        raise ValueError("Bounded unicast Protocol 1/2 only")
    tx = [0] * (6 if protocol == 1 else 10)
    if protocol == 1:
        tx[2] = device_id
        tx[3] = 2
        tx[4] = 1
    else:
        tx[4] = device_id
        tx[5] = 3
        tx[7] = 1
    packet, result, error = handler.txRxPacket(port, tx)
    if result == -3001:
        return None
    if result != 0:
        raise RuntimeError("Ping communication error: " + handler.getTxRxResult(result))
    actual = packet[2 if protocol == 1 else 4]
    if actual != device_id:
        raise RuntimeError("Unexpected status responder ID")
    out = {"id": actual, "present": True}
    if error:
        return {**out, "statusError": handler.getRxPacketError(error)}
    if protocol == 2:
        if len(packet) < 14:
            raise RuntimeError("Incomplete Protocol 2 Ping identity payload")
        out.update(modelNumber=packet[9] | packet[10] << 8, firmwareVersion=packet[11])
    return out


class _Binding:
    def bind(self, r):
        checkpoint()
        self.bound = None
        catalog = self.registry.catalog
        m = next(
            (
                m
                for m in catalog["models"]
                if m["catalogId"] == r["catalogId"]
                and m["kind"] in ["actuator", "controller", "sensor"]
            ),
            None,
        )
        if not m or self.protocol not in m["protocols"] or r["model"] not in m["modelNumbers"]:
            raise ValueError("Invalid source-bound identity")
        if m.get("customHash") and (
            r.get("tableHash") != m["customHash"] or r["firmware"] not in m["customFirmwares"]
        ):
            raise ValueError("Custom contract hash/firmware changed")
        if m["dualAxis"] and (len(r.get("peerIds", [])) != 1 or r["id"] in r.get("peerIds", [])):
            raise ValueError("Distinct dual-axis peer cohort is required")
        for device_id in [r["id"]] + r.get("peerIds", []):
            proof = self.ping(device_id)
            if not proof:
                raise RuntimeError("Identity disappeared before binding")
            if "statusError" in proof:
                raise DeviceStatusError(proof["statusError"])
            if self.protocol == 2 and (
                proof.get("modelNumber") != r["model"]
                or proof.get("firmwareVersion") != r["firmware"]
            ):
                raise ValueError("Protocol2 Ping model/firmware mismatch")
            if r.get("identityMode") == "ping-payload":
                if self.protocol != 2:
                    raise ValueError("Read-unavailable identity requires Protocol2 Ping")
                continue
            model = int.from_bytes(bytes(self.read(device_id, 0, 2)), "little")
            fw = m["registers"]["Firmware Version"]
            firmware = int.from_bytes(
                bytes(self.read(device_id, fw["address"], fw["width"])), "little"
            )
            if model != r["model"] or firmware != r["firmware"]:
                raise ValueError("Binding identity mismatch")
        self.bound = (m, r)
        return {"bound": True}


class Verification(_Binding):
    """Read-only checks for one motor, within one validation pass."""

    def __init__(self, connection):
        self.registry = connection.registry
        self.port = connection.port
        self.protocol = connection.protocol
        self.read = lru_cache(maxsize=32)(connection.read)
        self.ping = lru_cache(maxsize=2)(connection.ping)


class Connection(_Binding):
    def __init__(self, api=None, registry=None):
        self.api = api or sdk()
        self.registry = registry or Registry(os.environ.get("CYCLO_PRODUCTS_CUSTOM_TABLES"))
        self.custom = self.registry.custom
        self.port = self.handler = self.protocol = self.bound = self._last_write_item = None

    def open(self, port, baud, timeout, protocol):
        checkpoint()
        if self.port is not None:
            raise ValueError("Close the existing transport first")

        if protocol not in [1, 2]:
            raise ValueError("Explicit Protocol 1 or 2 is required; SDK fallback is prohibited")

        if not 10 <= timeout <= 200:
            raise ValueError("Invalid bounded packet timeout")
        api = self.api

        class BoundedPort(port_class(api, port)):
            write_attempted = False
            broadcast_deadline = None

            def getBaudRate(self):
                return baud

            def setPacketTimeoutMillis(self, ms):
                if self.broadcast_deadline is not None:
                    self.window_end = monotonic() + ms / 1000
                return super().setPacketTimeoutMillis(ms)

            def isPacketTimeout(self):
                if self.broadcast_deadline is not None:
                    checkpoint()
                    if monotonic() >= self.broadcast_deadline:
                        raise TimeoutError("Broadcast Ping exceeded the scan budget")
                    if monotonic() >= self.window_end:
                        return True
                return super().isPacketTimeout()

            def readPort(self, length):
                data = super().readPort(length)
                if self.broadcast_deadline is not None:
                    self.broadcast_data.extend(data)
                    # The SDK stops reading at 252 frames, even though ID 0 is valid.
                    if len(self.broadcast_data) >= 252 * 14:
                        raise RuntimeError(
                            "Broadcast Ping response buffer full. Scan explicit IDs."
                        )
                    if not data:
                        sleep(0.001)
                return data

            def writePort(self, packet):
                # A validation read also calls writePort. Only count the WRITE itself.
                if packet[4 if protocol == 1 else 7] in WRITE_INSTRUCTIONS:
                    checkpoint()
                    self.write_attempted = True
                return super().writePort(packet)

            def setPacketTimeout(self, packet_length):
                # Large group replies share one SDK timeout. Include wire time
                # and worst-case stuffing without extending short scan probes.
                if packet_length > 16:
                    wire_ms = (packet_length * 4 // 3) * 10000 / baud
                    self.setPacketTimeoutMillis(max(timeout, wire_ms + 20))
                else:
                    self.setPacketTimeoutMillis(timeout)

        self.port = BoundedPort(port)
        self.handler = api.PacketHandler(protocol)
        if protocol == 2:
            # This pinned SDK's txPacket ignores addStuffing's returned buffer.
            # Preserve the SDK algorithm while making its result visible in place.
            sdk_add_stuffing = self.handler.addStuffing

            def add_stuffing_in_place(packet):
                packet[:] = sdk_add_stuffing(packet)
                return packet

            self.handler.addStuffing = add_stuffing_in_place
        self.protocol = protocol
        try:
            if not self.port.setBaudRate(baud):
                raise RuntimeError("Official SDK does not support this host baud")
        except Exception:
            self.close()
            raise
        return self

    def can_baud(self, baud):
        return self.port.getCFlagBaud(baud) > 0

    def ping(self, device_id):
        checkpoint()
        return raw_ping(self.handler, self.port, device_id, self.protocol)

    def broadcast_ping(self, deadline):
        """Use the SDK to transmit and validate CRCs, then check discarded status fields."""
        checkpoint()
        if self.protocol != 2:
            raise ValueError("Broadcast Ping requires Protocol 2")
        if monotonic() >= deadline:
            raise TimeoutError("Scan budget exhausted before Broadcast Ping")
        port = self.port
        data = port.broadcast_data = bytearray()
        port.broadcast_deadline = deadline
        try:
            replies, result = self.handler.broadcastPing(port)
        finally:
            port.broadcast_deadline = None
            port.is_using = False
        checkpoint()
        if result == -3001 and not data:
            return {}
        self.check(result, 0)
        # The SDK returns a dict keyed by ID. Duplicate replies and damaged
        # frames can disappear from that dict even when it reports success.
        if len(data) != 14 * len(replies):
            raise RuntimeError("Duplicate or malformed Broadcast Ping replies")
        for offset in range(0, len(data), 14):
            frame = data[offset : offset + 14]
            if frame[:4] != b"\xff\xff\xfd\x00" or frame[4] > 252 or frame[5:8] != b"\x07\x00\x55":
                raise RuntimeError("Invalid Broadcast Ping status packet")
            self.check(0, frame[8])
        return replies

    def sync_read(self, ids, address, size):
        checkpoint()
        if (
            self.protocol != 2
            or not isinstance(ids, list)
            or not 1 <= len(ids) <= 16
            or len(set(ids)) != len(ids)
            or any(type(i) is not int or not 0 <= i <= 252 for i in ids)
            or type(size) is not int
            or not 1 <= size <= MAX_PAYLOAD[self.protocol]
            or size * len(ids) > 4096
            or type(address) is not int
            or not 0 <= address <= 65536 - size
        ):
            raise ValueError("Invalid bounded Protocol2 Sync Read")
        self.check(self.handler.syncReadTx(self.port, address, size, ids, len(ids), False), 0)
        responses = []
        for device_id in ids:
            data = self._read_status(device_id, size)
            responses.append({"id": device_id, "bytes": data})
        return responses

    @property
    def write_attempted(self):
        return self.port.write_attempted

    def write(self, device_id, address, data, expect_status=True):
        self.port.write_attempted = False
        checkpoint()
        r = dict(id=device_id, address=address, data=list(data))
        validate_write(self, r)
        item = self._last_write_item
        no_reply = not expect_status
        if no_reply:
            rule = item["write"] if item else {}
            intended = item and (
                rule["kind"] == "protocol-transition"
                or rule["kind"] == "return-level"
                and int.from_bytes(bytes(r["data"]), "little") < 2
            )
            m, b = self.bound
            status = m["registers"].get("Status Return Level")
            current = (
                0
                if b.get("identityMode") == "ping-payload"
                else int.from_bytes(
                    bytes(self.read(b["id"], status["address"], status["width"])), "little"
                )
                if status
                else 2
            )
            if not intended and current != 1 and b.get("identityMode") != "ping-payload":
                raise ValueError(
                    "Tx-only requires a documented current/new reply policy or protocol transition"
                )
            checkpoint()
            result = self.handler.writeTxOnly(
                self.port, r["id"], r["address"], len(r["data"]), r["data"]
            )
            self.check(result, 0)
            return {
                "transmitted": True,
                "acknowledgement": "not requested under documented reply/transition policy",
            }
        checkpoint()
        result, error = self.handler.writeTxRx(
            self.port, r["id"], r["address"], len(r["data"]), r["data"]
        )
        self.check(result, error)
        return {"acknowledged": True}

    def write_group(self, request):
        """Validate every named target before one SDK group packet; never retry."""
        result = {"outcome": "not_written", "items": [], "transmission": {"attempted": False}}
        saved_bound = self.bound
        try:
            entries = request["entries"]
            checkpoint()
            if not isinstance(entries, list) or not 2 <= len(entries) <= 253:
                raise ValueError("Choose 2..253 distinct primary targets")
            ids = [e["id"] for e in entries]
            if len(set(ids)) != len(ids) or any(
                type(i) is not int or not 0 <= i <= (253 if self.protocol == 1 else 252)
                for i in ids
            ):
                raise ValueError("Invalid group primary IDs")
            plans = []
            for e in entries:
                if e.get("identityMode") or type(e.get("value")) is not int:
                    raise ValueError(
                        "Group writes require readable identities and raw integer values"
                    )
                self.bind(e)
                m, _ = self.bound
                inventory = next(
                    x for x in self.registry.inventory["models"] if x["catalogId"] == m["catalogId"]
                )
                item = next((x for x in inventory["items"] if x["key"] == e["tableItem"]), None)
                require_group_item(item)
                model = dict(m, observedFirmware=e["firmware"], protocol=self.protocol)
                data = write_request(model, item, e["value"])
                payload = {"id": e["id"], "address": item["address"], "data": data}
                before = self.read(e["id"], item["address"], item["width"])
                plans.append((e, item, payload))
                result["items"].append(
                    {
                        "id": e["id"],
                        "item": item["key"],
                        "requested": e["value"],
                        "before": before,
                        "verification": "pending",
                    }
                )
            instruction, packet_bytes, same = packet_layout(plans, self.protocol)
            if request.get("instruction") != instruction:
                raise ValueError("Unsupported group instruction/layout")
            first = plans[0][1]
            group = (
                self.api.GroupSyncWrite(self.port, self.handler, first["address"], first["width"])
                if same
                else self.api.GroupBulkWrite(self.port, self.handler)
            )
            for e, item, payload in plans:
                added = (
                    group.addParam(e["id"], payload["data"])
                    if same
                    else group.addParam(e["id"], item["address"], item["width"], payload["data"])
                )
                if not added:
                    raise ValueError("SDK rejected group parameters")
            # Fresh checks after all snapshots and packet assembly. The binding
            # and item rules may read the same identity fields within this pass.
            for e, _, payload in plans:
                checks = Verification(self)
                checks.bind(e)
                validate_write(checks, payload)
            checkpoint()
            result["identityVerifiedBefore"] = True
            result["instruction"] = instruction
            result["packetBytes"] = packet_bytes
            self.port.write_attempted = False
            try:
                self.check(group.txPacket(), 0)
            finally:
                result["transmission"]["attempted"] = self.write_attempted
            result["transmission"].update(
                transmitted=True, acknowledgement="none: broadcast group write"
            )
            for n, (e, item, _) in enumerate(plans):
                try:
                    self.bind(e)
                    data = self.read(e["id"], item["address"], item["width"])
                    value = int.from_bytes(
                        bytes(data), "little", signed=item["write"]["encoding"] == "twos-complement"
                    )
                    rule = item["write"]
                    equivalent = next(
                        (
                            x["effective"]
                            for x in rule.get("normalizationTable", [])
                            if x["input"][0] <= e["value"] <= x["input"][1]
                        ),
                        None,
                    )
                    verified = (
                        value == e["value"]
                        or value in rule.get("readbackValues", [])
                        or value == equivalent
                    )
                    result["items"][n].update(
                        observed=value,
                        bytes=data,
                        verification="verified" if verified else "mismatch",
                    )
                except Exception as error:
                    result["items"][n].update(verification="unknown", error=str(error))
            result["outcome"] = (
                "verified"
                if all(x["verification"] == "verified" for x in result["items"])
                else "uncertain"
            )
        except Exception as error:
            result["outcome"] = (
                "uncertain" if result["transmission"]["attempted"] else "not_written"
            )
            result["error"] = str(error)
        finally:
            self.bound = saved_bound
            self._last_write_item = None
        return result

    def bulk_read(self, entries):
        checkpoint()
        if not isinstance(entries, list) or not 2 <= len(entries) <= 16:
            raise ValueError("Bulk Read requires 2..16 entries per batch")
        ids = [e["id"] for e in entries]
        if len(set(ids)) != len(ids) or any(
            type(i) is not int or not 0 <= i <= (253 if self.protocol == 1 else 252) for i in ids
        ):
            raise ValueError("Invalid Bulk Read IDs")
        params = []
        total = 0
        for e in entries:
            address, size = e["address"], e["size"]
            if (
                type(size) is not int
                or not 1 <= size <= MAX_PAYLOAD[self.protocol]
                or type(address) is not int
                or not 0 <= address <= 65536 - size
            ):
                raise ValueError("Invalid bounded Bulk Read")
            if self.protocol == 1:
                model = next(
                    (
                        m
                        for m in self.registry.catalog["models"]
                        if m["catalogId"] == e.get("catalogId")
                    ),
                    None,
                )
                if (
                    not model
                    or model.get("customHash")
                    or not model["catalogId"].startswith(("mx_series/", "x_series/"))
                    or "xl-320" in model["catalogId"]
                    or 1 not in model["protocols"]
                    or size > 244
                    or address + size > 256
                ):
                    raise ValueError("Protocol1 Bulk Read unsupported for this catalog/layout")
                # Verify actual model rather than trusting a caller-provided catalog ID.
                actual = int.from_bytes(bytes(self.read(e["id"], 0, 2)), "little")
                if actual not in model["modelNumbers"]:
                    raise ValueError("Bulk Read model identity mismatch")
                params.extend([size, e["id"], address])
            else:
                params.extend([e["id"], address & 255, address >> 8, size & 255, size >> 8])
            total += size
        if total > 4096:
            raise ValueError("Bulk Read response budget exceeded")
        # The pinned GroupBulkRead wrapper has an incompatible P1 signature and
        # drops status errors. Use its packet handler API and check every response.
        if self.protocol == 1:
            self.check(self.handler.bulkReadTx(self.port, params, len(params)), 0)
        else:
            self.check(self.handler.bulkReadTx(self.port, params, len(params), False), 0)
        responses = []
        for e in entries:
            data = self._read_status(e["id"], e["size"])
            responses.append({"id": e["id"], "bytes": data})
        return responses

    def read(self, device_id, address, size):
        checkpoint()
        if (
            not 0 <= device_id <= (253 if self.protocol == 1 else 252)
            or not 1 <= size <= MAX_PAYLOAD[self.protocol]
            or not 0 <= address <= 65536 - size
            or self.protocol == 1
            and address + size > 256
        ):
            raise ValueError("Invalid bounded register read")
        self.check(self.handler.readTx(self.port, device_id, address, size), 0)
        return self._read_status(device_id, size)

    def _read_status(self, device_id, size):
        # readRx slices by requested width and can include checksum bytes.
        # rxPacket checks the CRC and updates LENGTH after removing stuffing.
        checkpoint()
        if self.protocol == 1:
            packet, result = self.handler.rxPacket(self.port)
            self.check(result, 0)
            responder, width, start = packet[2], packet[3] - 2, 5
        else:
            packet, result = self.handler.rxPacket(self.port, False)
            self.check(result, 0)
            responder, width, start = packet[4], (packet[5] | packet[6] << 8) - 4, 9
        if responder != device_id:
            raise RuntimeError("Unexpected status responder ID")
        self.check(0, packet[start - 1])
        if width != size:
            raise RuntimeError(f"Unexpected register read width {width}, expected {size}")
        return packet[start : start + size]

    def check(self, result, error):
        if result != 0:
            raise CommunicationError(self.handler.getTxRxResult(result), result)
        if error:
            raise DeviceStatusError("Device status error: " + self.handler.getRxPacketError(error))

    def close(self):
        old = self.port
        self.port = None
        self.bound = None
        if old is not None and old.is_open:
            try:
                old.closePort()
            except Exception as exc:
                raise TransportClosureError(
                    "Transport closure unconfirmed; do not reconnect or retry"
                ) from exc
