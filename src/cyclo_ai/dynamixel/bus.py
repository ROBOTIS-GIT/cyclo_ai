"""Cooperative cross-process leases. Only the worker which owns a port releases it."""

import errno
import hashlib
import os
import re
import stat
import tempfile
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit

from .cancellation import checkpoint
from .sdk import TransportClosureError

BUS_WAIT_SECONDS = 2.0


class BusBusy(RuntimeError):
    """The bus is still reserved. This request did not open the transport."""


def wait_for_bus(deadline):
    checkpoint()
    remaining = deadline - monotonic()
    if remaining > 0:
        sleep(min(0.025, remaining))
        checkpoint()
    if monotonic() >= deadline:
        raise BusBusy("Bus is reserved by another operation. No device I/O occurred.")


def lock_file(fd):
    if os.name == "nt":
        import ctypes
        import msvcrt

        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            # Some runtimes report errno 0 for ERROR_LOCK_VIOLATION.
            if exc.errno == 0 and ctypes.GetLastError() == 33:
                raise BlockingIOError(errno.EAGAIN, "File locked") from exc
            raise
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def check_owner(info):
    if os.name == "nt":
        if info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise PermissionError("Unsafe bus reservation path")
    elif info.st_mode & 0o077 or info.st_uid != os.getuid():
        raise PermissionError("Unsafe bus reservation permissions")


def verify_file(path, fd):
    info = path.lstat()
    check_owner(info)
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or not os.path.samestat(info, os.fstat(fd))
    ):
        raise PermissionError("Unsafe bus reservation file")


def reserve(path, deadline):
    # Keep the inode stable. Unlinking it could give a new owner a different lock
    # while a waiter still holds an open descriptor for the old inode.
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags, 0o600)
    try:
        verify_file(path, fd)
        while True:
            checkpoint()
            try:
                lock_file(fd)
                return fd
            except OSError as exc:
                if exc.errno not in (errno.EAGAIN, errno.EACCES):
                    raise
                wait_for_bus(deadline)
    except BaseException:
        os.close(fd)
        raise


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
    def __init__(self, port, *, timeout=None):
        self.deadline = monotonic() + (BUS_WAIT_SECONDS if timeout is None else timeout)
        self.original = port
        self.port, self.pinned, self.key = port_binding(port)
        keys = [self.key]
        if self.pinned:
            keys.append("path:" + self.port)
        uid = os.getuid() if hasattr(os, "getuid") else "user"
        directory = Path(tempfile.gettempdir()) / f"cyclo-products-{uid}"
        directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        check_owner(info)
        if not stat.S_ISDIR(info.st_mode):
            raise PermissionError("Unsafe bus reservation directory")
        # Raw descriptors have no Python finalizer. If transport closure fails,
        # only process exit releases the locks, even after garbage collection.
        self.held = []
        try:
            for key in sorted(keys):
                path = directory / (hashlib.sha256(key.encode()).hexdigest() + ".lease")
                self.held.append((path, reserve(path, self.deadline)))
            checkpoint()
            self.verify()
        except BaseException:
            self.release()
            raise

    def verify(self):
        for path, fd in self.held:
            verify_file(path, fd)
        if self.pinned:
            if str(Path(self.original).resolve(strict=True)) != self.port:
                raise RuntimeError("Serial alias binding changed")
            if fingerprint(self.port) != self.pinned:
                raise RuntimeError("Physical serial binding changed")

    def release(self):
        ok = True
        while self.held:
            path, fd = self.held.pop()
            try:
                try:
                    verify_file(path, fd)
                finally:
                    os.close(fd)
            except OSError:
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
