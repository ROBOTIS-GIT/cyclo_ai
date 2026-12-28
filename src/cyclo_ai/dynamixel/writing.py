"""Resolve one write request and run its verified steps under one bus lease."""

from dataclasses import dataclass

from ..config import confirm
from . import group, motion, read_selection, sdk
from .cancellation import checkpoint
from .control import Write
from .reading import Request
from .registry import item_for, write_request
from .session import same_endpoint
from .validation import PROFILE_ITEMS
from .workflow import require_address, swap_ids, swap_plan

PROFILE = {name: i for i, name in enumerate(PROFILE_ITEMS)}
GOALS = ("Goal Position", "Goal Velocity", "Goal Current", "Goal PWM")


def selectors(args):
    selection = {
        k: args[k] for k in ("port", "bus", "baud", "protocol", "confirmed", "dryRun") if k in args
    }
    source = args.get("swapIds", args)
    selection.update({k: source[k] for k in ("targets", "ids") if k in source})
    # Reuse read-only discovery without requesting any register values.
    selection["items"] = []
    return selection


def validate_request(args, selection):
    if selection.get("protocol") == 2 and 253 in selection.get("ids", []):
        raise ValueError("ID 253 requires Protocol 1")
    count = len(selection.get("targets", selection.get("ids", [])))
    for values in args.get("items", {}).values():
        if isinstance(values, list) and (not count or len(values) != count):
            raise ValueError("Supply one value for each target or ID in the same order")
    if "swapIds" in args:
        if args["swapIds"]["temporaryId"] in selection.get("ids", []):
            raise ValueError("Choose a temporary ID distinct from both selected IDs")
        return
    validate_items(args)


def validate_items(args):
    names = {key.partition("@")[0] for key in args["items"]}
    if len(names) != len(args["items"]):
        raise ValueError("Supply each named item once")
    if len(names) > 1 and ("Goal Position" not in names or names - {*PROFILE, "Goal Position"}):
        raise ValueError(
            "Multiple items require Goal Position with Profile Acceleration or Profile Velocity"
        )
    value = next(iter(args["items"].values()))
    stopped = names == {"Goal Velocity"} and not any(value if isinstance(value, list) else [value])
    can_wait = "Goal Position" in names or stopped
    if args.get("waitForCompletion") and not can_wait:
        raise ValueError("Completion waiting requires Goal Position or zero Goal Velocity")
    if "timeoutMs" in args and not args.get("waitForCompletion", can_wait):
        raise ValueError("timeoutMs requires a command that waits for completion")


def named_request(reg, name, t, args):
    # A configured target can allow verified writes but prohibit general inspection.
    if not t["allowConfigure"]:
        raise PermissionError("Every selected target must permit configuration")
    return Request(name, t, reg.model(t), {}, [], False, t["revision"])


def select(session, selection, all_targets):
    bus = session.resolve(selection) if "port" in selection or "bus" in selection else None
    if bus and not bus["allowConfigure"]:
        raise PermissionError("Operator policy does not authorize writes on this bus")
    if all_targets:
        if not bus and any(
            b["allowScan"] and not b["allowConfigure"] for b in session.buses.values()
        ):
            raise PermissionError(
                "Automatic selection includes a read-only bus. Choose an authorized bus or explicit targets."
            )
        expected = {name for name, _ in read_selection.eligible(session, selection, bus)}
        return [], None, expected
    requests, missing = read_selection.choose(session, selection, named_request=named_request)
    return requests, missing, set()


def write(tools, args):
    selection = selectors(args)
    validate_request(args, selection)
    if not args["dryRun"]:
        confirm(args)
        tools.authorize()
    with tools.session.lock:
        requests, missing, expected = select(tools.session, selection, args.get("all"))
    if missing != []:
        errors = []
        scans = read_selection.resolve_missing(tools, selection, requests, missing, errors)
        if args["dryRun"]:
            return {
                "executed": False,
                "discoveryRequired": True,
                "plans": [s["plan"] for s in scans],
                "pending": [
                    "Discovery and unique addressing",
                    "Operator grants",
                    "Model and item checks",
                ],
            }
        if expected - {r.name for r in requests}:
            errors.append(
                {"error": "Discovery did not confirm every previously registered target in scope"}
            )
        if errors or not requests:
            return {
                "outcome": "not_written",
                "complete": False,
                "devices": [],
                "error": errors[0]["error"] if errors else "No devices found",
                "errors": errors,
                "closureConfirmed": all(s["closureConfirmed"] for s in scans),
                "busReservationReleased": all(s["busReservationReleased"] for s in scans),
            }
    return tools.operation("write", dict(args, _requests=requests))


