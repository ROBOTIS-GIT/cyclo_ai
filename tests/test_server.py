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
        ("tools/call", dict(name="dynamixel_targets", arguments={})),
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
    assert results[3]["structuredContent"]["targets"] == []


def test_schema_errors():
    for name, args, expected in JOURNEY[9:11]:
        result = asyncio.run(invoke(None, name, args))
        assert result.is_error
        assert result.content[0].text == expected["content"][0]["text"]


def test_node_baseline(tmp_path):
    scan = {}
    from device import Device, MockLease

    from cyclo_ai.tools import Tools

    tools = Tools({"CYCLO_OFFLINE": "1", "CYCLO_SOURCE_CACHE": str(tmp_path)})
    for n, (name, args, expected) in enumerate(JOURNEY):
        if n == 11:
            d = Device(tools.reg, tools.reg.candidates(1200)[0])
            tools = Tools({}, connect=d.connect, lease=MockLease)
        if n == 12:
            args = dict(
                args, scanId=scan["scanId"], candidateId=scan["candidates"][0]["candidateId"]
            )
        response = asyncio.run(invoke(tools.call, name, args))
        assert response.is_error == expected.get("isError", False), (n, response)
        actual = response.structured_content
        if n == 11:
            scan = actual
            for k in ("expiresAt", "scanId"):
                expected["structuredContent"][k] = actual[k]
            expected["structuredContent"]["candidates"][0]["candidateId"] = actual["candidates"][0][
                "candidateId"
            ]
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
            "CYCLO_SOURCE_CACHE": str(tmp_path),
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

    after_cancel = {
        "action": "models",
        "origin": "local",
        "outcome": "completed",
        "live": False,
        "sources": [],
    }

    def dispatch(name, args):
        if name == "dynamixel_targets":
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
                    pending = asyncio.create_task(session.call_tool("dynamixel_targets", {}))
                    assert await asyncio.to_thread(started.wait, 2)
                    pending.cancel()
                    with suppress(asyncio.CancelledError):
                        await pending
                    assert await asyncio.to_thread(stopped.wait, 2)
                    result = await session.call_tool(
                        "robotis_source", {"action": "models", "live": False}
                    )
                    assert result.structured_content == after_cancel
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    asyncio.run(run())
