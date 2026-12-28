"""Cancellation is cooperative. The worker retains the bus until it closes."""

from contextvars import ContextVar
from threading import Event
from time import monotonic

current: ContextVar[tuple[Event, float] | None] = ContextVar("request", default=None)


def checkpoint():
    request = current.get()
    if request and (request[0].is_set() or monotonic() >= request[1]):
        raise TimeoutError("Operation interrupted; no blind retry")
