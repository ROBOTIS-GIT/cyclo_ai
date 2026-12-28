"""Recheck the binding, bytes and live conditions immediately before transmission."""

import re

from .table_conditions import live as table_live
from .table_conditions import scalar as table_scalar


def resolve_alias(items, origin, connection, device_id):
    names = {i["name"]: i for i in items}
    mapping_evidence = {}

    def alias_at(address):
        return next(
            (
                i
                for i in items
                if i["address"] == address and i["name"].startswith("Indirect Data ")
            ),
            None,
        )

    def resolve_byte(data_item, seen=None, depth=0):
        seen = set() if seen is None else set(seen)
        if depth >= 8 or data_item["key"] in seen:
            raise ValueError("Indirect cycle/traversal limit")
        seen.add(data_item["key"])
        mapping = names.get("Indirect Address " + data_item["name"].removeprefix("Indirect Data "))
        if not mapping or mapping["write"]["status"] != "resolved":
            raise ValueError("Indirect mapping unresolved")
        address = int.from_bytes(
            bytes(connection.read(device_id, mapping["address"], mapping["width"])), "little"
        )
        bounds = mapping["write"].get("bounds")
        if bounds and not bounds[0] <= address <= bounds[1]:
            raise ValueError("Indirect mapping outside documented domain")
        mapping_evidence[mapping["key"]] = address
        child = alias_at(address)
        if child:
            return resolve_byte(child, seen, depth + 1)
        fields = [
            i
            for i in items
            if not i["name"].startswith("Indirect Data ")
            and i["address"] <= address < i["address"] + i["width"]
        ]
        if len(fields) != 1:
            raise ValueError("Unknown/reserved/ambiguous indirect target")
        return fields[0], address - fields[0]["address"]

    if origin["write"]["kind"] == "indirect-data":
        item, offset = resolve_byte(origin)
        start = origin["address"] - offset

        for n in range(item["width"]):
            data_item = alias_at(start + n)
            if not data_item:
                raise ValueError("Incomplete indirect byte group")
            target, part = resolve_byte(data_item)
            if target["key"] != item["key"] or part != n:
                raise ValueError("Nonsequential/mixed indirect target group")
        if item["name"].startswith("Indirect Address ") and item["key"] in mapping_evidence:
            raise ValueError("Self-modifying alias mapping cannot be atomic")

        return item, offset, start, mapping_evidence


def validate_write(connection, r):
    if not connection.bound:
        raise ValueError("No verified source-bound configuration target")
    m, b = connection.bound
    if r["id"] != b["id"]:
        raise ValueError(
            "Write must address the selected primary target; peer IDs are preconditions only"
        )
    if b.get("tableItem"):
        return validate_table_write(connection, r, m, b)
    if m.get("customHash"):
        entry = next(
            e for e in connection.registry.inventory["models"] if e["catalogId"] == m["catalogId"]
        )
        matches = [
            i
            for i in entry["items"]
            if i["address"] == r["address"] and i["width"] == len(r["data"])
        ]
        if len(matches) != 1:
            raise ValueError("Custom write address/width mismatch")
        return validate_table_write(connection, r, m, {**b, "tableItem": matches[0]["key"]})
    allowed = set()
    for c in m["capabilities"].values():
        if c["status"] != "resolved":
            continue
        allowed.update(c.get("channels", []))
        allowed.update(c.get("registers", []))
        if c.get("register"):
            allowed.add(c["register"])
        # Legacy named grants exclude mode fields; generic items use canonical rules above.
    matches = [
        (name, reg)
        for name, reg in m["registers"].items()
        if name in allowed
        and reg["address"] == r["address"]
        and reg["width"] == len(r["data"])
        and reg["access"] == "RW"
    ]
    if len(matches) != 1 or any(not isinstance(x, int) or not 0 <= x <= 255 for x in r["data"]):
        raise ValueError("Write is not a typed named configuration capability")
    name, reg = matches[0]
    value = int.from_bytes(r["data"], "little")
    if reg["range"] and not reg["range"][0] <= value <= reg["range"][1]:
        raise ValueError("Value outside source range")
    items = connection.registry.items[m["catalogId"]]
    row = next(i for i in items if i["name"] == name)
    return validate_table_write(connection, r, m, {**b, "tableItem": row["key"]})


PROFILE_ITEMS = ("Profile Acceleration", "Profile Velocity")


def require_group_item(item):
    if (
        not item
        or item["memory"] != "RAM"
        or item["write"].get("kind") != "direct"
        or item["readStatus"] != "resolved-raw"
        or (item["name"].startswith("Profile ") and item["name"] not in PROFILE_ITEMS)
        or re.search(r"^(.*Limit$|.*Mode.*|Lock$|.*Watchdog$|Secondary)", item["name"])
    ):
        raise ValueError(
            "Group writes require a direct readable RAM item without configuration side effects"
        )


