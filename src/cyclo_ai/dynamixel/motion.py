"""Observe motion on the same connection that verified the goal registers."""

from time import monotonic, sleep

from .cancellation import checkpoint
from .reading import Request, catalog_fields, transactions, transfer


def goal_name(args):
    return next(k.split("@", 1)[0] for k in args["items"] if k.startswith("Goal "))


def signals(model):
    """Use only documented profile bits. Some Moving Status layouts reserve bit 1."""
    family = model["catalogId"].split("/")[0]
    if not model.get("customHash"):
        if family == "y_series":
            # Y packs Moving (bit 2) and Profile Ongoing (bit 1) into one byte.
            return ["Moving Status"], "Error Code"
        if family in ("x_series", "mx_series"):
            return ["Moving", "Moving Status"], "Hardware Error Status"
    return ["Moving"], "Hardware Error Status"


def plan(reg, targets, goals, args):
    name = goal_name(args)
    position = name == "Goal Position"
    stop = name == "Goal Velocity" and not any(goals)
    wait = args.get("waitForCompletion", position or stop)
    if not wait:
        if "timeoutMs" in args:
            raise ValueError("timeoutMs requires a motion wait")
        return {"waitForCompletion": False}
    if not (position or stop):
        raise ValueError("Completion waiting requires Goal Position or zero Goal Velocity")
    for target in targets:
        model = reg.model(target)
        keys, _ = signals(model)
        fields, _ = catalog_fields(model, keys)
        if (
            ("Moving" not in fields and "Moving" in keys)
            or (position and "Moving Status" not in fields)
            or not fields
        ):
            raise ValueError(
                f"{model['name']} lacks the required motion signals. "
                "Set waitForCompletion=false for register verification only."
            )
    return {
        "waitForCompletion": True,
        "condition": "movingAndProfileFinished" if position else "stopped",
        "timeoutMs": args.get("timeoutMs", 10000),
    }


def sample(connection, requests):
    """Keep missing replies local to their batch and never reuse an earlier sample."""
    for req in requests:
        req.data.clear()
        req.errors.clear()
    for instruction, batch in transactions(requests, None):
        checkpoint()
        try:
            transfer(connection, instruction, batch)
        except (ValueError, RuntimeError, OSError) as exc:
            for req, _, _ in batch:
                req.errors.append({"error": str(exc)})
    return [
        {k: v.get("value", v.get("rawUnsigned")) for k, v in req.observations().items()}
        for req in requests
    ]


def update(device, values, condition):
    status = device["motion"]
    raw = values.get("Moving Status")
    moving = values.get("Moving")
    if raw is not None:
        if moving is None:
            moving = (raw >> 2) & 1
        status.update(movingStatus=raw, profileOngoing=(raw >> 1) & 1)
    if moving not in (0, 1):
        status.update(status="error", error="Invalid Moving value")
        return
    status["moving"] = moving
    status["started"] |= bool(moving)
    if condition == "stopped":
        done = not moving
    else:
        status["profileStarted"] |= bool(status["profileOngoing"])
        done = (
            status["started"]
            and status["profileStarted"]
            and not moving
            and not status["profileOngoing"]
        )
    if done:
        status.update(status="completed", completed=True)


def poll(connection, pending, condition, timeout_ms):
    deadline = monotonic() + timeout_ms / 1000 if condition else None
    while pending and (deadline is None or monotonic() < deadline):
        replies = sample(connection, [req for _, req, _ in pending])
        expired = deadline is not None and monotonic() >= deadline
        active = []
        for (device, req, fault), values in zip(pending, replies, strict=True):
            status = device["motion"]
            device["hardwareError"] = values.get(fault)
            if req.errors or values.keys() != req.fields.keys():
                status.update(
                    status="error",
                    error=req.errors[0]["error"] if req.errors else "Incomplete status read",
                )
            elif device["hardwareError"]:
                status.update(status="hardwareError")
            elif expired:
                active.append((device, req, fault))
            elif condition:
                update(device, values, condition)
                if status["status"] == "waiting":
                    active.append((device, req, fault))
        pending = active
        if pending and deadline is not None and (remaining := deadline - monotonic()) > 0:
            sleep(min(0.01, remaining))

    for device, _, _ in pending:
        status = device["motion"]
        status["status"] = (
            "timeout" if status["started"] or status.get("profileStarted") else "unconfirmed"
        )


def monitor(reg, connection, targets, goals, args):
    policy = plan(reg, targets, goals, args)
    wait = policy["waitForCompletion"]
    present = goal_name(args).replace("Goal ", "Present ", 1)
    devices, pending, telemetry = [], [], []
    for t in targets:
        model = reg.model(t)
        keys, fault = signals(model)
        fields, _ = catalog_fields(model, [*(keys if wait else []), fault])
        observed, _ = catalog_fields(model, [present])
        status = dict(status="waiting" if wait else "notRequested", started=False, completed=False)
        if policy.get("condition") == "movingAndProfileFinished":
            status["profileStarted"] = False
        device = dict(id=t["id"], motion=status, hardwareError=None)
        devices.append(device)
        pending.append((device, Request(None, t, model, fields, [], False, None), fault))
        telemetry.append(Request(None, t, model, observed, [], False, None))

    poll(connection, pending, policy.get("condition"), policy.get("timeoutMs"))
    # Telemetry is optional. Its value or availability cannot change the outcome.
    for device, req, values in zip(devices, telemetry, sample(connection, telemetry), strict=True):
        device["present"] = values
        if req.errors:
            device["presentError"] = req.errors[0]["error"]
    complete = all(d["motion"]["status"] in ("completed", "notRequested") for d in devices)
    return {"complete": complete, "devices": devices}
