"""Verified configuration and staged ID swaps. No automatic retries or rollback."""

from .cancellation import checkpoint
from .discovery import identity
from .group import binding
from .registry import item_for, write_request
from .sdk import CommunicationError
from .table_conditions import live

FIELDS = dict(
    model="Model Number",
    firmware="Firmware Version",
    id="ID",
    baud="Baud Rate",
    drive="Drive Mode",
    operatingMode="Operating Mode",
    secondaryId="Secondary(Shadow) ID",
    protocol="Protocol Type",
    velocityLimit="Velocity Limit",
    accelerationLimit="Acceleration Limit",
    torque="Torque Enable",
    led="LED",
    profileAcceleration="Profile Acceleration",
    profileVelocity="Profile Velocity",
    lock="Lock",
    ledred="LED Red",
    ledgreen="LED Green",
    ledblue="LED Blue",
)


def snapshot(c, m, device_id):
    result = {}
    for key, name in FIELDS.items():
        row = m["registers"].get(name)
        if not row:
            continue
        if key in ("drive", "profileAcceleration", "profileVelocity") and m["observedFirmware"] < m[
            "capabilities"
        ].get("profile", {}).get("driveMinimumFirmware", 0):
            continue
        checkpoint()
        result[key] = int.from_bytes(c.read(device_id, row["address"], row["width"]), "little")
    return result


def check_snapshot(t, m, s):
    if (
        any(s.get(k) != t[k] for k in ("id", "model", "firmware"))
        or s.get("protocol", m["protocol"]) != m["protocol"]
        and m["registers"]["Protocol Type"].get("range") != [3, 3]
        or "baud" in s
        and s["baud"] != m["bauds"][str(t["baud"])]
    ):
        raise ValueError("Control-table identity/protocol/baud mismatch")


def require_address(t, m):
    if not (t.get("addressingVerified") is True or t.get("isolatedBus") is True):
        raise ValueError(
            "Verify unique addressing, including duplicate IDs and secondary listeners, before writing"
        )
    peers = t.get("peerIds", [])
    if (
        len(peers) != int(m["dualAxis"])
        or t["id"] in peers
        or any(type(i) != int or not 0 <= i <= m["idMaximum"] for i in peers)
    ):
        raise ValueError("Distinct verified dual-axis peer cohort is required")


def validate_change(t, m, key, destination):
    require_address(t, m)
    if not 0 <= t["id"] <= m["idMaximum"] or str(t["baud"]) not in m["bauds"]:
        raise ValueError("Invalid documented unicast ID or current baud")
    if m["capabilities"].get(key, {}).get("status") != "resolved":
        raise ValueError(f"Unresolved capability: {key}")
    if destination == t[key]:
        raise ValueError("Destination is unchanged")
    raw = destination if key == "id" else m["bauds"][str(destination)]
    item = item_for(m, FIELDS[key])
    write_request(m, item, raw)
    row = m["registers"][FIELDS[key]]
    if (
        row["access"] != "RW"
        or row["width"] not in (1, 2, 4)
        or row["memory"] not in ("EEPROM", "RAM", "Hybrid")
        or not 0 <= row["address"] <= 65536 - row["width"]
        or row.get("range")
        and not row["range"][0] <= raw <= row["range"][1]
    ):
        raise ValueError("Unresolved writable register semantics")
    return item, raw


