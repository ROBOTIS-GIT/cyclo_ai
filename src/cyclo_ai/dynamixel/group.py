from .cancellation import checkpoint
from .discovery import batches, identity, observation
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


def plan(reg, targets, key, values=None):
    if not targets or len(targets) > 253 or len({t["id"] for t in targets}) != len(targets):
        raise ValueError("Choose distinct selected unicast IDs")
    if values is not None and (len(values) != len(targets) or len(values) < 2):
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
        if values is None:
            if protocol == 1 and (
                len(targets) < 2
                or m.get("customHash")
                or not m["catalogId"].startswith(("mx_series/", "x_series/"))
                or "xl-320" in m["catalogId"]
                or i["address"] + i["width"] > 256
                or i["width"] > 244
            ):
                raise ValueError("Protocol1 Bulk Read is unsupported for this model/layout")
            entries.append((t, m, i))
        else:
            data = write_request(m, i, values[n])
            require_group_item(i)
            if not (t.get("addressingVerified") or t.get("isolatedBus")):
                raise ValueError("Verify unique addressing before group writes")
            entries.append((dict(binding(t, m, i), value=values[n]), i, dict(data=data)))
    if values is not None:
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
    return dict(
        items=[
            dict(id=t["id"], item=i["key"], address=i["address"], width=i["width"])
            for t, m, i in entries
        ]
    ), entries


def read_many(reg, link, entries):
    t, m, i = entries[0]
    sync = m["protocol"] == 2 and all(
        (x["address"], x["width"]) == (i["address"], i["width"]) for _, _, x in entries
    )
    r = dict(
        outcome="read",
        items=[],
        instruction="syncRead" if sync else "bulkRead",
        meaning="Grouped reads do not guarantee simultaneous physical sampling",
    )

    def check():
        for target, model, _ in entries:
            identity(reg, c, target, model)

    try:
        c = link.open(t["baud"], m["protocol"])
        check()
        groups = batches(entries, max(x["width"] for _, _, x in entries), not sync)
        responses = []
        for group in groups:
            checkpoint()
            if sync:
                responses.extend(
                    c.sync_read([a["id"] for a, _, _ in group], i["address"], i["width"])
                )
            else:
                responses.extend(
                    c.bulk_read(
                        [
                            dict(
                                id=a["id"],
                                address=x["address"],
                                size=x["width"],
                                catalogId=b["catalogId"],
                            )
                            for a, b, x in group
                        ]
                    )
                )
        r["batchCount"] = len(groups)
        by_id = {v["id"]: v["bytes"] for v in responses}
        if len(by_id) != len(entries) or len(responses) != len(entries):
            raise ValueError("Incomplete Sync Read response set")
        for target, _, item in entries:
            r["items"].append(dict(id=target["id"], **observation(item, by_id[target["id"]])))
        check()
    except Exception as exc:
        r.update(outcome="failed", error=str(exc))
    return link.finish(r, read=True)


def write_many(link, baud, protocol, preview, entries):
    r = dict(
        preview,
        outcome="not_written",
        items=[],
        meaning="Register readback is not proof of physical motion or simultaneous arrival",
    )
    attempted = False
    try:
        c = link.open(baud, protocol)
        if link.before_write:
            link.before_write(c)
        checkpoint()
        attempted = True
        r.update(c.write_group(dict(instruction=r["instruction"], entries=entries)))
        attempted = r.get("transmission", {}).get("attempted", True)
        checkpoint()
    except Exception as exc:
        r.update(outcome="uncertain" if attempted else "not_written", error=str(exc))
    return link.finish(r, attempted)
