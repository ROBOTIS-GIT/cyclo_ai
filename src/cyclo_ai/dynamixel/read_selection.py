"""Resolve read selectors before opening any of the requested buses."""

from collections import Counter, defaultdict

from ..config import confirm
from . import reading
from .bus import BusBusy
from .cancellation import checkpoint


def selector(args, device_id):
    return device_id, args.get("port"), args.get("bus"), args.get("baud"), args.get("protocol")


def unresolved(session, args, device_id):
    # A baud/protocol filter is insufficient if both conflicting responders use it.
    scope = selector(args, device_id)
    return any(
        previous[:3] == scope[:3]
        and all(a is None or b is None or a == b for a, b in zip(previous[3:], scope[3:]))
        for previous in session.unresolved_read_ids
    )


def eligible(session, args, bus):
    for name, t in session.targets.items():
        if t["status"] != "ready" or (bus and t["port"] != bus["port"]):
            continue
        if "ids" in args and t["id"] not in args["ids"]:
            continue
        if "baud" in args and t["baud"] != args["baud"]:
            continue
        if "protocol" in args and reading.protocol(session.registry, t) != args["protocol"]:
            continue
        yield name, t


def choose(session, args, *, named_request=reading.request):
    """Return existing or direct requests and a discovery scope (None means scan all)."""
    reg = session.registry

    def named(name):
        return named_request(reg, name, session.target(name), args)

    if "targets" in args:
        return [named(n) for n in args["targets"]], []
    bus = session.resolve(args) if "port" in args or "bus" in args else None
    if bus and not bus["allowScan"]:
        raise PermissionError("Read inspection is not authorized on this bus")
    if "ids" not in args:
        selected = [] if bus else [named(n) for n, _ in eligible(session, args, bus)]
        return selected, [] if selected else None

    by_id = defaultdict(list)
    for name, t in eligible(session, args, bus):
        by_id[t["id"]].append(name)
    selected, missing = [], []
    direct = bus and {"address", "baud", "protocol"} <= args.keys()
    for i in args["ids"]:
        matches = by_id[i]
        if len(matches) > 1:
            raise ValueError(
                f"Ambiguous ID {i}. Specify targets or narrow the port, baud and protocol."
            )
        if unresolved(session, args, i):
            missing.append(i)
        elif matches:
            selected.append(named(matches[0]))
        elif direct:
            t = dict(bus, id=i, baud=args["baud"], protocol=args["protocol"])
            selected.append(reading.request(reg, None, t, args))
        else:
            missing.append(i)
    return selected, missing


def discover(tools, args, ids):
    scan = {k: args[k] for k in ("port", "bus", "dryRun", "confirmed") if k in args}
    if ids is not None:
        scan["ids"] = ids
    if "baud" in args:
        scan["bauds"] = [args["baud"]]
    if "protocol" in args:
        scan["protocols"] = [args["protocol"]]
    elif ids and 253 in ids:
        scan["protocols"] = [1]
    elif args.get("synchronized"):
        scan["protocols"] = [2]
    return tools.call("dynamixel_device", dict(scan, action="scan"))


def resolve_ids(session, args, scan, missing, errors):
    # A successful bus can register one device even when a different bus fails
    # or reports an uncatalogued device with the same ID. Do not reuse that
    # single name as evidence that a repeated numeric selector is unambiguous.
    counts = Counter(row["id"] for row in scan["devices"])
    for i in counts:
        key = selector(args, i)
        if not scan["complete"] or counts[i] > 1:
            session.unresolved_read_ids.add(key)
        else:
            session.unresolved_read_ids.discard(key)
    if scan["complete"]:
        for i in missing or []:
            if not counts[i]:
                errors.append({"id": i, "error": "No response during discovery"})
            if counts[i] > 1:
                raise ValueError(
                    f"Ambiguous ID {i} discovered. Specify targets or narrow the port, baud and protocol."
                )


def discovered(session, args, scan, missing, errors):
    errors.extend(scan["errors"])
    resolve_ids(session, args, scan, missing, errors)
    if not scan["complete"]:
        if not scan["errors"]:
            errors.append({"error": "Discovery incomplete"})
        # A failed bus leaves numeric selectors ambiguous. A whole-bus read can
        # still use names registered by the other, complete scans.
        if (
            missing is not None
            or not scan["closureConfirmed"]
            or not scan["busReservationReleased"]
        ):
            return []
    selected = []
    for d in scan["devices"]:
        if not d["target"]:
            errors.append(
                {
                    "port": d["port"],
                    "id": d["id"],
                    "error": d.get("reason") or d.get("identityError") or d["status"],
                }
            )
            continue
        name = d["target"]
        t = session.target(name)
        req = reading.request(session.registry, name, t, args)
        if (
            req.wire != (d["port"], d["baud"], d["protocol"])
            or req.device_id != d["id"]
            or t["model"] != d["modelNumber"]
            or t["firmware"] != d["firmwareVersion"]
            or req.model is None
            or req.model["catalogId"] != d["catalogId"]
        ):
            raise ValueError("Target changed since discovery. Scan again.")
        selected.append(req)
    return selected


