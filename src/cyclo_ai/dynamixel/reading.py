"""Read requested fields from verified devices, one bus and wire protocol at a time."""

from dataclasses import dataclass, field
from itertools import zip_longest

from .cancellation import checkpoint
from .discovery import batches, identify, identity, observation
from .registry import item_for
from .sdk import RAW_CHUNK
from .session import same_endpoint


def protocol(reg, target):
    return target["protocol"] if "protocol" in target else reg.model(target)["protocol"]


def catalog_fields(model, keys):
    fields = {}
    errors = []
    for key in keys:
        try:
            item = item_for(model, key)
            if (
                item["readStatus"] != "resolved-raw"
                or model["observedFirmware"] < item.get("minimumFirmware", 0)
                or model["protocol"] not in item.get("protocols", [model["protocol"]])
            ):
                raise ValueError("Item unavailable for this model, firmware or protocol")
            fields[key] = item
        except ValueError as exc:
            errors.append(
                {
                    "item": key,
                    "error": str(exc),
                }
            )
    return fields, errors


def spans(fields, protocol):
    """Merge adjacent or overlapping fields without reading the gaps between them."""
    ranges = []
    for row in sorted(fields.values(), key=lambda x: x["address"]):
        start, end = row["address"], row["address"] + row["width"]
        if start < 0 or end > (256 if protocol == 1 else 65536):
            raise ValueError("Read range exceeds the protocol address space")
        if ranges and ranges[-1][1] >= start:
            ranges[-1][1] = max(ranges[-1][1], end)
        else:
            ranges.append([start, end])
    size = RAW_CHUNK[protocol]
    return [
        (offset, min(end - offset, size))
        for start, end in ranges
        for offset in range(start, end, size)
    ]


@dataclass
class Request:
    name: str | None
    target: dict
    model: dict | None
    fields: dict
    errors: list
    raw: bool
    revision: int | None
    proof: dict = field(default_factory=dict)
    data: dict = field(default_factory=dict)

    @property
    def wire(self):
        t = self.target
        return t["port"], t["baud"], self.model["protocol"] if self.model else t["protocol"]

    @property
    def device_id(self):
        return self.target["id"]

    def describe(self):
        port, baud, wire = self.wire
        return {
            "target": self.name,
            "id": self.device_id,
            "port": port,
            "baud": baud,
            "protocol": wire,
            "model": self.model["name"] if self.model else None,
        }

    def check(self, reg, connection):
        if self.model is not None:
            return identity(reg, connection, self.target, self.model)
        ping = connection.ping(self.device_id) or {}
        if ping.get("id") != self.device_id or ping.get("statusError"):
            raise ValueError(ping.get("statusError", "Requested ID did not respond"))
        if self.wire[2] == 2 and not all(
            type(ping.get(k)) is int for k in ("modelNumber", "firmwareVersion")
        ):
            raise ValueError("Incomplete Protocol 2 Ping identity")
        if self.name is not None and (
            ping["modelNumber"] != self.target["model"]
            or ping["firmwareVersion"] != self.target["firmware"]
        ):
            raise ValueError("Configured target identity changed")
        return ping

    def observations(self):
        result = {}
        for key, item in self.fields.items():
            address, width = item["address"], item["width"]
            try:
                data = [self.data[i] for i in range(address, address + width)]
            except KeyError:
                continue
            if self.raw:
                value = {"bytes": data}
            else:
                value = observation(item, data)
                value["interpretation"] = (
                    "raw bytes only; signed/unit semantics unresolved"
                    if item["encoding"] == "unresolved"
                    else "documented raw value"
                )
            result[key] = dict(value, id=self.device_id, address=address, width=width)
        return result


def request(reg, name, t, args):
    if not t["allowScan"]:
        raise PermissionError("Read inspection is not authorized on this bus")
    try:
        model = reg.model(t) if name is not None else None
    except ValueError:
        if "address" not in args or t.get("protocol") != 2:
            raise
        # Protocol 2 Ping carries model and firmware even for uncatalogued devices.
        model = None
    wire = model["protocol"] if model else t["protocol"]
    if not 0 <= t["id"] <= (253 if wire == 1 else 252):
        raise ValueError("Invalid unicast ID for this protocol")
    if "address" in args:
        if args.get("synchronized") and wire != 2:
            raise ValueError("Synchronized raw reads require Protocol 2")
        fields = {"raw": {"address": args["address"], "width": args["length"]}}
        errors = []
    else:
        fields, errors = catalog_fields(model, args["items"])
    return Request(name, t, model, fields, errors, "address" in args, t.get("revision"))


def compatible_with_bulk(req):
    if req.wire[2] == 2:
        return True
    m = req.model
    return bool(
        m
        and not m.get("customHash")
        and m["catalogId"].startswith(("mx_series/", "x_series/"))
        and "xl-320" not in m["catalogId"]
    )


def transactions(requests, synchronized):
    """Each group packet may reference a particular ID only once."""
    requests = [r for r in requests if r.fields]
    for ranges in zip_longest(*(spans(r.fields, r.wire[2]) for r in requests)):
        group = []
        for req, span in zip(requests, ranges):
            if not span:
                continue
            if synchronized is False or not compatible_with_bulk(req):
                yield "read", [(req, *span)]
            else:
                group.append((req, *span))
        if not group:
            continue
        if len(group) == 1 and not synchronized:
            yield "read", group
            continue
        sync = group[0][0].wire[2] == 2 and len({(a, n) for _, a, n in group}) == 1
        for batch in batches(group, max(size for _, _, size in group), bulk=not sync):
            yield "syncRead" if sync else "bulkRead", batch


