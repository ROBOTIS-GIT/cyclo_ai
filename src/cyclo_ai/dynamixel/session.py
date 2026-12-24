"""In-memory grants and observations. Caller holds the session lock during mutations."""

from collections import Counter
from threading import RLock

SECONDARY_IDS = ("Secondary ID", "Secondary(Shadow) ID")


def same_bus(a, b):
    if isinstance(b, str):
        return a["port"] == b
    return a["port"] == b["port"] or a.get("_busKey", a["port"]) == b.get("_busKey", b["port"])


def same_endpoint(a, b):
    if a["port"].startswith(("tcp://", "udp://")):
        return a["port"] == b["port"]
    return same_bus(a, b)


def address(target):
    return target["id"], target["baud"], target["protocol"]


def in_scope(t, scope):
    ids = scope["protocol1Ids"] if t["protocol"] == 1 else scope["ids"]
    return (
        t["protocol"] in scope["protocols"]
        and t["baud"] in scope["bauds"]
        and (ids is None or t["id"] in ids)
        and ("catalogId" not in scope or t["catalogId"] == scope["catalogId"])
    )


def available_name(device_id, targets):
    base = f"motor{device_id}"
    name, suffix = base, 2
    while name in targets:
        name = f"{base}_{suffix}"
        suffix += 1
    return name


def verified_prior(old):
    if old.get("status") != "ready" or "verify" not in old:
        return {}
    try:
        old["verify"]()
    except (OSError, RuntimeError):
        # A new adapter can reuse the same port, ID and model.
        return {}
    return old


def dual_peer(row, devices, pair):
    peers = [i for i in pair if i != row["id"]]
    matches = [
        d
        for d in devices
        if d["id"] in peers and d["baud"] == row["baud"] and d["protocol"] == row["protocol"]
    ]
    if (
        len(pair) != 2
        or len(peers) != 1
        or len(matches) != 1
        or not matches[0]["identityComplete"]
        or any(
            matches[0].get(k) != row[k]
            for k in ("modelNumber", "firmwareVersion", "catalogCandidates")
        )
    ):
        raise ValueError("Confirm both observed IDs of this dual-axis device with peerIds")
    return peers


