from .cancellation import checkpoint
from .registry import item_for, write_request
from .validation import packet_layout, require_group_item


def binding(t, m, item):
    b = dict(
        id=t["id"],
        model=t["model"],
        firmware=t["firmware"],
        catalogId=m["catalogId"],
        peerIds=t.get("peerIds", []),
        tableItem=item["key"],
    )
    if m.get("customHash"):
        b["tableHash"] = m["customHash"]
    return b


def plan(reg, targets, key, values):
    if not targets or len(targets) > 253 or len({t["id"] for t in targets}) != len(targets):
        raise ValueError("Choose distinct selected unicast IDs")
    if len(values) != len(targets) or len(values) < 2:
        raise ValueError("Choose 2..253 distinct selected targets")
    entries = []
    first = targets[0]
    protocol = reg.model(first)["protocol"]
    for n, t in enumerate(targets):
        m = reg.model(t)
        i = item_for(m, key)
        if (t["port"], t["baud"], m["protocol"]) != (first["port"], first["baud"], protocol):
            raise ValueError("Group operations require one selected bus, protocol and baud")
        if not 0 <= t["id"] <= (253 if protocol == 1 else 252):
            raise ValueError("Invalid unicast ID")
        if (
            i["readStatus"] != "resolved-raw"
            or t["firmware"] < i.get("minimumFirmware", 0)
            or protocol not in i.get("protocols", [protocol])
        ):
            raise ValueError("All targets need a resolved item for this firmware/protocol")
        data = write_request(m, i, values[n])
        require_group_item(i)
        if not (t.get("addressingVerified") or t.get("isolatedBus")):
            raise ValueError("Verify unique addressing before group writes")
        entries.append((dict(binding(t, m, i), value=values[n]), i, dict(data=data)))
    instruction, size, _ = packet_layout(entries, protocol)
    return dict(
        instruction=instruction,
        packetBytes=size,
        items=[
            dict(
                id=b["id"],
                item=i["key"],
                value=b["value"],
                bytes=p["data"],
                address=i["address"],
                width=i["width"],
            )
            for b, i, p in entries
        ],
    ), [b for b, i, p in entries]


def write_many(link, baud, protocol, preview, entries, connection=None):
    r = dict(
        preview,
        outcome="not_written",
        items=[],
        meaning="Register readback is not proof of physical motion or simultaneous arrival",
    )
    attempted = False
    try:
        c = connection if connection is not None else link.open(baud, protocol)
        if link.before_write:
            link.before_write(c)
        checkpoint()
        attempted = True
        r.update(c.write_group(dict(instruction=r["instruction"], entries=entries)))
        attempted = r.get("transmission", {}).get("attempted", True)
        checkpoint()
    except Exception as exc:
        r.update(outcome="uncertain" if attempted else "not_written", error=str(exc))
    return r if connection is not None else link.finish(r, attempted)