def check_bound(session, targets):
    """An alias must not grant access to a restricted physical address."""
    selected = {t["id"]: t for t in targets}
    for t in session.targets.values():
        other = selected.get(t["id"])
        if other is None or t is other or not same_endpoint(t, other) or t["baud"] != other["baud"]:
            continue
        if t.get("protocol") and other.get("protocol") and t["protocol"] != other["protocol"]:
            continue
        if not t["allowConfigure"]:
            raise PermissionError("Operator policy forbids writing to this address")
        if t["status"] == "ready":
            raise ValueError("Several targets share this address. Verify bus addressing.")


@dataclass
class Step:
    targets: list
    key: str
    values: list
    preview: dict
    entries: list

    def execute(self, reg, link, connection=None):
        t = self.targets[0]
        if self.entries:
            return group.write_many(
                link, t["baud"], reg.model(t)["protocol"], self.preview, self.entries, connection
            )
        return Write(reg, link, t, self.key, self.values[0]).run(connection)


def single(reg, t, key, value):
    model = reg.model(t)
    item = item_for(model, key)
    write_request(model, item, value)
    preview = {
        "item": item,
        "requested": value,
        "pending": ["live identity", "documented item preconditions", "readback"],
        "warning": "Preview performs no device I/O and is not an observed state or permission to change other items",
    }
    return Step([t], key, [value], preview, [])


def validate_combination(reg, targets, key, combined):
    for t in targets:
        item = item_for(reg.model(t), key)
        if item["name"] != key.partition("@")[0]:
            raise ValueError("The supplied key does not identify a canonical item name")
        if combined and (
            item["memory"] != "RAM"
            or item["write"]["kind"] != "direct"
            or item["readStatus"] != "resolved-raw"
        ):
            raise ValueError("Combined writes require readable direct RAM items")


def steps_for(reg, targets, items):
    steps = []
    combined = len(items) > 1
    ordered = sorted(items, key=lambda key: PROFILE.get(key.partition("@")[0], len(PROFILE)))
    for key in ordered:
        validate_combination(reg, targets, key, combined)
        raw = items[key]
        values = raw if isinstance(raw, list) else [raw] * len(targets)
        if len(targets) == 1:
            steps.append(single(reg, targets[0], key, values[0]))
        else:
            preview, entries = group.plan(reg, targets, key, values)
            steps.append(Step(targets, key, values, preview, entries))
    return steps


def preview_steps(steps, requests):
    if len(steps) == 1:
        return steps[0].preview.copy()
    names = {r.device_id: r.name for r in requests}
    rows = []
    for step in steps:
        if step.entries:
            rows.append(step.preview)
            continue
        i = step.targets[0]["id"]
        rows.append(
            {
                "id": i,
                "target": names[i],
                "item": step.key,
                "requested": step.values[0],
                "address": step.preview["item"]["address"],
            }
        )
    return {"steps": rows}


def preflight(reg, link, connection, steps):
    """Check every live condition before the first profile update."""
    for i, target in enumerate(steps[0].targets):
        # All steps share the same target order. No write occurs during this pass.
        checks = (
            sdk.Verification(connection) if isinstance(connection, sdk.Connection) else connection
        )
        for step in steps:
            checkpoint()
            change = Write(reg, link, target, step.key, step.values[i])
            change.prepare(checks)
            if change.ping_only:
                raise ValueError("Combined writes require readable direct RAM items")
            change.preflight()
            if isinstance(checks, sdk.Verification):
                sdk.validate_write(
                    checks, {"id": target["id"], "address": change.address, "data": change.data}
                )
    # Each actual transmission still checks secondary listeners via link.before_write.


def monitor(reg, connection, targets, goals, args, result):
    try:
        report = motion.monitor(reg, connection, targets, goals, args)
    except (ValueError, RuntimeError, OSError) as exc:
        result.update(complete=False, motionError=str(exc))
        return
    result["complete"] = report["complete"]
    for device, status in zip(result["devices"], report["devices"], strict=True):
        device.update(status)


def observations(requests, steps, results):
    devices = {r.device_id: dict(r.describe(), items={}) for r in requests}
    for n, step in enumerate(steps):
        part = results[n] if n < len(results) else {}
        replies = {row["id"]: row for row in part.get("items", [])}
        for t, value in zip(step.targets, step.values, strict=True):
            i = t["id"]
            row = replies.get(i, {}) if step.entries else part
            verified = row.get("verification", part.get("outcome")) == "verified"
            observed = row.get("observed")
            if row.get("changes"):
                observed = row["changes"][-1].get("actual")
            if observed is not None and "effectiveByteOffset" in row:
                # Indirect Data addresses one byte of the verified destination.
                observed = (observed >> (8 * row["effectiveByteOffset"])) & 255
            devices[i]["items"][step.key] = {
                "requested": value,
                "written": value if verified else None,
                "observed": observed,
            }
    return list(devices.values())


