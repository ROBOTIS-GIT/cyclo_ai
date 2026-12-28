"""Byte-addressed mock with mutable endpoints and no OS serial access."""

from cyclo_ai.dynamixel.sdk import CommunicationError


class Device:
    def __init__(self, reg, model, baud=57600, protocol=None, ids=None):
        self.model = model
        self.rows = {i["name"]: i for i in reg.items[model["catalogId"]]}
        self.target = dict(
            port="/MOCK-ONLY",
            id=1,
            baud=baud,
            model=model["modelNumbers"][0],
            firmware=52,
            catalogId=model["catalogId"],
            protocol=protocol or (2 if 2 in model["protocols"] else 1),
            peerIds=[2] if model["dualAxis"] else [],
            addressingVerified=True,
            allowConfigure=True,
            allowScan=True,
        )
        self.writes = []
        self.memory = {}
        self.aliases = {
            i["address"]: "Indirect Address " + n[14:]
            for n, i in self.rows.items()
            if n.startswith("Indirect Data ")
        }
        self.pending = False
        self.fail_close = False
        self.ack_lost = False
        self.disconnect = False
        self.broadcasts = []
        self.opens = 0
        self.closes = 0
        self.rate = baud
        self.protocol = self.target["protocol"]
        for i in ids or [1, *self.target["peerIds"]]:
            self.memory[i] = bytearray(65536)
            for k, v in {
                "Model Number": self.target["model"],
                "Firmware Version": 52,
                "ID": i,
                "Baud Rate": model["bauds"][str(baud)],
                "Protocol Type": self.protocol,
                "Operating Mode": 3,
                "Control Mode": 2,
                "Status Return Level": 2,
                "Secondary(Shadow) ID": 255,
                "Secondary ID": 255,
                "Current Limit": 100,
                "Torque Limit": 100,
                "Velocity Limit": 1000,
                "Acceleration Limit": 1000,
                "PWM Limit": 1000,
                "Max Position Limit": 4095,
                "CCW Angle Limit": 1023,
            }.items():
                self.set(k, v, i)
            for key in self.aliases.values():
                self.set(key, self.rows.get("LED", self.rows["Torque Enable"])["address"], i)

    def set(self, k, v, i=1):
        if k in self.rows:
            row = self.rows[k]
            a, w = row["address"], row["width"]
            self.memory[i][a : a + w] = v.to_bytes(w, "little", signed=v < 0)

    def get(self, k, i=1):
        row = self.rows[k]
        a, w = row["address"], row["width"]
        return int.from_bytes(self.memory[i][a : a + w], "little")

    def connect(self, port, baud, timeout, protocol):
        self.opens += 1
        self.wire = (baud, protocol)
        return self

    def close(self):
        self.closes += 1
        if self.fail_close:
            raise OSError("close failed")

    def broadcast_ping(self, deadline):
        self.broadcasts.append(self.wire)
        assert self.wire[1] == 2
        if self.wire != (self.rate, self.protocol):
            return {}
        return {i: [self.target["model"], self.target["firmware"]] for i in self.memory}

    def ping(self, i):
        if (
            i not in self.memory
            or self.wire != (self.rate, self.protocol)
            or self.disconnect
            and self.writes
        ):
            return None
        return (
            dict(id=i, modelNumber=self.target["model"], firmwareVersion=self.target["firmware"])
            if self.protocol == 2
            else dict(id=i, present=True)
        )

    def physical(self, i, a):
        for _ in range(8):
            if a not in self.aliases:
                return a
            a = self.get(self.aliases[a], i)
        raise ValueError("Indirect cycle")

    def read(self, i, a, size):
        if "Status Return Level" in self.rows and self.get("Status Return Level", i) == 0:
            raise CommunicationError("READ reply suppressed", -3001)
        return [self.memory[i][self.physical(i, a + n)] for n in range(size)]

    def sync_read(self, ids, address, size):
        return [dict(id=i, bytes=self.read(i, address, size)) for i in ids]

    def bind(self, b):
        self.binding = b

    def can_baud(self, baud):
        return True

    def write(self, i, a, data, expect_status=True):
        self.write_attempted = True
        self.writes.append((i, a, data, expect_status))
        for n, v in enumerate(data):
            self.memory[i][self.physical(i, a + n)] = v
        if "Hybrid Save" in self.rows and self.get("Hybrid Save", i) == 1 and not self.pending:
            self.set("Hybrid Save", 2, i)
        if "Protocol Type" in self.rows and self.get("Protocol Type", i) in (1, 2):
            self.protocol = self.get("Protocol Type", i)
        if self.model["dualAxis"]:
            for other in self.memory:
                self.set("Baud Rate", self.get("Baud Rate", i), other)
        self.rate = next(
            int(rate) for rate, v in self.model["bauds"].items() if v == self.get("Baud Rate", i)
        )
        dest = self.get("ID", i)
        if dest != i:
            self.memory[dest] = self.memory.pop(i)
        if self.ack_lost:
            raise CommunicationError("packet timeout", -3001)


class MockLease:
    def __init__(self, port):
        self.port = port

    def verify(self):
        pass

    def release(self):
        return True
