import json
from functools import lru_cache

from ..config import REFERENCES
from .catalog_json import load_json
from .custom_tables import load_custom
from .table_conditions import scalar


@lru_cache(maxsize=1)
def bundled():
    return json.loads((REFERENCES / "control-tables.json").read_bytes()), load_json(
        REFERENCES / "control-items.json"
    )


class Registry:
    def __init__(self, custom_path=None):
        catalog, inventory = bundled()
        self.custom_path = custom_path
        self.custom = load_custom(custom_path)
        self.catalog = {**catalog, "models": catalog["models"] + self.custom["models"]}
        self.inventory = {**inventory, "models": inventory["models"] + self.custom["itemModels"]}
        self.items = {m["catalogId"]: m["items"] for m in self.inventory["models"]}
        self.models = []
        self.bauds = set()
        for m in self.catalog["models"]:
            if m["kind"] not in ("actuator", "controller", "sensor"):
                continue
            self.bauds.update(map(int, m["bauds"]))
            rows = {i["name"]: i["write"] for i in self.items[m["catalogId"]]}
            capabilities = {}
            for op, c in m["capabilities"].items():
                if c["status"] == "resolved":
                    names = [
                        c.get("register"),
                        *c.get("channels", []),
                        *(n for n in c.get("registers", []) if n != "Drive Mode"),
                    ]
                    c = dict(
                        c,
                        requiresTorqueOff=any(
                            rows.get(n, {}).get("requiresTorqueOff") is True for n in names
                        ),
                    )
                capabilities[op] = c
            self.models.append(
                dict(
                    m,
                    capabilities=capabilities,
                    idMaximum=rows.get("ID", {}).get("bounds", [0, 252])[1],
                )
            )

    def candidates(self, number, protocol=None):
        return [
            m
            for m in self.models
            if number in m["modelNumbers"] and (protocol is None or protocol in m["protocols"])
        ]

    def model(self, t):
        number, fw, cid = t.get("model"), t.get("firmware"), t.get("catalogId")
        if type(number) != int or type(fw) != int or not 0 <= fw <= 255:
            raise ValueError(
                "Unknown model/firmware identity: an observed firmware byte is required"
            )
        if not (cid or "").startswith("custom/") and any(
            number in m.get("modbusModelNumbers", []) for m in self.catalog["models"]
        ):
            raise ValueError(
                "Modbus firmware identity is outside the DYNAMIXEL packet transport; do not substitute its Protocol 2 identity"
            )
        candidates = self.candidates(number, t.get("protocol"))
        matches = [m for m in candidates if not cid or m["catalogId"] == cid]
        if len(matches) != 1:
            if len(candidates) > 1:
                raise ValueError(
                    "Ambiguous model number: confirm exact catalog identity; never guess connector or marketed variant"
                )
            raise ValueError(
                "Unknown identity/protocol or catalog mismatch; documentation lookup remains available"
            )
        m = matches[0]
        if fw not in m.get("customFirmwares", [fw]):
            raise ValueError("Firmware is outside the reviewed custom contract")
        return dict(
            m,
            observedFirmware=fw,
            protocol=t.get("protocol", 2 if 2 in m["protocols"] else 1),
            items=self.items[m["catalogId"]],
        )


def item_for(model, key):
    matches = [i for i in model["items"] if key in (i["key"], i["name"])]
    if len(matches) != 1:
        raise ValueError(
            "Unknown or ambiguous item name/key; inspect robotis_source with action=table and live=false first"
        )
    return matches[0]


def write_request(m, item, value):
    rule = item["write"]
    if item["access"] == "R":
        raise ValueError("Official Control Table item is read-only")
    if item["access"] not in ("RW", "R/RW"):
        raise ValueError("Official access semantics are unresolved")
    if rule["status"] != "resolved":
        raise ValueError(
            f"Unresolved item semantics: {rule.get('reason')}. Exact source: {item['source']['path']}:{item['source']['line']}"
        )
    if type(value) != int or abs(value) > 9007199254740991:
        raise ValueError(
            "Supply an exact integer in documented raw units; physical-unit conversion is not guessed"
        )
    if rule["kind"] == "id-transition" and not 0 <= value <= m["idMaximum"]:
        raise ValueError("Destination ID exceeds documented model-specific unicast bound")
    if rule["kind"] == "baud-transition" and value not in m["bauds"].values():
        raise ValueError("Baud register enum is not documented for this model")
    scalar(rule, item, value, m["observedFirmware"], m["protocol"])
    return list(
        value.to_bytes(item["width"], "little", signed=rule.get("encoding") == "twos-complement")
    )


def read_value(data, encoding):
    if not 1 <= len(data) <= 8:
        return {}

    def field(k, v):
        return {k: v} if len(data) <= 6 else {k + "Decimal": str(v)}

    result = field("rawUnsigned", int.from_bytes(data, "little"))
    if encoding in ("unsigned", "twos-complement"):
        result.update(
            field("value", int.from_bytes(data, "little", signed=encoding == "twos-complement"))
        )
    return result
