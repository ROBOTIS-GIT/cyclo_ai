import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from cyclo_ai.server import invoke

BASE = Path(__file__).parent / "baseline"
JOURNEY = json.loads((BASE / "journey.json").read_bytes())


def test_stdio():
    messages = [
        (
            "initialize",
            dict(
                protocolVersion="2025-11-25",
                capabilities={},
                clientInfo=dict(name="test", version="1"),
            ),
        ),
        ("notifications/initialized", {}),
        ("tools/list", {}),
        ("tools/call", {"name": "robotis_source", "arguments": {"query": "XM430", "live": False}}),
        ("tools/call", {"name": "dynamixel_device", "arguments": {"action": "targets"}}),
    ]
    lines = "".join(
        json.dumps(dict(jsonrpc="2.0", method=name, params=params, **({} if i == 1 else {"id": i})))
        + "\n"
        for i, (name, params) in enumerate(messages)
    )
    p = subprocess.Popen(
        [sys.executable, "-m", "cyclo_ai.server"],
        stdin=-1,
        stdout=-1,
        text=True,
        env={**os.environ, "CYCLO_OFFLINE": "1"},
    )
    results = {}
    with p:
        for line in lines.splitlines():
            print(line, file=p.stdin, flush=True)
            if "id" in json.loads(line):
                response = json.loads(p.stdout.readline())
                results[response["id"]] = response["result"]
        p.stdin.close()
        assert p.wait(timeout=10) == 0
    assert results[0]["serverInfo"]["name"] == "cyclo-mcp"
    assert results[2] == json.loads((BASE / "tools.json").read_bytes())
    assert results[3]["isError"]
    assert results[3]["content"][0]["text"] == "Unknown tool: robotis_source"
    assert results[4]["structuredContent"]["targets"] == []


def test_schema_errors():
    bad = [row for row in JOURNEY if row[2]["content"][0]["text"].startswith("Input validation")]
    assert len(bad) == 2
    for name, args, expected in bad:
        result = asyncio.run(invoke(None, name, args))
        assert result.is_error
        assert result.content[0].text == expected["content"][0]["text"]


def test_device_journey():
    from device import Device, MockLease

    from cyclo_ai.tools import Tools

    tools = Tools({"CYCLO_OFFLINE": "1"})
    for n, (name, args, expected) in enumerate(JOURNEY):
        if args.get("port") == "/MOCK-ONLY":
            d = Device(tools.reg, tools.reg.candidates(1200)[0])
            tools = Tools({}, connect=d.connect, lease=MockLease)
        response = asyncio.run(invoke(tools.call, name, args))
        assert response.is_error == expected.get("isError", False), (n, response)
        actual = response.structured_content
        assert actual == expected.get("structuredContent"), n
        if response.is_error:
            assert response.content[0].text == expected["content"][0]["text"]
        else:
            assert json.loads(response.content[0].text) == actual


def test_offline_responses(tmp_path):
    """Compare canonical JSON or exact validation text from the original stdio server."""
    import hashlib

    from cyclo_ai.tools import Tools

    baseline = json.loads((BASE / "offline.json").read_bytes())
    path = tmp_path / "policy.json"
    path.write_text(json.dumps(baseline["policy"]))
    tools = Tools(
        {
            "CYCLO_OFFLINE": "1",
            "CYCLO_PRODUCTS_CONFIG": str(path),
        }
    )
    for name, args, failed, digest in baseline["cases"]:
        response = asyncio.run(invoke(tools.call, name, args))
        assert response.is_error == failed
        value = (
            response.structured_content
            if response.structured_content is not None
            else response.content[0].text
        )
        data = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        assert hashlib.sha256(data.encode()).hexdigest() == digest, (name, args, value)


