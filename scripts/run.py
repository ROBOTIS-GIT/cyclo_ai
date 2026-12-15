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
    if (
        runtime["python"] != sys.implementation.cache_tag
        or runtime["system"] != sys.platform
        or runtime["machine"] != platform.machine().lower()
    ):
        raise SystemExit(
            "This offline ZIP needs a matching Python version and platform. Check runtime-dependencies.json."
        )
    sys.path.insert(0, str(vendor))


def doctor():
    import mcp, serial, yaml
    from cyclo_ai.dynamixel.sdk import sdk
    from cyclo_ai.server import TOOLS
    from cyclo_ai.tools import Tools

    if vendor.is_dir():
        for module in (mcp, serial, yaml):
            if not Path(module.__file__).resolve().is_relative_to(vendor):
                raise RuntimeError("Dependency loaded outside the offline package")
    tools = Tools()
    assert sdk().PacketHandler(2) and len(TOOLS.tools) == 18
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
