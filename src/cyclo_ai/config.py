import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

PACKAGE = Path(__file__).resolve().parent
REFERENCES = PACKAGE / "references"
if not REFERENCES.is_dir():
    REFERENCES = PACKAGE.parents[1] / "references"


class Policy(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Bus(Policy):
    port: str = Field(min_length=1)
    allowScan: bool = True
    allowConfigure: bool = True


class Target(Bus):
    id: int = Field(ge=0, le=253)
    model: int
    firmware: int
    baud: int
    protocol: int = Field(default=None, ge=1, le=2)
    catalogId: str = None
    peerIds: list[int] = Field(default=None, max_length=1)
    isolatedBus: bool = False
    addressingVerified: bool = False


class Config(Policy):
    allowPortDiscovery: bool = True
    buses: dict[str, Bus] = {}
    targets: dict[str, Target] = {}


def read_config(env):
    path = env.get("CYCLO_PRODUCTS_CONFIG")
    config = Config.model_validate(json.loads(Path(path).read_bytes()) if path else {})
    for t in config.targets.values():
        if any(not 0 <= i <= 253 for i in t.peerIds or []):
            raise ValueError("Invalid peer ID")
    return config.model_dump(exclude_none=True)


def hardware_enabled(env):
    return env.get("CYCLO_OFFLINE") != "1" and env.get("CYCLO_PRODUCTS_ENABLE_HARDWARE") != "0"


def confirm(args):
    if args.get("confirmed") is not True:
        raise ValueError(
            "Explicit per-operation user confirmation is required; no hardware access occurred"
        )
