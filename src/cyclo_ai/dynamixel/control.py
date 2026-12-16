"""Named Control Table operations, independent of the MCP host."""

from .cancellation import checkpoint
from .discovery import identity, observation
from .group import binding
from .registry import item_for, write_request
from .sdk import CommunicationError
from .session import SECONDARY_IDS
from .table_conditions import live
from .validation import resolve_alias
from .workflow import configure, require_address

PROTOCOL_FIELDS = (
    "Model Number",
    "Firmware Version",
    "ID",
    "Baud Rate",
    "Torque Enable",
    "Drive Mode",
    "Operating Mode",
)
MODE_FIELDS = (
    "Operating Mode",
    "Torque Enable",
    "Profile Velocity",
    "Profile Acceleration",
    "Goal Current",
    "Goal PWM",
    "Position P Gain",
    "Present Position",
)


def read_secondary(reg, connection, peer):
    model = reg.model(peer)
    row = next((i for i in model["items"] if i["name"] in SECONDARY_IDS), None)
    if not row:
        return None
    if (
        not peer["allowScan"]
        or row["readStatus"] != "resolved-raw"
        or peer["firmware"] < row.get("minimumFirmware", 0)
        or model["protocol"] not in row.get("protocols", [model["protocol"]])
    ):
        raise ValueError("Cannot verify secondary ID for this device and read policy")
    if "verify" in peer:
        peer["verify"]()
    identity(reg, connection, peer, model)
    data = connection.read(peer["id"], row["address"], row["width"])
    if len(data) != row["width"]:
        raise ValueError("Invalid secondary ID width")
    return int.from_bytes(data, "little")


def read_items(reg, link, t, keys):
    m = reg.model(t)
    items = [item_for(m, k) for k in keys]
    if (
        not items
        or len({i["key"] for i in items}) != len(items)
        or any(i["readStatus"] != "resolved-raw" for i in items)
    ):
        raise ValueError("Choose unique source-resolved items from this device table")
    if any(
        t["firmware"] < i.get("minimumFirmware", 0)
        or m["protocol"] not in i.get("protocols", [m["protocol"]])
        for i in items
    ):
        raise ValueError("Item is unavailable for the observed firmware/protocol")
    r = dict(outcome="read", items=[])
    try:
        c = link.open(t["baud"], m["protocol"])
        identity(reg, c, t, m)
        for item in items:
            checkpoint()
            value = observation(item, c.read(t["id"], item["address"], item["width"]))
            value["interpretation"] = (
                "raw bytes only; signed/unit semantics unresolved"
                if item["encoding"] == "unresolved"
                else "documented raw value"
            )
            r["items"].append(value)
        identity(reg, c, t, m)
    except Exception as exc:
        r.update(outcome="failed", error=str(exc))
    return link.finish(r, read=True)


def alias_plan(c, t, m, origin, value):
    item, offset, address, mappings = resolve_alias(m["items"], origin, c, t["id"])
    data = list(c.read(t["id"], item["address"], item["width"]))
    if len(data) != item["width"]:
        raise ValueError("Indirect destination snapshot width mismatch")
    data[offset] = value
    effective = int.from_bytes(
        data, "little", signed=item["write"].get("encoding") == "twos-complement"
    )
    write_request(m, item, effective)
    return item, effective, address, data, [dict(item=k, value=v) for k, v in mappings.items()]