def test_mcp_cancel_notification():
    from contextlib import suppress
    from threading import Event

    from mcp import ClientSession
    from mcp.shared.memory import create_client_server_memory_streams

    from cyclo_ai.dynamixel.cancellation import current
    from cyclo_ai.server import create_server

    started, stopped = Event(), Event()

    after_cancel = {"targets": [], "persistence": "session only"}

    def dispatch(name, args):
        if name == "dynamixel_read":
            started.set()
            if current.get()[0].wait(3):
                stopped.set()
        return after_cancel

    async def run():
        app = create_server(dispatch)
        async with create_client_server_memory_streams() as (client, server):
            task = asyncio.create_task(app.run(*server, app.create_initialization_options()))
            try:
                async with ClientSession(*client, read_timeout_seconds=5) as session:
                    await session.initialize()
                    pending = asyncio.create_task(
                        session.call_tool("dynamixel_read", {"ids": [1], "items": ["LED"]})
                    )
                    assert await asyncio.to_thread(started.wait, 2)
                    pending.cancel()
                    with suppress(asyncio.CancelledError):
                        await pending
                    assert await asyncio.to_thread(stopped.wait, 2)
                    result = await session.call_tool("dynamixel_device", {"action": "targets"})
                    assert result.structured_content == after_cancel
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    asyncio.run(run())


def test_read_schema_in_stdio_contract():
    from cyclo_ai.server import SCHEMAS, validate

    schema = SCHEMAS["dynamixel_read"]
    schema.check_schema(schema.schema)
    for args in (
        {"items": ["Present Position", "Present Velocity"]},
        {"targets": ["motor1"], "items": ["LED"]},
        {"ids": [1, 2], "items": ["Present Current"]},
        {"bus": "arm", "address": 132, "length": 4},
        {"port": "COM7", "baud": 57600, "protocol": 2, "ids": [1], "address": 0, "length": 2},
        {"targets": ["motor1", "motor2"], "address": 0, "length": 1, "synchronized": True},
    ):
        normalized = validate("dynamixel_read", args)
        assert normalized == {**args, "dryRun": True, "confirmed": False}
        assert validate("dynamixel_read", normalized) == normalized


def test_invalid_read_requests_never_dispatch():
    def forbidden(*_):
        raise AssertionError("Invalid request reached the device layer")

    named = {"items": ["LED"]}
    for args in (
        {},
        {"target": "a", "item": "LED"},
        {"items": "LED"},
        {"items": []},
        {"items": ["LED", "LED"]},
        {"items": [" "]},
        {"items": [f"x{i}" for i in range(129)]},
        {**named, "targets": []},
        {**named, "targets": ["a", "a"]},
        {**named, "ids": [1, 1]},
        {**named, "ids": [True]},
        {**named, "ids": [254]},
        {**named, "port": "COM7", "bus": "arm"},
        {**named, "address": 65},
        {**named, "address": 65, "length": 1},
        {**named, "synchronized": True},
        {"address": 65},
        {"length": 1},
        {"address": 0, "length": 1025},
        {"address": 0, "length": 0},
        {"address": -1, "length": 1},
        *(
            {**named, "targets": ["motor1"], field: value}
            for field, value in (
                ("port", "COM4"),
                ("ids", [1]),
                ("bus", "arm"),
                ("baud", 57600),
                ("protocol", 2),
            )
        ),
    ):
        response = asyncio.run(invoke(forbidden, "dynamixel_read", args))
        assert response.is_error and response.structured_content is None, args
        assert "Input validation error" in response.content[0].text
    for name in ("dynamixel_read_raw", "dynamixel_read_many"):
        response = asyncio.run(invoke(forbidden, name, {}))
        assert response.is_error and "Unknown tool" in response.content[0].text


def test_write_contract():
    import pytest

    from cyclo_ai.server import validate

    args = {"ids": [2.0, 1.0], "items": {"LED": [1.0, 0.0]}}
    normalized = validate("dynamixel_write", args)
    assert normalized == {**args, "dryRun": True, "confirmed": False}
    assert all(type(v) is int for v in normalized["items"]["LED"])
    for name in ("dynamixel_write_many", "dynamixel_swap_ids"):
        with pytest.raises(ValueError, match="Unknown tool"):
            validate(name, args)
    swap = {"targets": ["motor1", "motor2"], "temporaryId": 3}
    for bad in (
        {"target": "motor1", "item": "LED", "value": 1},
        dict(args, action="write"),
        dict(args, all=True),
        dict(args, port="COM1", bus="bus"),
        dict(args, targets=["motor1"]),
        dict(args, address=65),
        dict(args, items={"LED": True}),
        dict(args, timeoutMs=60001),
        dict(args, swapIds=swap),
        {"swapIds": swap, "port": "COM1"},
        {"swapIds": dict(swap, ids=[1, 2])},
        {"swapIds": dict(swap, targets=["motor1", "motor1"])},
    ):
        with pytest.raises(ValueError, match="Input validation error"):
            validate("dynamixel_write", bad)
