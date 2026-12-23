"""Exercise the two host declarations with an isolated MCP client."""

import argparse
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters, stdio_client
from package_runtime import extract_runtime, verify_files

ROOT = Path(__file__).resolve().parents[1]


async def smoke(root, cwd, env):
    for manifest, var in (
        ("mcp.json", "${PLUGIN_ROOT}"),
        (".claude-plugin/plugin.json", "${CLAUDE_PLUGIN_ROOT}"),
    ):
        server = json.loads((root / manifest).read_bytes())["mcpServers"]["cyclo-mcp"]
        command = server["command"]
        args = [a.replace(var, str(root)) for a in server["args"]]
        if (root / "vendor").is_dir():
            assert command == ("python" if os.name == "nt" else "python3")
            assert "-I" in args and "-S" in args
        else:
            assert command == "uv"
        subprocess.run([command, *args, "--doctor"], env=env, cwd=cwd, check=True, timeout=60)
        async with stdio_client(
            StdioServerParameters(command=command, args=args, cwd=cwd, env=env)
        ) as streams:
            async with ClientSession(*streams, read_timeout_seconds=30) as client:
                hello = await client.initialize()
                assert hello.server_info.name == "cyclo-mcp"
                actual = await client.list_tools()
                expected = json.loads((root / "tests/baseline/tools.json").read_bytes())
                assert (
                    actual.model_dump(by_alias=True, exclude_none=True, exclude_unset=True)
                    == expected
                )
                targets = await client.call_tool("dynamixel_device", {"action": "targets"})
                assert targets.structured_content["targets"] == []
                ports = await client.call_tool(
                    "dynamixel_device", {"action": "ports", "confirmed": True}
                )
                assert ports.is_error
                preview = await client.call_tool("dynamixel_device", {"action": "scan"})
                assert preview.structured_content["executed"] is False
                read = await client.call_tool(
                    "dynamixel_read", {"items": ["Present Position", "Present Temperature"]}
                )
                assert not read.is_error and read.structured_content["executed"] is False
                raw = await client.call_tool(
                    "dynamixel_read", {"ids": [1], "address": 132, "length": 4}
                )
                assert not raw.is_error and raw.structured_content["executed"] is False
                write = await client.call_tool(
                    "dynamixel_write", {"ids": [1, 2], "items": {"LED": [1, 0]}}
                )
                assert not write.is_error and write.structured_content["executed"] is False
                sources = await client.call_tool(
                    "robotis_source", {"query": "XM430", "live": False}
                )
                assert sources.is_error and sources.structured_content["errorCode"] == "CACHE_MISS"
                print(f"{manifest} passed")


def verify(archive, result_dir=None):
    archive = Path(archive).resolve()
    with tempfile.TemporaryDirectory(prefix="cyclo installed cache with spaces ") as tmp:
        if archive.is_dir():
            root = Path(tmp) / "cyclo-ai"
            shutil.copytree(archive, root, ignore=shutil.ignore_patterns(".git"))
            verify_files(root)
        else:
            root = extract_runtime(archive, tmp)
        env = {
            k.upper(): v
            for k, v in os.environ.items()
            if k.upper()
            in {
                "PATH",
                "HOME",
                "SYSTEMROOT",
                "WINDIR",
                "TEMP",
                "TMP",
                "LOCALAPPDATA",
                "USERPROFILE",
                "UV_CACHE_DIR",
                "UV_OFFLINE",
                "APPDATA",
            }
        }
        env.update(
            CYCLO_OFFLINE="1",
            CYCLO_SOURCE_CACHE=str(Path(tmp) / "empty-source-cache"),
            PYTHONDONTWRITEBYTECODE="1",
            UV_PROJECT_ENVIRONMENT=str(Path(tmp) / "isolated"),
            UV_PYTHON=sys.executable,
        )
        if (root / "vendor").is_dir():
            env["PATH"] = str(Path(sys.executable).parent)
        asyncio.run(smoke(root, tmp, env))
        verify_files(root)
        evidence = dict(
            artifact=archive.name,
            sha256=hashlib.sha256(
                (archive / "runtime-files.json").read_bytes()
                if archive.is_dir()
                else archive.read_bytes()
            ).hexdigest(),
            offlineBundle=(root / "vendor").is_dir(),
            status="passed",
        )
    out = (Path(result_dir) if result_dir else ROOT / "artifacts") / "runtime-test-results.json"
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--result-dir", type=Path)
    args = parser.parse_args()
    verify(args.archive, args.result_dir)