class Write:
    def __init__(self, reg, link, target, key, value):
        self.reg, self.link, self.t = reg, link, target
        self.m = m = reg.model(target)
        self.rows = {i["name"]: i for i in m["items"]}
        self.origin = self.item = item_for(m, key)
        self.requested = value
        self.data = write_request(m, self.item, value)
        self.address = self.item["address"]
        require_address(target, m)
        self.r = dict(
            outcome="not_written",
            item=self.item["key"],
            requested=value,
            location=dict(id=target["id"], baud=target["baud"], protocol=m["protocol"]),
            source=self.item["source"],
            warnings=self.item["write"].get("warnings", []),
        )
        self.attempted = False
        self.before_protocol = None

    def open(self, protocol):
        self.c = self.link.open(self.t["baud"], protocol)
        self.m = dict(self.m, protocol=protocol)
        self.ping_only = identity(self.reg, self.c, self.t, self.m, True).get(
            "readbackUnavailable", False
        )

    def read(self, name, device_id=None):
        checkpoint()
        row = item_for(self.m, name)
        if row["readStatus"] != "resolved-raw":
            raise ValueError("Required precondition item has unresolved source metadata")
        data = self.c.read(
            self.t["id"] if device_id is None else device_id, row["address"], row["width"]
        )
        if len(data) != row["width"]:
            raise ValueError("Read width mismatch")
        return int.from_bytes(data, "little", signed=row["encoding"] == "twos-complement")

    def snapshot(self, fields):
        return {k: self.read(k) for k in fields if k in self.rows}

    def prepare(self):
        r = self.r
        self.open(self.m["protocol"])
        r["identityVerifiedBefore"] = True
        self.b = binding(self.t, self.m, self.origin)
        if self.origin["write"]["kind"] == "indirect-data":
            self.item, self.requested, self.address, self.data, evidence = alias_plan(
                self.c, self.t, self.m, self.origin, self.requested
            )
            r.update(
                effectiveItem=self.item["key"],
                effectiveValue=self.requested,
                mappingEvidence=evidence,
            )
            self.b["expectedAliasMappings"] = evidence
        self.b["expectedEffectiveItem"] = self.item["key"]
        if self.ping_only:
            self.b["identityMode"] = "ping-payload"
        self.rule = self.item["write"]
        self.kind = self.rule["kind"]
        r.update(
            effectItem=self.item["name"],
            warnings=list(dict.fromkeys([*r["warnings"], *self.rule.get("warnings", [])])),
        )

    def preflight(self):
        if self.m["dualAxis"]:
            peer = self.t["peerIds"][0]
            identity(
                self.reg,
                self.c,
                dict(self.t, id=peer),
                self.m,
                not self.rule.get("requiresTorqueOff"),
            )
            if "mappingEvidence" in self.r or self.item["memory"] != "EEPROM":
                for name in SECONDARY_IDS:
                    if name in self.rows and self.read(name, peer) == self.t["id"]:
                        raise ValueError(
                            "Known peer Secondary ID listens at the selected primary address; one-target RAM write would affect another axis"
                        )
            if self.rule.get("requiresTorqueOff") and self.read("Torque Enable", peer) != 0:
                raise ValueError("Documented EEPROM write requires both axes already torque-off")
        try:
            self.r["before"] = self.read(self.item["name"])
        except CommunicationError as exc:
            if not self.ping_only or exc.kind != "no-response":
                raise
            self.r["beforeUnavailable"] = (
                "Device READ replies unavailable; verified Protocol2 Ping identity is retained"
            )
        conditions = live(
            self.rule,
            self.requested,
            self.read,
            self.t["firmware"],
            self.m["protocol"],
            self.rows.__contains__,
        )
        self.r["preconditions"] = conditions["observed"]
        if conditions["effects"]:
            self.r["preconditions"]["effectiveModeNotes"] = conditions["effects"]
        status = 2
        if "Status Return Level" in self.rows:
            try:
                status = self.read("Status Return Level")
            except CommunicationError as exc:
                if not self.ping_only or exc.kind != "no-response":
                    raise
                status = 0
        if self.kind == "protocol-transition" and self.requested != self.m["protocol"]:
            if self.requested not in self.m["protocols"]:
                raise ValueError(
                    "Requested protocol is not documented for this model/firmware identity"
                )
            self.before_protocol = self.snapshot(PROTOCOL_FIELDS)
            other = self.link.open(self.t["baud"], self.requested)
            if other.ping(self.t["id"]):
                raise ValueError(
                    "Destination protocol/address already responds; cannot prove transition uniqueness"
                )
            self.open(self.m["protocol"])
            if self.snapshot(PROTOCOL_FIELDS) != self.before_protocol:
                raise ValueError("Source identity/context changed during protocol preflight")
        self.c.bind(self.b)
        if "mappingEvidence" in self.r:
            fresh = alias_plan(self.c, self.t, self.m, self.origin, self.r["requested"])
            if fresh != (
                self.item,
                self.requested,
                self.address,
                self.data,
                self.r["mappingEvidence"],
            ):
                raise ValueError("Indirect mapping/value changed after confirmation; no frame sent")
        return (
            status == 2
            and not (self.kind == "return-level" and self.requested < 2)
            and self.before_protocol is None
        )

    def verify(self):
        r = self.r
        if self.kind == "return-level" and self.requested == 0:
            r.update(
                outcome="transmitted-unverifiable",
                observability="read-disabled-by-command",
                meaning="The explicit request disables READ/WRITE replies; transmission is not a fabricated device readback. No automatic restore/retry.",
            )
            return
        if self.ping_only and self.kind != "return-level":
            r.update(
                outcome="transmitted-unverifiable",
                observability="read-unavailable",
                meaning="Static contract validated with Protocol2 Ping identity; device READ replies unavailable, so no device readback is claimed",
            )
            return
        if self.before_protocol is not None:
            self.open(self.requested)
            r["location"]["protocol"] = self.requested
        identity(self.reg, self.c, self.t, self.m)
        observed = r["observed"] = self.read(self.item["name"])
        equivalent = next(
            (
                x["effective"]
                for x in self.rule.get("normalizationTable", [])
                if x["input"][0] <= self.requested <= x["input"][1]
            ),
            None,
        )
        if observed not in [self.requested, equivalent, *self.rule.get("readbackValues", [])]:
            raise ValueError("Item readback mismatch; no automatic retry or rollback")
        if (
            self.before_protocol is not None
            and self.snapshot(PROTOCOL_FIELDS) != self.before_protocol
        ):
            raise ValueError("Protocol transition snapshot continuity mismatch")
        if self.item["name"] == "Operating Mode":
            r["after"] = self.snapshot(MODE_FIELDS)
        if observed in self.rule.get("pendingReadbackValues", []):
            r.update(
                outcome="accepted-pending",
                meaning="Documented command accepted; processing remains pending and requires read-only status inspection",
            )
        else:
            r.update(
                outcome="verified",
                meaning="Register state/equivalent documented representation verified; not physical behavior or trajectory completion",
            )

    def run(self):
        r = self.r
        try:
            self.prepare()
            change = None
            if self.kind == "id-transition" and self.requested != self.t["id"]:
                change = ("id", self.requested)
            if (
                self.kind == "baud-transition"
                and self.requested != self.m["bauds"][str(self.t["baud"])]
            ):
                change = (
                    "baud",
                    next(int(k) for k, v in self.m["bauds"].items() if v == self.requested),
                )
            if change:
                self.link.close()
                result = configure(
                    self.reg, self.link, self.t, *change, alias=(self.b, self.address, self.data)
                )
                result.update(
                    {
                        k: r[k]
                        for k in (
                            "item",
                            "effectItem",
                            "requested",
                            "effectiveItem",
                            "effectiveValue",
                        )
                        if k in r
                    }
                )
                result["warnings"].extend(r["warnings"])
                return result
            expect = self.preflight()
            if self.link.before_write:
                self.link.before_write(self.c)
            checkpoint()
            try:
                response = self.c.write(self.t["id"], self.address, self.data, expect)
                self.attempted = True
                if response is not None:
                    r["transmission"] = response
            except Exception as exc:
                sent = getattr(self.c, "write_attempted", None)
                self.attempted = sent is not False
                if (
                    sent is not True
                    or not expect
                    or not isinstance(exc, (CommunicationError, OSError))
                ):
                    raise
                r["ackError"] = str(exc)
            checkpoint()
            self.verify()
        except Exception as exc:
            r.update(outcome="uncertain" if self.attempted else "not_written", error=str(exc))
        return self.link.finish(r, self.attempted)
