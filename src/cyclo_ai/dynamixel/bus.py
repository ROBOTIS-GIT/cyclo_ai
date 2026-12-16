"""Cooperative cross-process leases. Only the worker which owns a port releases it."""

import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from .cancellation import checkpoint
from .sdk import TransportClosureError


def windows_port(port):
    match = re.fullmatch(r"(?:\\\\\.\\)?COM([1-9][0-9]*)", port, re.I)
    if not match:
        raise ValueError("Use an explicit Windows COM port, such as COM3")
    return "COM" + match[1]


def fingerprint(path):
    info = Path(path).stat()
    if not stat.S_ISCHR(info.st_mode):
        raise ValueError("Selected port is not a serial character device")
    return info.st_dev, info.st_ino, info.st_ctime_ns, info.st_rdev


def port_binding(port):
    canonical = port
    pinned = None
    if port.startswith(("tcp://", "udp://")):
        u = urlsplit(port)
        if (
            not u.hostname
            or not u.port
            or u.username is not None
            or u.password is not None
            or u.path not in ("", "/")
            or u.query
            or u.fragment
        ):
            raise ValueError("Invalid explicit bridge endpoint")
        key = "bridge:" + ("[" + u.hostname + "]" if ":" in u.hostname else u.hostname)
    elif os.name == "nt":
        canonical = windows_port(port)
        key = "serial:" + canonical
    else:
        canonical = str(Path(port).resolve(strict=True))
        pinned = fingerprint(canonical)
        key = "device:" + str(pinned[-1])
    return canonical, pinned, key


class Lease:
    def __init__(self, port):
        self.original = port
        self.port, self.pinned, self.key = port_binding(port)
        keys = [self.key]
        if self.pinned:
            keys.append("path:" + self.port)
        uid = os.getuid() if hasattr(os, "getuid") else "user"
        directory = Path(tempfile.gettempdir()) / f"cyclo-products-{uid}"
        directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or os.name != "nt"
            and (info.st_mode & 0o077 or info.st_uid != uid)
        ):
            raise PermissionError("Unsafe bus reservation directory")
        self.held = []
        try:
            for key in sorted(keys):
                path = directory / (hashlib.sha256(key.encode()).hexdigest() + ".lock")
                token = str(uuid4())
                try:
                    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                except FileExistsError:
                    raise RuntimeError(
                        "Bus is reserved; confirm owner/transport closure before operator cleanup"
                    ) from None
                with os.fdopen(fd, "w") as f:
                    self.held.append((path, os.fstat(fd), token))
                    json.dump(dict(key=key, pid=os.getpid(), token=token), f)
            self.verify()
        except BaseException:
            self.release()
            raise

    def verify(self):
        if self.pinned:
            if str(Path(self.original).resolve(strict=True)) != self.port:
                raise RuntimeError("Serial alias binding changed")
            if fingerprint(self.port) != self.pinned:
                raise RuntimeError("Physical serial binding changed")

    def release(self):
        ok = True
        while self.held:
            path, expected, token = self.held.pop()
            try:
                if (
                    not os.path.samestat(expected, path.lstat())
                    or json.loads(path.read_bytes()).get("token") != token
                ):
                    ok = False
                    continue
                path.unlink()
            except (OSError, ValueError, AttributeError):
                ok = False
        return ok


class Link:
    """At most one open connection per operation, including rate changes."""

    def __init__(self, connect, *, before_write=None):
        self.connect = connect
        self.before_write = before_write
        self.active = None
        self.uncertain = False

    def open(self, baud, protocol, timeout=100):
        self.close()
        checkpoint()
        if self.uncertain:
            raise TransportClosureError("Transport closure unconfirmed")
        try:
            self.active = self.connect(baud, timeout, protocol)
        except TransportClosureError:
            self.uncertain = True
            raise
        return self.active

    def close(self):
        if self.active is not None:
            old, self.active = self.active, None
            try:
                old.close()
            except Exception as exc:
                self.uncertain = True
                raise TransportClosureError(
                    "Transport closure unconfirmed; do not reconnect or retry"
                ) from exc

    def finish(self, result, attempted=False, read=False):
        try:
            self.close()
        except TransportClosureError as exc:
            result.update(
                error=str(exc),
                outcome="failed" if read else "uncertain" if attempted else "not_written",
            )
        result["closureConfirmed"] = not self.uncertain and result.get("closureConfirmed", True)
        return result