def configure(reg, link, t, key, destination, *, alias=None):
    m = reg.model(t)
    item, raw = validate_change(t, m, key, destination)
    protocol = m["protocol"]
    start = dict(id=t["id"], baud=t["baud"], protocol=protocol)
    location = start.copy()
    r = dict(
        outcome="not_written",
        snapshot={},
        changes=[],
        location=location,
        catalogId=m["catalogId"],
        recovery=[],
        warnings=[],
    )
    attempted = False
    try:
        c = link.open(t["baud"], protocol)
        identity(reg, c, t, m)
        ids = [t["id"], *t.get("peerIds", [])]
        if key == "baud":
            if not c.can_baud(destination):
                raise ValueError(
                    "Transport does not support destination baud; no register write occurred"
                )
            c = link.open(destination, protocol)
            if any(c.ping(i) for i in ids):
                raise ValueError(
                    "Destination baud contains an occupied endpoint ID; no writes occurred"
                )
            c = link.open(t["baud"], protocol)
        before = {}
        for i in ids:
            axis = dict(t, id=i)
            identity(reg, c, axis, m)
            state = before[i] = snapshot(c, m, i)
            if i == t["id"]:
                r["snapshot"] = state
            check_snapshot(axis, m, state)
            if state.get("lock", 0) != 0:
                raise ValueError("EEPROM Lock is active")
            if item["write"].get("requiresTorqueOff") and state.get("torque") != 0:
                raise ValueError(
                    "Torque must already be off on every axis; this tool never changes torque"
                )
        r["identityVerifiedBefore"] = True
        b, address, data = (
            alias if alias else (binding(t, m, item), item["address"], write_request(m, item, raw))
        )
        c.bind(b)
        if key == "id" and c.ping(destination):
            raise ValueError("Destination ID is occupied; no writes occurred")
        if item["write"].get("requiresTorqueOff"):
            torque = m["registers"]["Torque Enable"]
            for i in ids:
                if any(c.read(i, torque["address"], torque["width"])):
                    raise ValueError("Torque must already be off on every axis")
        record = dict(
            name=key,
            before=r["snapshot"][key],
            requested=raw,
            verified=False,
            source=m["registers"][FIELDS[key]]["source"],
        )
        r["changes"].append(record)
        checkpoint()
        try:
            c.write(t["id"], address, data)
            attempted = True
        except Exception as exc:
            sent = getattr(c, "write_attempted", None)
            attempted = sent is not False
            if sent is not True or not isinstance(exc, (CommunicationError, OSError)):
                raise
            record["ackError"] = str(exc)
        location[key] = destination
        if key == "baud":
            c = link.open(destination, protocol)
        checkpoint()
        for i in ids:
            new_id = location["id"] if i == t["id"] else i
            identity(reg, c, dict(t, id=new_id), m)
            actual = snapshot(c, m, new_id)
            if i == t["id"]:
                record.update(actual=actual[key], verified=actual[key] == raw)
                if not record["verified"]:
                    raise ValueError("Readback mismatch; stop without retry or rollback")
            expected = before[i].copy()
            if i == t["id"] or key == "baud":
                expected[key] = raw
            for field, v in expected.items():
                if actual.get(field) != v:
                    raise ValueError(
                        f"Transition continuity mismatch: {field}; stop without retargeting"
                    )
        r["outcome"] = "verified"
    except Exception as exc:
        r.update(outcome="uncertain" if attempted else "not_written", error=str(exc))
    link.finish(r, attempted)
    if not r["closureConfirmed"]:
        r["warnings"].append("Bus reservation must remain held until operator confirms closure")
    if r["outcome"] == "uncertain":
        r["recovery"].append(
            dict(
                action="read-only reconciliation",
                candidates=[start, location.copy()],
                instruction="Confirm closure and exclusive ownership; inspect both locations once. Never repeat a write after lost acknowledgement.",
            )
        )
    return r


def swap_plan(reg, a, b, temp):
    first, second = reg.model(a), reg.model(b)
    if not a["allowConfigure"] or not b["allowConfigure"]:
        raise ValueError("Both targets require configuration permission")
    if (
        a["port"] != b["port"]
        or a["baud"] != b["baud"]
        or first["protocol"] != second["protocol"]
        or a["id"] == b["id"]
    ):
        raise ValueError("Swap requires distinct IDs on the same selected port/protocol/baud")
    if first["dualAxis"] or second["dualAxis"]:
        raise ValueError("Dual-axis ID swaps require a source-specific cohort procedure")
    if temp in (a["id"], b["id"]) or not 0 <= temp <= min(first["idMaximum"], second["idMaximum"]):
        raise ValueError("Invalid temporary ID")
    stages = [(a, temp), (b, a["id"]), (dict(a, id=temp), b["id"])]
    for t, dest in stages:
        validate_change(t, reg.model(t), "id", dest)
    return stages


