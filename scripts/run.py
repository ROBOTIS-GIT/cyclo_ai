"""Launch from a plugin directory or its host cache, independent of cwd."""

import json
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
vendor = ROOT / "vendor"
if vendor.is_dir():
    runtime = json.loads((ROOT / "runtime-dependencies.json").read_bytes())
    machine = platform.machine().lower()
    if sys.platform == "win32" and not machine:
        # Python 3.10 can report an empty machine when a host omits PROCESSOR_*.
        import sysconfig

        tag = sysconfig.get_platform()
        machine = "x86" if tag == "win32" else tag.removeprefix("win-")
    if (
        runtime["python"] != sys.implementation.cache_tag
        or runtime["system"] != sys.platform
        or runtime["machine"] != machine
    ):
        raise SystemExit(
            "This offline ZIP needs a matching Python version and platform. Check runtime-dependencies.json."
        )
    sys.path.insert(0, str(vendor))
    if sys.platform == "win32":
        # The offline launcher uses -S. Process the bundled pywin32.pth so
        # the MCP SDK can find pywintypes and its DLLs without a global install.
        import site

        site.addsitedir(str(vendor))


def doctor():
    import mcp, serial, yaml
    from cyclo_ai.dynamixel.sdk import sdk
    from cyclo_ai.server import TOOLS
    from cyclo_ai.tools import Tools

    if vendor.is_dir():
        modules = [mcp, serial, yaml]
        if sys.platform == "win32":
            import pywintypes

            modules.append(pywintypes)
        for module in modules:
            if not Path(module.__file__).resolve().is_relative_to(vendor):
                raise RuntimeError("Dependency loaded outside the offline package")
    tools = Tools()
    assert sdk().PacketHandler(2)
    assert sorted(tool.name for tool in TOOLS.tools) == [
        "dynamixel_device",
        "dynamixel_read",
        "dynamixel_write",
    ]
    print(
        f"cyclo-mcp ready. {len(tools.reg.models)} models and {len(TOOLS.tools)} tools. No device access.",
        file=sys.stderr,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--doctor"]:
        doctor()
    else:
        from cyclo_ai.server import main

        main()
