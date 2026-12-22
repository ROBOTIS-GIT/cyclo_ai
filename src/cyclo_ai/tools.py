"""Tool routing and operator policy. Packet work runs outside the session lock."""

import os
import re
from math import ceil
from threading import Lock
from time import monotonic

from . import source
from .config import confirm, hardware_enabled, read_config
from .dynamixel import group, sdk
from .dynamixel.bus import (
    BUS_WAIT_SECONDS,
    BusBusy,
    Lease,
    Link,
    port_binding,
    wait_for_bus,
    windows_port,
)
from .dynamixel.cancellation import checkpoint
from .dynamixel.control import Write, read_items, read_secondary
from .dynamixel.discovery import inspect_bytes, inspect_plan, scan, scan_plan
from .dynamixel.registry import Registry, item_for, write_request
from .dynamixel.session import Session
from .dynamixel.workflow import swap_ids, swap_plan
from .source_cache import SourceCache

ADAPTER_NAME = re.compile(r"\b(?:U2D2|USB2DYNAMIXEL|DYNAMIXEL)\b", re.IGNORECASE)
GENERIC_SERIAL = re.compile(
    r"(?:ftdi )?(?:ft232h(?: usb uart)?|(?:ft232h )?usb (?:(?:<->|to) )?serial (?:converter|port))"
    r"(?: \(com[1-9][0-9]*\))?",
    re.IGNORECASE,
)


def serial_labels(port, *fields):
    # Linux can join the USB product and interface into one description.
    labels = []
    for field in fields:
        value = " ".join(str(port.get(field) or "").split())
        if value and value.casefold() != "n/a":
            labels.extend(value.split(" - "))
    return labels


def candidate_reason(port):
    path = port.get("path")
    if not isinstance(path, str) or path.strip().casefold() in ("", "n/a") or "://" in path:
        return None
    names = serial_labels(port, "product", "description")
    if any(ADAPTER_NAME.search(name) for name in names):
        return "product-name"
    if not names or (port.get("vid"), port.get("pid")) != (0x0403, 0x6014):
        return None
    # FT232H also powers dedicated instruments. A generic Windows description
    # must not override a more specific product or interface name.
    if all(GENERIC_SERIAL.fullmatch(name) for name in names + serial_labels(port, "interface")):
        return "ftdi-0403-6014"
    return None