def transfer(c, instruction, batch):
    wanted = {r.device_id: (r, a, n) for r, a, n in batch}
    first, start, size = batch[0]
    if instruction == "read":
        replies = [{"id": first.device_id, "bytes": c.read(first.device_id, start, size)}]
    elif instruction == "syncRead":
        replies = c.sync_read(list(wanted), start, size)
    else:
        replies = c.bulk_read(
            [
                {"id": r.device_id, "address": a, "size": n, "catalogId": r.model["catalogId"]}
                for r, a, n in batch
            ]
        )
    if len(replies) != len(batch) or {row["id"] for row in replies} != set(wanted):
        raise ValueError("Unexpected response IDs for the read request")
    for row in replies:
        req, address, width = wanted[row["id"]]
        data = bytes(row["bytes"])
        if len(data) != width:
            req.errors.append({"address": address, "error": "Read width mismatch"})
        else:
            req.data.update(enumerate(data, address))


def acquire(reg, c, requests, synchronized):
    active = []
    for r in requests:
        checkpoint()
        if not r.fields:
            continue
        try:
            r.proof = r.check(reg, c)
            active.append(r)
        except (RuntimeError, OSError, ValueError) as exc:
            r.errors.append({"error": str(exc)})
    instructions = []
    for instruction, batch in transactions(active, synchronized):
        checkpoint()
        instructions.append(instruction)
        try:
            transfer(c, instruction, batch)
        except (RuntimeError, OSError, ValueError) as exc:
            for r, a, n in batch:
                r.errors.append({"address": a, "length": n, "error": str(exc)})
    for r in active:
        checkpoint()
        try:
            if r.check(reg, c) != r.proof:
                raise ValueError("Responder identity changed during read")
        except (RuntimeError, OSError, ValueError) as exc:
            r.data.clear()
            r.errors.append({"error": str(exc)})
    return instructions


def output(requests, instructions, errors):
    devices, items, identities = [], [], []
    for req in requests:
        row = req.describe()
        errors.extend({**row, **e} for e in req.errors)
        values = req.observations()
        devices.append(dict(row, items=values))
        if req.raw:
            if req.proof:
                identities.append(req.proof)
            if values:
                items.append({"id": req.device_id, "bytes": values["raw"]["bytes"]})
        else:
            items.extend(values.values())
    return {
        "devices": devices,
        "items": items,
        "errors": errors,
        "identities": identities,
        "batchCount": len(instructions),
        "instructions": list(dict.fromkeys(instructions)),
        "outcome": "partial" if items and errors else "read" if items else "failed",
    }


def execute(reg, link, requests, synchronized):
    _, baud, wire = requests[0].wire
    instructions, errors, found = [], [], []
    try:
        c = link.open(baud, wire)
        instructions = acquire(reg, c, requests, synchronized)
        for r in requests:
            # An explicit raw request also works for unknown controllers. Only
            # register identities that pass normal discovery checks.
            if r.name is None and r.data and not r.errors and wire == 2:
                info = identify(reg, c, r.device_id, wire, ping=r.proof)
                if info["identityComplete"]:
                    found.append(dict(info, baud=baud))
    except (RuntimeError, OSError, ValueError) as exc:
        for r in requests:
            r.data.clear()
        errors.append({"port": requests[0].wire[0], "error": str(exc)})
    result = output(requests, instructions, errors)
    result["_found"] = found
    return link.finish(result, read=True)


def settle(session, requests, result, verify):
    found = result.pop("_found")
    if not result["closureConfirmed"] or not result["busReservationReleased"]:
        return
    if not requests[0].raw:
        session.observe_read([r.target for r in requests], result)
    elif found and result["outcome"] == "read":
        grant = next(r.target for r in requests if r.name is None)
        scope = {
            "ids": [d["id"] for d in found],
            "bauds": [grant["baud"]],
            "protocols": [2],
            "protocol1Ids": [],
        }
        scan = {
            "devices": found,
            "scope": scope,
            "complete": True,
            "closureConfirmed": True,
            "busReservationReleased": True,
        }
        session.register(grant, scan, verify, {})
        index = {d["id"]: d for d in found}
        for row in result["devices"]:
            if row["id"] in index:
                d = index[row["id"]]
                row.update(target=d["target"], model=d["model"])


def check_bound(session, requests):
    """Recheck physical address grants under the lease, including serial aliases."""
    _, baud, wire = requests[0].wire
    by_id = {r.device_id: r for r in requests}
    for t in session.targets.values():
        req = by_id.get(t["id"])
        if (
            not req
            or t["baud"] != baud
            or t.get("protocol", wire) != wire
            or not same_endpoint(req.target, t)
        ):
            continue
        if not t["allowScan"]:
            raise PermissionError("Operator policy forbids reading this address")
        if req.name is None and t["status"] == "ready":
            raise ValueError("The address is already registered. Specify its target name.")


def plan(session, args):
    requests = args["_requests"]
    for r in requests:
        if r.name is not None and (
            session.target(r.name) is not r.target or r.target["revision"] != r.revision
        ):
            raise ValueError("Target changed after planning the read")

    def work(link):
        return execute(session.registry, link, requests, args.get("synchronized"))

    return [r.target for r in requests], {}, work, False
