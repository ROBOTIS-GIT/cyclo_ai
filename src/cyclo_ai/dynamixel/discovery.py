from itertools import product
from time import monotonic

from .cancellation import checkpoint
from .registry import read_value
from .sdk import RAW_CHUNK


def identify(registry, c, device_id, protocol, catalog_id=None, ping_only=False):
    checkpoint()
    ping = c.ping(device_id)
    if not ping:
        return None
    info = dict(ping, id=device_id, protocol=protocol, present=True, identityComplete=False)
    try:
        if ping.get("statusError"):
            raise ValueError("Device status error: " + ping["statusError"])
        if ping["id"] != device_id:
            raise ValueError("Unexpected responder ID")
        number = ping.get("modelNumber")
        if number is None:
            number = int.from_bytes(c.read(device_id, 0, 2), "little")
        info["modelNumber"] = number
        models = [
            m
            for m in registry.candidates(number, protocol)
            if (not catalog_id or m["catalogId"] == catalog_id)
            and (
                "customFirmwares" not in m
                or "firmwareVersion" not in ping
                or ping["firmwareVersion"] in m["customFirmwares"]
            )
        ]
        info["catalogCandidates"] = [m["catalogId"] for m in models]
        if not models:
            raise ValueError("Unknown model/protocol identity; no firmware address is guessed")
        fields = {
            (row["address"], row["width"])
            for m in models
            for row in [m["registers"]["Firmware Version"]]
        }
        if len(fields) != 1:
            raise ValueError(
                "Ambiguous firmware-register identity; select exact catalog before further reads"
            )
        fw = int.from_bytes(c.read(device_id, *fields.pop()), "little")
        info["firmwareVersion"] = fw
        if fw > 255:
            raise ValueError("Unknown firmware byte")
        if ping.get("firmwareVersion", fw) != fw:
            raise ValueError("Ping and control-table firmware mismatch")
        if not any(fw in m.get("customFirmwares", [fw]) for m in models):
            raise ValueError("Firmware outside reviewed custom contract")
        info["identityComplete"] = True
    except Exception as exc:
        if (
            ping_only
            and protocol == 2
            and getattr(exc, "kind", None) == "no-response"
            and type(ping.get("modelNumber")) == int
            and type(ping.get("firmwareVersion")) == int
            and 0 <= ping["firmwareVersion"] <= 255
            and info.get("catalogCandidates")
        ):
            info.update(
                identityComplete=True,
                identityProof="Protocol2 Ping model/firmware payload",
                readbackUnavailable=True,
                identityReadError=str(exc),
            )
        else:
            info["identityError"] = str(exc)
    return info


def identity(reg, c, t, m, ping_only=False):
    proof = identify(reg, c, t["id"], m["protocol"], m["catalogId"], ping_only) or {}
    if (
        not proof.get("identityComplete")
        or proof["modelNumber"] != t["model"]
        or proof["firmwareVersion"] != t["firmware"]
    ):
        raise ValueError(
            proof.get("identityError", "Selected target identity/protocol/firmware changed")
        )
    return proof


def scan_plan(reg, args):
    ids, bauds, protocols, timeout = (
        args["ids"],
        args["bauds"],
        args.get("protocols", [1, 2]),
        args.get("timeoutMs", 30),
    )
    if (
        not ids
        or len(set(ids)) != len(ids)
        or any(type(i) != int or not 0 <= i <= 253 for i in ids)
    ):
        raise ValueError("Provide unique bounded unicast IDs (0..253; ID253 is Protocol1 only)")
    if not bauds or len(set(bauds)) != len(bauds) or not set(bauds) <= reg.bauds:
        raise ValueError("Unsupported or duplicate documented scan baud")
    if not protocols or len(set(protocols)) != len(protocols) or not set(protocols) <= {1, 2}:
        raise ValueError("Choose bounded Protocol 1 and/or 2")
    if 253 in ids and 2 in protocols:
        raise ValueError(
            "ID253 is only a valid Protocol1 packet address; choose Protocol1 explicitly"
        )
    if not 10 <= timeout <= 200:
        raise ValueError("Invalid packet timeout")
    probes = len(ids) * len(bauds) * len(protocols)
    estimate = probes * timeout * 3 + len(bauds) * len(protocols) * 1000
    budget = args.get("budgetMs", max(5000, estimate))
    if not 100 <= budget <= 3600000:
        raise ValueError("Invalid scan budget")
    plan = dict(
        ids=ids,
        bauds=bauds,
        protocols=protocols,
        timeoutMs=timeout,
        budgetMs=budget,
        probes=probes,
        estimatedMs=estimate,
        maxIdentityPackets=3,
    )
    if "catalogId" in args:
        if args["catalogId"] not in reg.items:
            raise ValueError("Unknown exact scan catalog identity")
        plan["catalogId"] = args["catalogId"]
    return plan


