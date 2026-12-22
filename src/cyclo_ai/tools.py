"""Tool routing and operator policy. Packet work runs outside the session lock."""

import os
from threading import Lock
from time import monotonic

from . import source
from .config import confirm, hardware_enabled, read_config
from .dynamixel import group, sdk
from .dynamixel.bus import BUS_WAIT_SECONDS, Lease, Link, port_binding, wait_for_bus
from .dynamixel.cancellation import checkpoint
from .dynamixel.control import Write, read_items, read_secondary
from .dynamixel.discovery import inspect_bytes, inspect_plan, scan, scan_plan
from .dynamixel.registry import Registry, item_for, write_request
from .dynamixel.session import Session
from .dynamixel.workflow import swap_ids, swap_plan
from .source_cache import SourceCache


class Tools:
    def __init__(self, env=None, *, connect=None, ports=sdk.ports, lease=Lease, fetch=None):
        env = os.environ if env is None else env
        self.enabled = hardware_enabled(env)
        self.config = read_config(env)
        self._dynamic = not env.get("CYCLO_PRODUCTS_CONFIG")
        self._init_lock = Lock()
        self._session = None
        # Operator profiles must still be validated and bound at startup.
        custom = env.get("CYCLO_PRODUCTS_CUSTOM_TABLES")
        if custom:
            self._session = Session(Registry(custom), self.config, self._dynamic)
        self.connect = connect or self.sdk_connect
        self.ports = ports
        self.lease = lease
        self.fetch = fetch
        self.cache = SourceCache(env)
        self.busy = set()

    @property
    def session(self):
        # Concurrent first device calls must share a single session and bus policy.
        with self._init_lock:
            if self._session is None:
                self._session = Session(Registry(), self.config, self._dynamic)
            return self._session

    @property
    def reg(self):
        return self.session.registry

    def sdk_connect(self, port, baud, timeout, protocol):
        reg = self.reg
        if reg.custom_path:
            reg = Registry(reg.custom_path)
            if reg.custom != self.reg.custom:
                raise ValueError("Custom contract changed; restart and re-identify")
        return sdk.Connection(registry=reg).open(port, baud, timeout, protocol)

    def authorize(self):
        if not self.enabled:
            raise PermissionError(
                "Hardware and OS serial discovery are disabled. No port or device access occurred."
            )

    def registry(self, cid):
        models = []
        for m in self.reg.models:
            if cid and cid != m["catalogId"]:
                continue
            row = {
                k: m[k]
                for k in (
                    "catalogId",
                    "name",
                    "modelNumbers",
                    "protocols",
                    "dualAxis",
                    "capabilities",
                )
            }
            if cid:
                row.update({k: m[k] for k in ("registers", "bauds", "source")})
            else:
                row["capabilities"] = {
                    k: {field: v[field] for field in ("status", "reason") if field in v}
                    for k, v in m["capabilities"].items()
                }
            models.append(row)
        return dict(
            models=models,
            catalogSummary=self.reg.catalog["summary"],
            hardwareEnabled=self.enabled,
            targets=list(self.session.targets),
            targetDetails=self.session.details(),
            buses=list(self.session.buses),
            runtimeTested="mocks only; no installed-host or physical-device verification",
            unsupported=[
                "unreviewed writes",
                "reset",
                "reboot",
                "flashing",
                "unresolved per-item semantics",
            ],
        )

    def call(self, name, a):
        if name == "robotis_source":
            return source.call(self.cache, self.fetch, a)
        if not name.startswith("dynamixel_"):
            raise ValueError(f"Unknown tool {name}")
        op = name.removeprefix("dynamixel_")
        if op == "ports":
            confirm(a)
            if not self.config["allowPortDiscovery"]:
                raise PermissionError("Port discovery is not authorized in operator config")
            self.authorize()
            return dict(
                ports=self.ports(),
                selectionRequired=True,
                warning="Adapter identity is not actuator identity. Choose a port and bounded scan explicitly.",
            )
        s = self.session
        with s.lock:
            checkpoint()
            if op == "registry":
                return self.registry(a.get("catalogId"))
            if op == "targets":
                return dict(
                    targets=s.details(),
                    persistence="session only; explicit operator config remains unchanged",
                )
            if op == "select":
                return dict(target=s.select(a))
            if op == "select_many":
                return dict(targets=s.select_many(a))
            targets, preview, work, ram = self.plan(op, a)
            if a["dryRun"]:
                return dict(executed=False, **preview)
            confirm(a)
            write = op in ("write", "write_many", "swap_ids")
            permission = "allowConfigure" if write else "allowScan"
            if not all(t[permission] for t in targets):
                raise PermissionError(
                    "Unknown target or operation not authorized in operator config"
                )
            self.authorize()
            port = targets[0]["port"]
            selected = {id(t) for t in targets}
            identities = [
                (name, t, t["revision"], t["status"])
                for name, t in s.targets.items()
                if id(t) in selected
            ]
        lease, key = self.claim(port, targets, identities, permission)
        try:
            return self.execute(op, a, targets, work, ram, write, lease, key)
        finally:
            with s.lock:
                self.busy.remove(key)

    def claim(self, port, targets, identities, permission):
        """Wait outside the session lock, then validate the original plan before I/O."""
        s = self.session
        deadline = monotonic() + BUS_WAIT_SECONDS
        lease = self.lease(port)
        key = getattr(lease, "key", lease.port)
        try:
            # The previous owner may have closed its port but still need s.lock
            # to record an ID change or retire targets after an uncertain write.
            while True:
                with s.lock:
                    checkpoint()
                    if key not in self.busy:
                        self.check_plan(port, targets, identities, permission)
                        self.busy.add(key)
                        return lease, key
                wait_for_bus(deadline)
        except BaseException:
            lease.release()
            raise

    def check_plan(self, port, targets, identities, permission):
        s = self.session
        for name, original, revision, status in identities:
            if (
                s.targets.get(name) is not original
                or original["revision"] != revision
                or original["status"] != status
            ):
                raise ValueError("Target changed while waiting for the bus. Check it again.")
        self.authorize()
        if not all(t[permission] and t["port"] == port for t in targets):
            raise PermissionError("Bus or target authorization changed")

    def check_secondary(self, connection, peers, primary_ids):
        for peer in peers:
            checkpoint()
            value = read_secondary(self.reg, connection, peer)
            if value is None:
                continue
            with self.session.lock:
                peer["secondaryId"] = value
            if value < 253 and value != peer["id"] and value in primary_ids:
                raise ValueError("Another selected device listens at this secondary ID")

    def execute(self, op, a, targets, work, ram, write, lease, key):
        s = self.session
        bus = targets[0]
        entered = False
        bound = False
        result = None

        def connect(baud, timeout, protocol):
            lease.verify()
            return self.connect(lease.port, baud, timeout, protocol)

        link = Link(connect)
        try:
            lease.verify()
            with s.lock:
                # Configured targets have no scan to establish their physical bus.
                for t in s.targets.values():
                    if "verify" not in t and "_busKey" not in t and isinstance(lease, Lease):
                        try:
                            _, _, t["_busKey"] = port_binding(t["port"])
                        except (OSError, ValueError):
                            continue
                for t in targets:
                    if "verify" in t:
                        t["verify"]()
                    if t.get("_busKey", key) != key:
                        raise RuntimeError("Bus binding changed; scan and select again")
                    t["_busKey"] = key
                    t["canonicalPort"] = lease.port
                if write or op == "scan":
                    s.clear(bus)
                bound = True
                if ram:
                    peers = {}
                    for t in targets:
                        peers.update(s.peers(t))
                        listeners = s.listeners(t)
                        if listeners:
                            raise ValueError(
                                "Known secondary listeners would receive this one-target RAM write: "
                                + ", ".join(listeners)
                                + ". Read/EEPROM access is separate; no group write is inferred."
                            )
                    selected = [p for p in peers.values() if p["status"] == "ready"]
                    primary_ids = {t["id"] for t in targets}
                    if bus["port"].startswith(("tcp://", "udp://")) and any(
                        peer["port"] != bus["port"] for peer in selected
                    ):
                        raise ValueError(
                            "Cannot verify secondary IDs across separate bridge endpoints"
                        )
                    if selected:
                        link.before_write = lambda c: self.check_secondary(c, selected, primary_ids)
            checkpoint()
            entered = True
            result = work(link)
        except Exception as exc:
            if entered or not bound:
                exc.requires_reidentification = True
                if write:
                    with s.lock:
                        s.retire(bus, "bus binding or ownership changed")
            raise
        finally:
            try:
                link.close()
            finally:
                closed = not link.uncertain and (
                    result is None or result.get("closureConfirmed") is True
                )
                released = closed and lease.release()
        result["busReservationReleased"] = released
        with s.lock:
            try:
                checkpoint()
            except TimeoutError:
                if write:
                    s.retire(bus, "Interrupted write requires read-only reconciliation")
                raise
            if op == "scan":
                selection = s.record(targets[0], result, lease.verify)
                result.update(
                    selection,
                    selectionRequired=True,
                    next="Select the requested observed candidate when the current task already identifies it and verifies addressing; ask only if target/addressing is unresolved."
                    if selection
                    else "No selectable observation: inspect completeness/errors and do not guess a device.",
                )
            elif op in ("read", "read_many"):
                s.observe_read(targets, result)
            elif op == "write":
                s.settle(a["target"], result)
            elif op == "write_many" and (not released or result["outcome"] == "uncertain"):
                s.retire(bus, "Group write requires read-only reconciliation")
            elif op == "swap_ids":
                s.retire(bus, "ID swap changed bus addressing; re-identify affected targets")
                if result["outcome"] == "verified" and released:
                    names = [a["targetA"], a["targetB"]]
                    for name, side in zip(names, "ab"):
                        t = s.targets[name]
                        t.pop("reason", None)
                        t.update(
                            result["locations"][side], status="ready", revision=t["revision"] + 1
                        )
                    result["targets"] = [s.describe(n) for n in names]
        return result

    def plan(self, op, a):
        reg, s = self.reg, self.session
        if op in ("ping", "read_raw", "scan"):
            t = s.resolve(a)
            if not t["allowScan"]:
                raise PermissionError(
                    "Scan is not authorized on this bus"
                    if op == "scan"
                    else "Read inspection is not authorized on this bus"
                )
            if op == "scan":
                p = scan_plan(reg, a)
                return [t], dict(plan=p), lambda link: scan(reg, link, p), False
            expected = s.target(a["target"]) if a.get("target") else None
            p = inspect_plan(reg, t, a)
            return (
                [t],
                dict(
                    request=p,
                    interpretation="Raw bytes only; source-resolved named reads remain preferred",
                ),
                lambda link: inspect_bytes(reg, link, p, expected),
                False,
            )
        if op == "swap_ids":
            if a["targetA"] == a["targetB"]:
                raise ValueError("Select two distinct targets")
            targets = [s.target(a[k]) for k in ("targetA", "targetB")]
            stages = swap_plan(reg, *targets, a["temporaryId"])
            return (
                targets,
                dict(
                    stages=[[t["id"], dest] for t, dest in stages],
                    pending=[
                        "live identity/torque/lock states",
                        "free temporary/destination IDs",
                        "transition continuity and closure",
                    ],
                ),
                lambda link: swap_ids(reg, link, stages),
                False,
            )
        if op in ("read_many", "write_many"):
            write = op == "write_many"
            names = [x["target"] if write else x for x in a["targets"]]
            if len(set(names)) != len(names):
                raise ValueError("Choose unique target names")
            targets = [s.target(n) for n in names]
            if write and not all(t["allowConfigure"] for t in targets):
                raise PermissionError("Every group target must permit configuration")
            if not write and not all(t["allowScan"] for t in targets):
                raise PermissionError("Every selected target must permit reads")
            values = [x["value"] for x in a["targets"]] if write else None
            preview, entries = group.plan(reg, targets, a["item"], values)
            if not write:
                return targets, preview, lambda link: group.read_many(reg, link, entries), False
            m = reg.model(targets[0])
            return (
                targets,
                dict(
                    preview, pending=["live identity", "documented item preconditions", "readback"]
                ),
                lambda link: group.write_many(
                    link, targets[0]["baud"], m["protocol"], preview, entries
                ),
                True,
            )
        t = s.target(a["target"])
        m = reg.model(t)
        item = item_for(m, a["item"])
        if op == "read":
            row = dict(
                item=item["key"],
                **{k: item[k] for k in ("address", "width", "readStatus", "source")},
            )
            return [t], dict(items=[row]), lambda link: read_items(reg, link, t, [a["item"]]), False
        if op != "write":
            raise ValueError("Unknown tool")
        write_request(m, item, a["value"])
        preview = dict(
            item=item,
            requested=a["value"],
            pending=["live identity", "documented item preconditions", "readback"],
            warning="Preview performs no device I/O and is not an observed state or permission to change other items",
        )
        return (
            [t],
            preview,
            lambda link: Write(reg, link, t, a["item"], a["value"]).run(),
            item["memory"] != "EEPROM" or item["write"]["kind"] == "indirect-data",
        )
