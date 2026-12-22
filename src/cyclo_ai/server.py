"""MCP stdio entry point. Only the SDK writes to stdout."""

import asyncio
import json
import logging
import sys
from threading import Event
from time import monotonic

from jsonschema import Draft202012Validator
from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .config import PACKAGE
from .dynamixel.bus import BusBusy
from .dynamixel.cancellation import checkpoint, current

TOOLS = types.ListToolsResult.model_validate_json((PACKAGE / "tools.json").read_bytes())
SCHEMAS = {t.name: Draft202012Validator(t.input_schema) for t in TOOLS.tools}


def normalize(schema, value):
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        return {
            k: normalize(s, value.get(k, s.get("default")))
            for k, s in properties.items()
            if k in value or "default" in s
        }
    if isinstance(value, list):
        return [normalize(schema["items"], v) for v in value]
    if type(value) is float and value.is_integer():
        return int(value)
    return value


def validation_message(error):
    """Keep the original tool client's paths, numeric types and bounds in errors."""
    rule = error.validator
    schema = error.schema
    path = list(error.path)
    actual = {
        str: "string",
        int: "number",
        float: "number",
        list: "array",
        dict: "object",
        bool: "boolean",
    }.get(type(error.instance), "null")
    if rule == "required":
        key = error.message.split("'")[1]
        path.append(key)
        schema = schema["properties"][key]
        actual = "undefined"
    if "enum" in schema:
        message = "Invalid option: expected one of " + "|".join(map(json.dumps, schema["enum"]))
    elif "anyOf" in schema:
        message = "Invalid input"
    elif rule in ("required", "type"):
        expected = schema["type"]
        if expected == "integer":
            expected = "int" if actual == "number" else "number"
        message = f"Invalid input: expected {expected}, received {actual}"
    elif rule == "additionalProperties":
        keys = [
            json.dumps(k, ensure_ascii=False)
            for k in error.instance
            if k not in schema["properties"]
        ]
        message = ("Unrecognized key: " if len(keys) == 1 else "Unrecognized keys: ") + ", ".join(
            keys
        )
    elif rule in ("minimum", "maximum", "minItems", "maxItems", "minLength", "maxLength"):
        limit = error.validator_value
        label, op = ("small", ">=") if rule.startswith("min") else ("big", "<=")
        numeric = "int" if abs(limit) == 9007199254740991 else "number"
        kind, suffix = {
            "array": ("array to have", " items"),
            "string": ("string to have", " characters"),
        }.get(actual, (numeric + " to be", ""))
        message = f"Too {label}: expected {kind} {op}{limit}{suffix}"
    else:
        message = error.message
    return (".".join(map(str, path)) + ": " if path else "") + message


def validate(name, args):
    if name not in SCHEMAS:
        raise ValueError(f"Unknown tool: {name}")
    validator = SCHEMAS[name]
    if name in {"robotis_source", "dynamixel_device"}:
        error = next(validator.iter_errors(args), None)
        if not error:
            if name == "robotis_source":
                return args
            # Apply only defaults that belong to this action.
            action = args["action"]
            fields = next(
                branch["properties"]
                for branch in validator.schema["oneOf"]
                if branch["properties"]["action"]["const"] == action
            )
            return {k: v for k, v in normalize(validator.schema, args).items() if k in fields}
        errors = [
            "Check required fields and options for the selected action"
            if error.validator == "oneOf"
            else validation_message(error)
        ]
    else:
        errors = list(dict.fromkeys(validation_message(e) for e in validator.iter_errors(args)))
    if errors:
        raise ValueError(
            f"Input validation error: Invalid arguments for tool {name}: " + ", ".join(errors)
        )
    return normalize(validator.schema, args)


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
        if (
            expired
            and name in {"dynamixel_write", "dynamixel_write_many", "dynamixel_swap_ids"}
            and not args["dryRun"]
        ):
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