def group_requests(requests):
    groups = defaultdict(list)
    for r in requests:
        reading.spans(r.fields, r.wire[2])
        groups[r.wire].append(r)
    for group in groups.values():
        if len({r.device_id for r in group}) != len(group):
            raise ValueError("Multiple targets share the same address")
    return groups.values()


def preview(groups, scans, args):
    rows, errors, packets = [], [], []
    for group in groups:
        for req in group:
            errors.extend({**req.describe(), **e} for e in req.errors)
            for key, item in req.fields.items():
                fields = {
                    k: item[k] for k in ("address", "width", "readStatus", "source") if k in item
                }
                rows.append(dict(req.describe(), item=item.get("key", key), **fields))
        for instruction, batch in reading.transactions(group, args.get("synchronized")):
            packets.append(
                {
                    "instruction": instruction,
                    "ranges": [dict(r.describe(), address=a, length=n) for r, a, n in batch],
                }
            )
    result = {
        "executed": False,
        "items": rows,
        "errors": errors,
        "packets": packets,
        "discoveryRequired": bool(scans),
    }
    if errors and not rows and not scans:
        result.update(outcome="failed", error=errors[0]["error"])
    if scans:
        result["plan"] = scans[0]["plan"]
        if len(scans) > 1:
            result["additionalPlans"] = [s["plan"] for s in scans[1:]]
        result["request"] = {k: args[k] for k in ("items", "address", "length") if k in args}
    return result


def collect(tools, args, groups, scans, errors):
    scan = scans[-1] if scans else {}
    closed = scan.get("closureConfirmed", True)
    released = scan.get("busReservationReleased", True)
    result = {"devices": [], "identities": [], "errors": errors, "batchCount": 0}
    instructions = set()
    for group in groups:
        checkpoint()
        if not closed or not released:
            break
        try:
            if any(r.fields for r in group):
                part = tools.operation("read", dict(args, _requests=group))
                closed, released = part["closureConfirmed"], part["busReservationReleased"]
            else:
                part = reading.output(group, [], [])
        except TimeoutError:
            raise
        except (OSError, ValueError, RuntimeError) as exc:
            if len(groups) == 1:
                raise
            code = "BUS_BUSY" if isinstance(exc, BusBusy) else "OPERATION_FAILED"
            errors.append({"port": group[0].wire[0], "error": str(exc), "errorCode": code})
            continue
        for field in ("devices", "identities", "errors"):
            result[field].extend(part[field])
        instructions.update(part["instructions"])
        result["batchCount"] += part["batchCount"]
    return summarize(result, args, instructions, closed, released)


def summarize(result, args, instructions, closed, released):
    errors = result["errors"]
    observed = any(d["items"] for d in result["devices"])
    if not closed or not released:
        errors.append(
            {"error": "Transport closure or bus release unconfirmed. Stop and check the bus."}
        )
    if not observed and not errors:
        errors.append({"error": "No readable devices found"})
    if instructions:
        result["instruction"] = next(iter(instructions)) if len(instructions) == 1 else "mixed"
    if "address" in args:
        result["interpretation"] = "Raw bytes only. No signed encoding or physical units inferred."
    else:
        del result["identities"]
    outcome = "partial" if errors else "read"
    if not observed or not closed or not released:
        outcome = "failed"
        result["error"] = errors[0]["error"]
        if "errorCode" in errors[0]:
            result["errorCode"] = errors[0]["errorCode"]
    return dict(
        result,
        outcome=outcome,
        complete=not errors,
        closureConfirmed=closed,
        busReservationReleased=released,
    )


def resolve_missing(tools, args, requests, missing, errors):
    session = tools.session
    scans = []
    scopes = [missing]
    if missing and 253 in missing and len(missing) > 1 and "protocol" not in args:
        scopes = [[i for i in missing if i != 253], [253]]
    for ids in scopes:
        try:
            scan = discover(tools, args, ids)
        except TimeoutError:
            raise
        except (RuntimeError, ValueError, OSError) as exc:
            if not requests or args["dryRun"]:
                raise
            errors.append({"ids": ids, "error": str(exc)})
            continue
        scans.append(scan)
        if args["dryRun"]:
            continue
        with session.lock:
            requests.extend(discovered(session, args, scan, ids, errors))
        if not scan["closureConfirmed"] or not scan["busReservationReleased"]:
            break
    if "ids" in args:
        order = {i: n for n, i in enumerate(args["ids"])}
        requests.sort(key=lambda r: order[r.device_id])
    return scans


def read(tools, args):
    if args.get("protocol") == 2 and 253 in args.get("ids", []):
        raise ValueError("ID 253 requires Protocol 1")
    if "address" in args:
        p1 = args.get("protocol") == 1 or 253 in args.get("ids", [])
        if args["address"] + args["length"] > (256 if p1 else 65536) or (
            p1 and args.get("synchronized")
        ):
            raise ValueError("Invalid raw read range/protocol")
    if not args["dryRun"]:
        confirm(args)
        tools.authorize()
    session = tools.session
    with session.lock:
        requests, missing = choose(session, args)
    errors, scans = [], []
    if missing != []:
        scans = resolve_missing(tools, args, requests, missing, errors)
    groups = group_requests(requests)
    if args["dryRun"]:
        return preview(groups, scans, args)
    return collect(tools, args, groups, scans, errors)
