"""MCP stdio entry point. Only the SDK writes to stdout."""

import asyncio
import json
import logging
import sys
from threading import Event
from time import monotonic

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .dynamixel.bus import BusBusy
from .dynamixel.cancellation import checkpoint, current
from .tool_schema import SCHEMAS as SCHEMAS
from .tool_schema import TOOLS, validate


def worker(dispatch, name, args, stop, deadline):
    token = current.set((stop, deadline))
    try:
        checkpoint()
        return dispatch(name, args)
    finally:
        current.reset(token)


async def invoke(dispatch, name, args, timeout=None):
    try:
        args = validate(name, args)
    except ValueError as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=str(exc))], isError=True
        )
    stop = Event()
    if timeout is None:
        timeout = 30 if name == "robotis_source" else 120
        if name == "dynamixel_device" and args["action"] == "scan":
            timeout = 3605
    try:
        value = await asyncio.wait_for(
            asyncio.to_thread(worker, dispatch, name, args, stop, monotonic() + timeout), timeout
        )
        failed = (
            value.get("outcome") in ("failed", "uncertain", "not_written")
            or (
                name == "dynamixel_write"
                and (value.get("outcome") == "partial" or value.get("complete") is False)
            )
            or value.get("closureConfirmed") is False
            or value.get("busReservationReleased") is False
        )
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except Exception as exc:
        expired = isinstance(exc, (asyncio.TimeoutError, TimeoutError))
        text = str(exc) or "Request timed out. Confirm closure and re-identify before retrying."
        code = "BUS_BUSY" if isinstance(exc, BusBusy) else "OPERATION_FAILED"
        value = dict(
            outcome="failed",
            error=text,
            errorCode="TIMEOUT" if expired else code,
            requiresReidentification=expired or getattr(exc, "requires_reidentification", False),
        )
        if expired and name == "dynamixel_write" and not args["dryRun"]:
            value.update(outcome="uncertain", closureConfirmed=False, busReservationReleased=False)
        failed = True
    finally:
        stop.set()
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=text)], structuredContent=value, isError=failed
    )


def create_server(dispatch):
    async def list_tools(ctx, params):
        return TOOLS

    async def call_tool(ctx, params):
        return await invoke(dispatch, params.name, params.arguments or {})

    return Server("cyclo-mcp", version="0.2.3", on_list_tools=list_tools, on_call_tool=call_tool)


async def serve(dispatch):
    server = create_server(dispatch)
    async with stdio_server() as (incoming, outgoing):
        await server.run(incoming, outgoing, server.create_initialization_options())


def main():
    from .tools import Tools

    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    asyncio.run(serve(Tools().call))


if __name__ == "__main__":
    main()
