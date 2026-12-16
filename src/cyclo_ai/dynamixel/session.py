"""In-memory grants and observations. Caller holds the session lock during mutations."""

import re
from datetime import datetime, timezone
from threading import RLock
from time import time
from uuid import uuid4

SECONDARY_IDS = ("Secondary ID", "Secondary(Shadow) ID")


def same_bus(a, b):
    if isinstance(b, str):
        return a["port"] == b
    return a["port"] == b["port"] or a.get("_busKey", a["port"]) == b.get("_busKey", b["port"])


class Session:
    def __init__(self, registry, config, dynamic=True, clock=time):
        self.registry = registry
        self.dynamic = dynamic
        self.clock = clock
        self.targets = {
            k: dict(t, status="ready", revision=0) for k, t in config["targets"].items()
        }
        self.buses = config["buses"]
        self.scans = {}
        self.lock = RLock()

    def resolve(self, args):
        bus, name, port = map(args.get, ("bus", "target", "port"))
        if sum(map(bool, (bus, name, port))) != 1:
            raise ValueError("Choose exactly one named bus, target or explicitly selected port")
        if port:
            if not self.dynamic:
                raise ValueError(
                    "Explicit operator policy is loaded; choose its named bus/target rather than bypassing canonical port restrictions through an alias"
                )
            if any(
                t["port"] == port and not (t["allowScan"] and t["allowConfigure"])
                for t in (*self.buses.values(), *self.targets.values())
            ):
                raise ValueError(
                    "Explicit operator policy restricts this port; do not bypass it through dynamic selection"
                )
            return dict(port=port, allowScan=True, allowConfigure=True)
        t = self.buses.get(bus) if bus else self.targets.get(name)
        if not t:
            raise ValueError("Unknown bus/target; configure a port-only bus for discovery")
        return t

    def clear(self, bus):
        self.scans = {k: v for k, v in self.scans.items() if not same_bus(v["bus"], bus)}

    def record(self, bus, result, verify):
        if not all(
            result.get(k) for k in ("complete", "closureConfirmed", "busReservationReleased")
        ):
            return {}
        self.clear(bus)
        key = str(uuid4())
        expires = self.clock() + 300
        candidates = [dict(d, candidateId=str(uuid4())) for d in result["devices"]]
        self.scans[key] = dict(
            bus=bus.copy(), candidates=candidates, expires=expires, verify=verify
        )
        if len(self.scans) > 32:
            del self.scans[next(iter(self.scans))]
        return dict(
            scanId=key,
            candidates=candidates,
            expiresAt=datetime.fromtimestamp(expires, timezone.utc)
            .isoformat(timespec="milliseconds")
            .replace("+00:00", "Z"),
        )

    def select_many(self, args):
        previous = self.targets.copy()
        try:
            for candidate in args["candidates"]:
                self.select({**args, **candidate})
            return [self.describe(c["name"]) for c in args["candidates"]]
        except Exception:
            self.targets = previous
            raise

    def select(self, args):
        if args["confirmed"] is not True:
            raise ValueError("Explicit target confirmation is required")
        name = args["name"]
        if not re.fullmatch("[a-zA-Z0-9_-]{1,48}", name):
            raise ValueError(
                "Use a short target name containing letters, digits, underscore or hyphen"
            )
        if self.targets.get(name, {}).get("status") == "ready":
            raise ValueError("Target name already exists; reuse it or choose a different name")
        record = self.scans.get(args["scanId"])
        if not record or record["expires"] <= self.clock():
            raise ValueError(
                "Scan observation expired or belongs to another session; scan again before selection"
            )
        candidate = next(
            (c for c in record["candidates"] if c["candidateId"] == args["candidateId"]), None
        )
        if not candidate:
            raise ValueError("Candidate is not part of this completed scan")
        if not candidate["identityComplete"]:
            raise ValueError(
                "Presence observed but identity is incomplete: resolve identity reads before selection; no Status Return Level writes"
            )
        bus = record["bus"]
        t = dict(
            port=bus["port"],
            _busKey=bus.get("_busKey", bus["port"]),
            model=candidate["modelNumber"],
            firmware=candidate["firmwareVersion"],
            protocol=candidate["protocol"],
            id=candidate["id"],
            baud=candidate["baud"],
            catalogId=args.get("catalogId"),
            peerIds=args.get("peerIds", []),
        )
        model = self.registry.model(t)
        t["catalogId"] = model["catalogId"]
        same = [
            c
            for c in record["candidates"]
            if c["baud"] == t["baud"] and c["protocol"] == t["protocol"]
        ]
        if sum(c["id"] == t["id"] for c in same) != 1:
            raise ValueError("Ambiguous responder address; resolve duplicate IDs before selection")
        peers = [c for c in same if c["id"] in t["peerIds"]]
        if model["dualAxis"]:
            if (
                len(t["peerIds"]) != 1
                or t["id"] in t["peerIds"]
                or len(peers) != 1
                or not peers[0]["identityComplete"]
                or any(peers[0].get(k) != candidate[k] for k in ("modelNumber", "firmwareVersion"))
            ):
                raise ValueError(
                    "Dual-axis selection requires the explicitly observed peer endpoint"
                )
        elif t["peerIds"]:
            raise ValueError("Peer endpoints are only applicable to a verified dual-axis unit")
        if "model" in bus:
            if any(bus[k] != v for k, v in t.items() if k in bus):
                raise ValueError(
                    "A target-specific grant cannot authorize a different device identity or rate; use a separately authorized port-only bus"
                )
            if bus.get("peerIds", []) != t["peerIds"]:
                raise ValueError(
                    "Target-specific axis cohort changed; use a separately authorized port-only bus"
                )
        record["verify"]()
        if self.scans.get(args["scanId"]) is not record or record["expires"] <= self.clock():
            raise ValueError("Observation changed during selection; scan again")
        if any(
            old["status"] == "ready"
            and same_bus(old, t)
            and all(old.get(k, t[k]) == t[k] for k in ("id", "baud", "protocol"))
            for old in self.targets.values()
        ):
            raise ValueError("This address is already selected; reuse its existing target")
        isolated = args.get("isolatedBus", False)
        self.targets[name] = dict(
            t,
            isolatedBus=isolated,
            addressingVerified=isolated or args.get("addressingVerified", False),
            allowScan=bus["allowScan"],
            allowConfigure=bus["allowConfigure"],
            status="ready",
            revision=0,
            verify=record["verify"],
        )
        return self.describe(name)

    def target(self, name):
        t = self.targets.get(name)
        if not t:
            raise ValueError("Select one target from a completed scan or operator config")
        if t["status"] == "read-disabled-by-command":
            raise ValueError(
                "The last explicit Status Return Level0 command disabled READ replies. This is a device observability constraint, not a plugin permission; re-identify through a manufacturer-supported method before further writes."
            )
        if t["status"] != "ready":
            raise ValueError(
                "Target requires reconciliation: confirm closure/exclusive bus ownership, then scan and explicitly select again; no blind write retry"
            )
        return t

    def retire(self, bus, reason, exclude=None):
        self.clear(bus)
        for name, t in self.targets.items():
            if name != exclude and same_bus(t, bus):
                t.update(status="reconciliation-required", reason=reason)

    def peers(self, target):
        def wire(t):
            if "protocol" in t:
                return t["protocol"]
            try:
                return self.registry.model(t)["protocol"]
            except ValueError:
                return t.get("protocol")

        protocol = wire(target)
        return {
            name: t
            for name, t in self.targets.items()
            if t["id"] != target["id"]
            and same_bus(t, target)
            and t["baud"] == target["baud"]
            and wire(t) == protocol
        }

    def listeners(self, t):
        return [
            name for name, peer in self.peers(t).items() if peer.get("secondaryId") == t["id"] < 253
        ]

    def observe_read(self, targets, result):
        if result["outcome"] != "read" or not (
            result["closureConfirmed"] and result["busReservationReleased"]
        ):
            return
        by_id = {t["id"]: t for t in targets}
        for row in result["items"]:
            if row["item"].split("@", 1)[0] in SECONDARY_IDS:
                by_id[row.get("id", targets[0]["id"])]["secondaryId"] = row["rawUnsigned"]

    def describe(self, name):
        t = self.targets[name]
        return dict(
            name=name,
            **{k: v for k, v in t.items() if k not in ("verify", "_busKey")},
            knownSecondaryListeners=self.listeners(t),
            persistence="session only; operator config file is unchanged",
        )

    def details(self):
        return [self.describe(n) for n in self.targets]

    def settle(self, name, r):
        t = self.targets[name]
        outcome = r["outcome"]
        closed = r["closureConfirmed"] and r["busReservationReleased"]
        if closed and outcome in ("verified", "accepted-pending"):
            previous = {
                "id": t["id"],
                "baud": t["baud"],
                "protocol": self.registry.model(t)["protocol"],
            }
            if previous != r["location"]:
                self.retire(t, "communication identity changed; select again", name)
            t.update(r["location"], revision=t["revision"] + 1)
            if outcome == "verified":
                t.pop("observability", None)
                t.pop("reason", None)
            if r.get("effectItem") in SECONDARY_IDS:
                t["secondaryId"] = r.get("effectiveValue", r["requested"])
        elif closed and outcome == "not_written" and r.get("identityVerifiedBefore"):
            t.update(lastOutcome=outcome, lastReason=r.get("error"))
        elif (
            closed
            and outcome == "transmitted-unverifiable"
            and r.get("observability") in ("read-disabled-by-command", "read-unavailable")
        ):
            t.update(
                observability=r["observability"],
                status="ready" if t.get("protocol") == 2 else "read-disabled-by-command",
                reason="READ replies unavailable; only independently verifiable documented operations can proceed, with no automatic retry/restore",
            )
        else:
            self.retire(t, "uncertain device or bus state")
        r["sessionTarget"] = self.describe(name)