def validate_table_write(connection, r, m, b):
    entry = next(
        (e for e in connection.registry.inventory["models"] if e["catalogId"] == m["catalogId"]),
        None,
    )
    origin = (
        next((i for i in entry["items"] if i["key"] == b["tableItem"]), None) if entry else None
    )
    if not origin or origin["write"]["status"] != "resolved":
        raise ValueError("Item semantics are not source-resolved")
    items = entry["items"]
    names = {i["name"]: i for i in items}
    data = r["data"]
    item = origin
    if any(type(x) != int or not 0 <= x <= 255 for x in data):
        raise ValueError("Invalid typed item byte payload")

    if origin["write"]["kind"] == "indirect-data":
        item, _, start, mapping_evidence = resolve_alias(items, origin, connection, b["id"])
        if r["address"] != start or len(data) != item["width"]:
            raise ValueError("Complete indirect item frame mismatch")

        expected = {v["item"]: v["value"] for v in b.get("expectedAliasMappings", [])}
        if not expected or expected != mapping_evidence:
            raise ValueError("Indirect mapping changed after confirmed intent")
    elif r["address"] != item["address"] or len(data) != item["width"]:
        raise ValueError("Typed item address/width mismatch")
    if b.get("expectedEffectiveItem") and b["expectedEffectiveItem"] != item["key"]:
        raise ValueError("Effective item changed after confirmation")
    if item["access"] not in ["RW", "R/RW"] or item["write"]["status"] != "resolved":
        raise ValueError("Indirect/direct item access is read-only or unresolved")
    rule = item["write"]
    value = int.from_bytes(bytes(data), "little", signed=rule["encoding"] == "twos-complement")
    table_scalar(rule, item, value, b["firmware"], connection.protocol)

    def read(name, device_id=b["id"]):
        row = names.get(name)
        if not row or row["readStatus"] != "resolved-raw":
            raise ValueError("Required precondition item is unresolved")
        return int.from_bytes(
            bytes(connection.read(device_id, row["address"], row["width"])),
            "little",
            signed=row["encoding"] == "twos-complement",
        )

    expected_values = {
        "Model Number": b["model"],
        "Firmware Version": b["firmware"],
        "ID": b["id"],
        "Baud Rate": m["bauds"].get(str(connection.port.baudrate)),
    }
    if b.get("identityMode") != "ping-payload":
        for device_id in [b["id"], *b.get("peerIds", [])]:
            expected_values["ID"] = device_id
            for name, expected in expected_values.items():
                if name in names and read(name, device_id) != expected:
                    raise ValueError("Bound identity/rate changed")
    if b.get("identityMode") == "ping-payload":
        proof = connection.ping(b["id"])
        if (
            connection.protocol != 2
            or not proof
            or proof.get("modelNumber") != b["model"]
            or proof.get("firmwareVersion") != b["firmware"]
        ):
            raise ValueError("Protocol2 Ping identity changed before write")
    # Packet-handler identity proves active wire protocol. A conflicting Y
    # Protocol Type3 row is not substituted for transport protocol2.
    if (
        b.get("identityMode") != "ping-payload"
        and "Protocol Type" in names
        and names["Protocol Type"]["write"]["status"] != "manufacturer-unresolved"
        and any(
            read("Protocol Type", i) != connection.protocol
            for i in [b["id"], *b.get("peerIds", [])]
        )
    ):
        raise ValueError("Bound protocol changed")

    def peer_read(name, expected):
        if m["dualAxis"]:
            if len(b.get("peerIds", [])) != 1 or b["id"] in b["peerIds"]:
                raise ValueError("Distinct dual-axis peer required")
            for device_id in b["peerIds"]:
                if read(name, device_id) != expected:
                    raise ValueError("Documented peer item condition failed")

    if m["dualAxis"] and (origin["write"]["kind"] == "indirect-data" or item["memory"] != "EEPROM"):
        shadow = next((n for n in ["Secondary ID", "Secondary(Shadow) ID"] if n in names), None)
        if shadow:
            for peer in b.get("peerIds", []):
                if read(shadow, peer) == b["id"]:
                    raise ValueError(
                        "Known peer secondary listener would receive this one-target RAM write"
                    )
    table_live(
        rule,
        value,
        read,
        b["firmware"],
        connection.protocol,
        has_item=lambda n: n in names,
        peer_read=peer_read,
    )
    if rule["kind"] == "id-transition" and value != b["id"] and connection.ping(value):
        raise ValueError("Destination ID already responds; no write")
    if rule["kind"] == "baud-transition":
        rates = [int(k) for k, v in m["bauds"].items() if v == value]
        if len(rates) != 1 or connection.port.getCFlagBaud(rates[0]) <= 0:
            raise ValueError("Destination baud is unavailable in the official SDK")
    connection._last_write_item = item


def packet_layout(plans, protocol):
    if len({item["name"] for _, item, _ in plans}) != 1:
        raise ValueError("Group writes require one common named item")
    same = all(
        i["address"] == plans[0][1]["address"] and i["width"] == plans[0][1]["width"]
        for _, i, _ in plans
    )
    instruction = "syncWrite" if same else "bulkWrite"
    if not same and protocol != 2:
        raise ValueError("Unsupported group instruction/layout")
    first = plans[0][1]
    params = (
        (
            [first["address"], first["width"]]
            if protocol == 1
            else [
                first["address"] & 255,
                first["address"] >> 8,
                first["width"] & 255,
                first["width"] >> 8,
            ]
        )
        if same
        else []
    )
    for e, item, payload in plans:
        if protocol == 1 and (item["address"] + item["width"] > 256 or item["width"] > 255):
            raise ValueError("Protocol1 address bounds exceeded")
        params.append(e["id"])
        if not same:
            params.extend(
                [
                    item["address"] & 255,
                    item["address"] >> 8,
                    item["width"] & 255,
                    item["width"] >> 8,
                ]
            )
        params.extend(payload["data"])
    body = [0x83 if same else 0x93] + params
    stuffing = (
        sum(body[n - 2 : n + 1] == [255, 255, 253] for n in range(2, len(body)))
        if protocol == 2
        else 0
    )
    packet_bytes = (6 if protocol == 1 else 10) + len(params) + stuffing
    if packet_bytes > (250 if protocol == 1 else 1024):
        raise ValueError("Group request exceeds one SDK packet; no splitting")
    return instruction, packet_bytes, same