def execute(reg, link, steps, args, goals):
    targets = steps[-1].targets
    first = targets[0]
    shared = bool(goals) or len(steps) > 1
    results = []
    connection = None
    try:
        if shared:
            connection = link.open(first["baud"], reg.model(first)["protocol"])
        if len(steps) > 1:
            preflight(reg, link, connection, steps)
        for step in steps:
            checkpoint()
            r = step.execute(reg, link, connection)
            results.append(r)
            if r["outcome"] != "verified":
                break
    except (RuntimeError, OSError, ValueError) as exc:
        results.append({"outcome": "not_written", "error": str(exc)})
    last = results[-1]
    result = last
    if len(steps) > 1:
        result = {"outcome": last["outcome"], "steps": results}
        if len(results) > 1 and last["outcome"] == "not_written":
            result["outcome"] = "partial"
        if "error" in last:
            result["error"] = last["error"]
    result["devices"] = observations(args["_requests"], steps, results)
    result["complete"] = result["outcome"] == "verified"
    if goals and result["complete"]:
        monitor(reg, connection, targets, goals, args, result)
    if shared or "closureConfirmed" not in result:
        return link.finish(result, attempted=result["outcome"] != "not_written")
    return result


def plan(session, args):
    reg = session.registry
    requests = args["_requests"]
    if not 1 <= len(requests) <= 253:
        raise ValueError("Select 1 to 253 devices")
    targets = []
    for req in requests:
        t = session.target(req.name)
        if t is not req.target or t["revision"] != req.revision:
            raise ValueError("Target changed after selection. Identify it again.")
        if not t["allowConfigure"]:
            raise PermissionError("Every selected target must permit configuration")
        if not (t.get("addressingVerified") or t.get("isolatedBus")):
            raise ValueError(
                "Verify unique addressing before writing. Scan the explicit port or bus with addressingVerified or isolatedBus only after checking the wiring."
            )
        require_address(t, req.model)
        targets.append(t)
    if "swapIds" in args:
        stages = swap_plan(reg, *targets, args["swapIds"]["temporaryId"])
        preview = {
            "stages": [[t["id"], dest] for t, dest in stages],
            "pending": [
                "live identity/torque/lock states",
                "free temporary/destination IDs",
                "transition continuity and closure",
            ],
        }
        return targets, preview, lambda link: swap_ids(reg, link, stages), False
    steps = steps_for(reg, targets, args["items"])
    preview = preview_steps(steps, requests)
    preview["targets"] = [r.name for r in requests]
    last = steps[-1]
    name = item_for(requests[0].model, last.key)["name"]
    goals = last.values if name in GOALS else None
    if goals:
        preview["motion"] = motion.plan(reg, targets, goals, args)
    item = item_for(requests[0].model, steps[0].key)
    ram = len(steps) > 1 or item["memory"] != "EEPROM" or item["write"]["kind"] == "indirect-data"
    return targets, preview, lambda link: execute(reg, link, steps, args, goals), ram


def settle(session, args, result):
    requests = args["_requests"]
    released = result["closureConfirmed"] and result["busReservationReleased"]
    if not released:
        result["complete"] = False
    bus = requests[0].target
    if "swapIds" in args:
        desired = [req.device_id for req in reversed(requests)]
        session.retire(bus, "ID swap changed bus addressing; re-identify affected targets")
        result["complete"] = result["outcome"] == "verified" and released
        if result["complete"]:
            for req, side in zip(requests, "ab", strict=True):
                t = req.target
                t.pop("reason", None)
                t.update(result["locations"][side], status="ready", revision=t["revision"] + 1)
            result["targets"] = [session.describe(req.name) for req in requests]
        result["devices"] = []
        for req, value in zip(requests, desired, strict=True):
            stored = value if result["complete"] else None
            device = req.describe()
            device["items"] = {"ID": {"requested": value, "written": stored, "observed": stored}}
            result["devices"].append(device)
    elif len(requests) == 1 and len(args["items"]) == 1:
        session.settle(requests[0].name, result)
        if result["outcome"] == "verified":
            result["devices"][0].update(result["location"])
    elif not released or result["outcome"] in ("uncertain", "partial"):
        session.retire(bus, "Group or partial write requires read-only reconciliation")