class Session:
    def __init__(self, registry, config, dynamic=True):
        self.registry = registry
        self.dynamic = dynamic
        self.configured = frozenset(config["targets"])
        self.targets = {
            k: dict(t, status="ready", revision=0) for k, t in config["targets"].items()
        }
        self.buses = config["buses"]
        self.unresolved_read_ids = set()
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

    def register(self, bus, result, verify, args):
        """Publish a complete scan atomically. Never treat discovery as a write grant."""
        devices = result["devices"]
        registered = []
        summary = {"registeredTargets": registered, "inactiveTargets": []}
        labels = {m["catalogId"]: m["name"] for m in self.registry.models}
        for row in devices:
            candidates = row.get("catalogCandidates", [])
            catalog_id = candidates[0] if len(candidates) == 1 else None
            row.update(
                port=bus["port"],
                target=None,
                model=labels.get(catalog_id),
                catalogId=catalog_id,
                status="incomplete",
                configurationSupported=False,
            )
        if not all(
            result.get(k) for k in ("complete", "closureConfirmed", "busReservationReleased")
        ):
            return summary

        verify()
        counts = Counter(address(d) for d in devices)
        assertions = args if "port" in args or "bus" in args else {}
        updated = self.targets.copy()
        for row in devices:
            if counts[address(row)] != 1:
                row["status"] = "ambiguous"
                continue
            if not row["identityComplete"]:
                row["status"] = "unverified"
                continue
            if not row["catalogId"]:
                row["status"] = "ambiguous"
                continue
            try:
                name, target = self.observed(bus, row, devices, verify, assertions, updated)
            except ValueError as exc:
                row.update(status="restricted", reason=str(exc))
                continue
            updated[name] = target
            registered.append(name)
            row.update(
                target=name,
                status="ready",
                peerIds=target.get("peerIds", []),
                isolatedBus=target.get("isolatedBus", False),
                addressingVerified=target.get("addressingVerified", False),
                configurationSupported=target["allowConfigure"]
                and (target.get("addressingVerified", False) or target.get("isolatedBus", False)),
            )

        summary["inactiveTargets"] = self.deactivate_missing(bus, result, registered, updated)
        self.targets = updated
        return summary

    def deactivate_missing(self, bus, result, registered, updated):
        inactive = []
        # An explicit catalog choice can resolve a model number shared by two
        # variants. Never leave two writable names for the same wire address.
        claimed = {address(d) for d in result["devices"] if d["target"]}
        for name, old in self.targets.items():
            if name in self.configured or name in registered or old["status"] == "inactive":
                continue
            if same_endpoint(old, bus) and (
                address(old) in claimed or in_scope(old, result["scope"])
            ):
                updated[name] = dict(
                    old,
                    status="inactive",
                    reason="No matching verified identity in the latest scan",
                    revision=old["revision"] + 1,
                )
                inactive.append(name)
        return inactive

    def observed(self, bus, row, devices, verify, args, updated):
        t = dict(
            port=bus["port"],
            _busKey=bus.get("_busKey", bus["port"]),
            canonicalPort=bus.get("canonicalPort", bus["port"]),
            model=row["modelNumber"],
            firmware=row["firmwareVersion"],
            protocol=row["protocol"],
            id=row["id"],
            baud=row["baud"],
            catalogId=row["catalogId"],
        )
        m = self.registry.model(t)
        name, old, allow_configure = self.match_target(bus, t)
        if name in self.configured:
            target = dict(old, status="ready", revision=old["revision"] + 1)
            target.pop("reason", None)
            return name, target
        if not name:
            name = available_name(t["id"], updated)
        prior = verified_prior(old)
        pair = args.get("peerIds", [t["id"], *prior.get("peerIds", [])])
        peers = dual_peer(row, devices, pair) if m["dualAxis"] else []
        isolated = len(devices) == 1 and args.get("isolatedBus", prior.get("isolatedBus", False))
        verified = args.get("addressingVerified", prior.get("addressingVerified", False))
        t.update(
            status="ready",
            verify=verify,
            peerIds=peers,
            revision=old.get("revision", -1) + 1,
            isolatedBus=isolated,
            addressingVerified=verified,
            allowScan=bus["allowScan"],
            allowConfigure=allow_configure,
        )
        if "secondaryId" in prior:
            t["secondaryId"] = prior["secondaryId"]
        return name, t

    def match_target(self, bus, t):
        if "model" in bus and not self.same_identity(bus, t):
            raise ValueError(
                "A target-specific grant cannot authorize a different identity or rate"
            )
        occupants = [
            (name, old)
            for name, old in self.targets.items()
            if same_endpoint(old, t)
            and old["id"] == t["id"]
            and old["baud"] == t["baud"]
            and old.get("protocol", t["protocol"]) == t["protocol"]
        ]
        matches = [(name, old) for name, old in occupants if self.same_identity(old, t)]
        if len(matches) > 1:
            raise ValueError("Several existing targets share this address")
        name, old = matches[0] if matches else (None, {})
        if any(k in self.configured and k != name for k, _ in occupants):
            raise ValueError("Observed identity differs from the operator configuration")
        if not bus["allowScan"] or not all(o["allowScan"] for _, o in occupants):
            raise ValueError("Operator policy does not allow scanning this target")
        allow_configure = bus["allowConfigure"] and all(o["allowConfigure"] for _, o in occupants)
        return name, old, allow_configure

    def same_identity(self, old, observed):
        if "protocol" not in old or "catalogId" not in old:
            model = self.registry.model(old)
            if any(model[k] != observed[k] for k in ("protocol", "catalogId")):
                return False
        return all(
            old.get(k, observed[k]) == observed[k]
            for k in ("id", "baud", "protocol", "model", "firmware", "catalogId", "_busKey")
        )

    def target(self, name):
        t = self.targets.get(name)
        if not t:
            raise ValueError("Use a target returned by a completed scan or operator config")
        if t["status"] == "read-disabled-by-command":
            raise ValueError(
                "The last explicit Status Return Level0 command disabled READ replies. This is a device observability constraint, not a plugin permission; re-identify through a manufacturer-supported method before further writes."
            )
        if t["status"] != "ready":
            raise ValueError(
                "Target requires reconciliation: confirm closure/exclusive bus ownership, then scan again before retrying"
            )
        return t

    def retire(self, bus, reason, exclude=None):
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
        if result["outcome"] not in ("read", "partial") or not (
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
                self.retire(t, "communication identity changed, scan again", name)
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