def scan(reg, link, plan, clock=monotonic):
    deadline = clock() + plan["budgetMs"] / 1000
    devices, errors = [], []
    completed = 0
    for baud, protocol in product(plan["bauds"], plan["protocols"]):
        if clock() >= deadline or link.uncertain:
            break
        try:
            c = link.open(baud, protocol, plan["timeoutMs"])
            for i in plan["ids"]:
                if clock() >= deadline:
                    break
                info = identify(reg, c, i, protocol, plan.get("catalogId"), True)
                completed += 1
                if info:
                    devices.append(
                        dict(
                            info,
                            baud=baud,
                            configurationSupported=info["identityComplete"]
                            and len(info["catalogCandidates"]) == 1,
                            capabilityCheckRequired=True,
                        )
                    )
        except Exception as exc:
            errors.append(dict(baud=baud, protocol=protocol, error=str(exc)))
        finally:
            try:
                link.close()
            except Exception:
                errors.append(
                    dict(
                        baud=baud,
                        protocol=protocol,
                        error="Closure unconfirmed; no further connection opened",
                    )
                )
        checkpoint()
    return dict(
        devices=devices,
        completed=completed,
        planned=plan["probes"],
        complete=completed == plan["probes"] and not errors,
        errors=errors,
        closureConfirmed=not link.uncertain,
        selectionRequired=len(devices) != 1,
        warning="A scan cannot prove uniqueness, exclude duplicate IDs or discover every unscanned protocol/rate. Identity-read failures preserve observed presence; no Status Return Level changes.",
    )


def inspect_plan(reg, t, args):
    baud = args.get("baud", t.get("baud"))
    protocol = args.get("protocol", t.get("protocol"))
    if protocol is None and "model" in t:
        protocol = reg.model(t)["protocol"]
    if type(baud) != int or not 9600 <= baud <= 12000000 or protocol not in (1, 2):
        raise ValueError("Specify the host baud and packet protocol")
    ids = args.get("ids", [args.get("id", t.get("id"))])
    if (
        not ids
        or len(set(ids)) != len(ids)
        or any(type(i) != int or not 0 <= i <= (253 if protocol == 1 else 252) for i in ids)
    ):
        raise ValueError("Choose unique valid unicast IDs")
    if args.get("target") and (
        ids != [t["id"]] or baud != t["baud"] or protocol != t.get("protocol", protocol)
    ):
        raise ValueError("A target-specific grant cannot inspect another ID, rate or protocol")
    if "address" in args and (
        not 1 <= args["length"] <= 1024
        or args["address"] < 0
        or args["address"] + args["length"] > (256 if protocol == 1 else 65536)
        or args.get("synchronized")
        and protocol != 2
    ):
        raise ValueError("Invalid raw read range/protocol")
    return dict(
        port=t["port"],
        ids=ids,
        baud=baud,
        protocol=protocol,
        **{k: args[k] for k in ("address", "length", "synchronized") if k in args},
    )


def batches(entries, width, bulk=False):
    if not 1 <= width <= 4096:
        raise ValueError("Invalid read width")
    size = min(16, 4096 // width)
    groups = [entries[i : i + size] for i in range(0, len(entries), size)]
    if bulk and len(groups) > 1 and len(groups[-1]) == 1:
        groups[-1].insert(0, groups[-2].pop())
    return groups


def inspect_bytes(reg, link, plan, expected):
    ids, protocol = plan["ids"], plan["protocol"]
    r = dict(
        outcome="read",
        identities=[],
        items=[],
        interpretation="Raw bytes only; no catalog, signed encoding, physical units or write permission is inferred",
    )

    def check():
        found = []
        for i in ids:
            checkpoint()
            p = c.ping(i) or {}
            if p.get("id") != i or p.get("statusError"):
                raise ValueError(p.get("statusError", "Requested ID did not respond"))
            if expected and (
                p.get("modelNumber", expected["model"]) != expected["model"]
                or p.get("firmwareVersion", expected["firmware"]) != expected["firmware"]
            ):
                raise ValueError("Configured target identity changed")
            if protocol == 2 and not all(
                type(p.get(k)) == int for k in ("modelNumber", "firmwareVersion")
            ):
                raise ValueError("Incomplete Protocol2 Ping identity")
            if protocol == 1 and expected:
                p = identity(reg, c, expected, reg.model(dict(expected, protocol=1)))
            found.append(p)
        return found

    try:
        c = link.open(plan["baud"], protocol)
        r["identities"] = check()
        if "address" in plan:
            address, length = plan["address"], plan["length"]
            chunk_size = RAW_CHUNK[protocol]
            data = {i: [] for i in ids}
            count = 0
            for offset in range(0, length, chunk_size):
                checkpoint()
                size = min(chunk_size, length - offset)
                if plan.get("synchronized"):
                    for batch in batches(ids, size):
                        checkpoint()
                        rows = c.sync_read(batch, address + offset, size)
                        if len(rows) != len(batch) or {x["id"] for x in rows} != set(batch):
                            raise ValueError("Read ID mismatch")
                        for row in rows:
                            if len(row["bytes"]) != size:
                                raise ValueError("Read width mismatch")
                            data[row["id"]].extend(row["bytes"])
                        count += 1
                else:
                    for i in ids:
                        checkpoint()
                        part = c.read(i, address + offset, size)
                        if len(part) != size:
                            raise ValueError("Read width mismatch")
                        data[i].extend(part)
            if count:
                r["batchCount"] = count
            r["items"] = [{"id": i, "bytes": data[i]} for i in ids]
            if check() != r["identities"]:
                raise ValueError("Responder identity changed during read")
    except Exception as exc:
        r.update(outcome="failed", error=str(exc))
    return link.finish(r, read=True)


def observation(item, data):
    if len(data) != item["width"]:
        raise ValueError("Read width mismatch")
    return dict(
        item=item["key"],
        bytes=list(data),
        **read_value(data, item["encoding"]),
        **{k: item[k] for k in ("encoding", "unit", "scale", "source") if k in item},
    )