def swap_ids(reg, link, stages):
    a, temp = stages[0]
    b = stages[1][0]
    protocol = reg.model(a)["protocol"]
    r = dict(
        outcome="not_written",
        stages=[],
        locations={
            k: dict(id=t["id"], baud=t["baud"], protocol=protocol) for k, t in zip("ab", (a, b))
        },
    )
    attempted = False
    try:
        c = link.open(a["baud"], protocol)
        if c.ping(temp):
            raise ValueError("Temporary ID is occupied")
        for t, dest in stages[:2]:
            m = reg.model(t)
            identity(reg, c, t, m)
            s = snapshot(c, m, t["id"])
            check_snapshot(t, m, s)
            live(
                item_for(m, "ID")["write"],
                dest,
                lambda n, s=s: s[next(k for k, v in FIELDS.items() if v == n)],
                t["firmware"],
                protocol,
                lambda n, m=m: n in m["registers"],
            )
        link.close()
        for n, (t, dest) in enumerate(stages):
            step = configure(reg, link, t, "id", dest)
            r["stages"].append(step)
            attempted = attempted or step["outcome"] != "not_written"
            if step["outcome"] != "verified" or not step["closureConfirmed"]:
                raise ValueError(step.get("error", "Swap transition could not be verified"))
            r["locations"]["aba"[n]] = step["location"]
        c = link.open(a["baud"], protocol)
        if c.ping(temp):
            raise ValueError("Temporary ID still responds after swap")
        for n, (t, dest) in enumerate(((a, b["id"]), (b, a["id"]))):
            m = reg.model(t)
            identity(reg, c, dict(t, id=dest), m)
            if snapshot(c, m, dest) != dict(r["stages"][n]["snapshot"], id=dest):
                raise ValueError("Final swap continuity mismatch")
        r["outcome"] = "verified"
    except Exception as exc:
        r.update(outcome="uncertain" if attempted else "not_written", error=str(exc))
        if attempted:
            r["recovery"] = (
                "Inspect original, temporary and destination IDs read-only after confirmed closure; do not repeat or roll back writes"
            )
    return link.finish(r, attempted)


def profile_plan(model, state, profile):
    """Convert application limits to named raw values without changing Drive Mode."""
    import math

    c = model["capabilities"].get("profile", {})
    if c.get("status") != "resolved":
        raise ValueError("Capability profile unresolved")
    fw = model["observedFirmware"]
    if fw < c["driveMinimumFirmware"]:
        raise ValueError("Unsupported firmware for Drive Mode")
    if state["operatingMode"] not in c["operatingModes"]:
        raise ValueError("Profile unsupported in observed operating mode")
    if state["drive"] & ~c["allowedDriveMask"]:
        raise ValueError("Unresolved Drive Mode bits")
    mode = profile.get("mode")
    if mode == "time":
        if fw < c["timeMinimumFirmware"]:
            raise ValueError("Time-based profile requires newer firmware")
        if set(profile) != {"mode", "totalMs", "accelerationMs"}:
            raise ValueError("Invalid time fields")
        v, a = profile["totalMs"], profile["accelerationMs"]
        if (
            type(v) != int
            or type(a) != int
            or not c["timeRange"][0] <= v <= c["timeRange"][1]
            or not 1 <= a <= v // 2
        ):
            raise ValueError("Invalid time profile")
    elif mode == "velocity":
        fields = {"rpm", "accelerationRpm2", "maxRpm", "maxAccelerationRpm2"}
        if set(profile) != fields | {"mode"} or any(
            type(profile[k]) not in (int, float) or not math.isfinite(profile[k]) or profile[k] <= 0
            for k in fields
        ):
            raise ValueError("Positive RPM, RPM/min and explicit application limits required")
        if (
            profile["rpm"] > profile["maxRpm"]
            or profile["accelerationRpm2"] > profile["maxAccelerationRpm2"]
        ):
            raise ValueError("Profile exceeds application limits")
        v = math.floor(profile["rpm"] / c["velocityScale"])
        a = math.floor(profile["accelerationRpm2"] / c["accelerationScale"])
        if (
            not c["velocityRange"][0]
            <= v
            <= min(c["velocityRange"][1], state.get("velocityLimit", v))
            or not c["accelerationRange"][0] <= a <= c["accelerationRange"][1]
        ):
            raise ValueError("Profile outside velocity/acceleration limits")
    else:
        raise ValueError("Choose a structured time or velocity profile explicitly")
    if bool(state["drive"] & c["profileBit"]) != (mode == "time"):
        raise ValueError("Requested profile type differs from observed Drive Mode")
    return {"Profile Acceleration": a, "Profile Velocity": v}


def led_plan(model, value):
    c = model["capabilities"].get("led", {})
    if c.get("status") != "resolved":
        raise ValueError("Capability LED unresolved")
    if type(value) == int and value in (0, 1):
        if value and (c.get("channels") or c.get("colorMask")):
            raise ValueError("Specify intended LED color/intensity explicitly for this model")
        if not c.get("channels"):
            return {"LED": c["onRaw"] if value else 0}
        value = dict(red=0, green=0, blue=0)
    if isinstance(value, dict):
        if (
            c.get("channels")
            and set(value) == {"red", "green", "blue"}
            and all(type(v) == int and 0 <= v <= 255 for v in value.values())
        ):
            return {"LED " + k.title(): value[k] for k in ("red", "green", "blue")}
        if (
            c.get("colorMask")
            and set(value) == {"mask"}
            and type(value["mask"]) == int
            and 0 <= value["mask"] <= 7
        ):
            return {"LED": value["mask"]}
    raise ValueError("Invalid LED channels or mask")