def candidate_paths(ports):
    named, generic = {}, {}
    for port in ports:
        path = port.get("path")
        if not isinstance(path, str):
            continue
        try:
            key = windows_port(path)
        except ValueError:
            key = path
        if port["dynamixelCandidateReason"] == "product-name":
            named.setdefault(key, path)
        elif port["dynamixelCandidate"]:
            generic.setdefault(key, path)
        else:
            # Conflicting records for a single path rule out automatic FTDI selection.
            generic[key] = None
    if named:
        return list(named.values())
    paths = [path for path in generic.values() if path]
    if len(paths) > 1:
        raise ValueError(
            f"Multiple FTDI adapters found ({', '.join(paths)}). Specify the intended port."
        )
    return paths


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

    def list_ports(self, args):
        confirm(args)
        if not self.config["allowPortDiscovery"]:
            raise PermissionError("Port discovery is not authorized in operator config")
        self.authorize()
        result = []
        for port in self.ports():
            reason = candidate_reason(port)
            result.append(
                dict(port, dynamixelCandidate=bool(reason), dynamixelCandidateReason=reason)
            )
        return result

    def scan_locations(self, args):
        if not self._dynamic:
            return [{"bus": name} for name, bus in self.session.buses.items() if bus["allowScan"]]
        paths = candidate_paths(self.list_ports(args))
        return [{"port": path} for path in paths]

    def auto_scan(self, args):
        # Planning must not enumerate OS ports, even when discovery is enabled.
        plan = scan_plan(self.reg, args)
        if args.get("isolatedBus") or args.get("addressingVerified") or args.get("peerIds"):
            raise ValueError("Address and peer assertions require a specific port or bus")
        if args["dryRun"]:
            return dict(executed=False, plan=plan, automatic=True)
        confirm(args)
        self.authorize()
        locations = self.scan_locations(args)
        if not locations:
            raise ValueError(
                "No recognized DYNAMIXEL adapter. List ports and specify the correct port."
                if self._dynamic
                else "No configured bus allows scanning. Specify an authorized target."
            )
        if len(locations) == 1:
            return self.operation("scan", dict(args, **locations[0]))
        return self.scan_multiple(locations, args)

    def scan_multiple(self, locations, args):
        deadline = monotonic() + args.get("budgetMs", 3600000) / 1000
        summary = {"devices": [], "registeredTargets": [], "inactiveTargets": []}
        scans, errors = [], []
        for location in locations:
            checkpoint()
            remaining = ceil((deadline - monotonic()) * 1000)
            if remaining < 100:
                errors.append(
                    {**location, "error": "Scan budget exhausted", "errorCode": "TIMEOUT"}
                )
                break
            request = {**args, **location}
            if "budgetMs" in args:
                request["budgetMs"] = min(remaining, args["budgetMs"])
            try:
                result = self.operation("scan", request)
            except TimeoutError:
                raise
            except (ValueError, RuntimeError, OSError) as exc:
                code = "BUS_BUSY" if isinstance(exc, BusBusy) else "OPERATION_FAILED"
                errors.append({**location, "error": str(exc), "errorCode": code})
                continue
            for field in ("devices", "registeredTargets", "inactiveTargets"):
                summary[field].extend(result.pop(field))
            errors.extend({**location, **error} for error in result.pop("errors"))
            scans.append({**location, **result})
            if not result["closureConfirmed"] or not result["busReservationReleased"]:
                break

        if not scans:
            codes = {error["errorCode"] for error in errors}
            code = codes.pop() if len(codes) == 1 else "OPERATION_FAILED"
            summary.update(outcome="failed", errorCode=code, error=errors[0]["error"])
        return dict(
            **summary,
            errors=errors,
            scans=scans,
            complete=not errors
            and len(scans) == len(locations)
            and all(r["complete"] for r in scans),
            closureConfirmed=all(r["closureConfirmed"] for r in scans),
            busReservationReleased=all(r["busReservationReleased"] for r in scans),
        )

    def call(self, name, a):
        if name == "robotis_source":
            return source.call(self.cache, self.fetch, a)
        if name == "dynamixel_device":
            op = a["action"]
            if op == "ports":
                return dict(ports=self.list_ports(a))
            if op == "targets":
                with self.session.lock:
                    return dict(
                        targets=self.session.details(),
                        persistence="session only; explicit operator config remains unchanged",
                    )
            if op == "scan" and not any(k in a for k in ("port", "bus", "target")):
                return self.auto_scan(a)
            if op not in ("scan", "ping"):
                raise ValueError("Unknown device action")
        elif name in {
            "dynamixel_read",
            "dynamixel_read_many",
            "dynamixel_read_raw",
            "dynamixel_write",
            "dynamixel_write_many",
            "dynamixel_swap_ids",
        }:
            op = name.removeprefix("dynamixel_")
        else:
            raise ValueError(f"Unknown tool {name}")
        return self.operation(op, a)

    def operation(self, op, a):
        s = self.session
        with s.lock:
            checkpoint()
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
                        raise RuntimeError("Bus binding changed. Scan again.")
                    t["_busKey"] = key
                    t["canonicalPort"] = lease.port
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
                result.update(s.register(bus, result, lease.verify, a))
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
                if "target" in a:
                    protocol = t["protocol"] if "protocol" in t else reg.model(t)["protocol"]
                    scope = {"ids": [t["id"]], "bauds": [t["baud"]], "protocols": [protocol]}
                    if any(k in a and a[k] != v for k, v in scope.items()):
                        raise ValueError(
                            "A target-specific grant cannot scan another ID, rate or protocol"
                        )
                    a = {**a, **scope}
                elif "bauds" not in a:
                    known = [
                        v["baud"]
                        for v in s.targets.values()
                        if v["port"] == t["port"] and v["status"] == "ready"
                    ]
                    a = dict(a, _preferredBauds=known)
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
