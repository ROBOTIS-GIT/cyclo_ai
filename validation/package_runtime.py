"""Build a portable uv plugin or a Python-only offline install for this platform."""

import platform
import sys
from importlib.metadata import distributions
import argparse
import hashlib
import json
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from package_files import package_files
from validate_package import ROOT, check


def safe_name(name):
    path = PurePosixPath(name)
    if (
        not name
        or path.is_absolute()
        or "\\" in name
        or ":" in name
        or any(p in ("", ".", "..") for p in name.split("/"))
    ):
        raise ValueError(f"Unsafe archive path: {name}")
    return path


def bundle(root, stage):
    """Install only hash-locked binary wheels into a fresh staging directory."""
    vendor = stage / "vendor"
    requirements = stage / "runtime-requirements.txt"
    subprocess.run(
        [
            "uv",
            "export",
            "--locked",
            "--no-dev",
            "--no-emit-project",
            "--no-header",
            "--output-file",
            str(requirements),
        ],
        cwd=root,
        stdout=subprocess.DEVNULL,
        check=True,
    )
    subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--no-config",
            "--target",
            str(vendor),
            "--python",
            sys.executable,
            "--no-deps",
            "--only-binary",
            ":all:",
            "--require-hashes",
            "-r",
            str(requirements),
        ],
        cwd=root,
        check=True,
    )
    import shutil

    for name in ("bin", "Scripts"):
        if (vendor / name).is_dir():
            shutil.rmtree(vendor / name)
    packages = {d.name: d.version for d in distributions(path=[str(vendor)])}
    if not {"mcp", "pyserial", "pyyaml"} <= {k.lower() for k in packages}:
        raise ValueError("Missing runtime dependency")
    for name, variable in (
        ("mcp.json", "${PLUGIN_ROOT}"),
        (".claude-plugin/plugin.json", "${CLAUDE_PLUGIN_ROOT}"),
    ):
        path = stage / name
        data = json.loads(path.read_bytes())
        data["mcpServers"]["cyclo-mcp"].update(
            command="python" if sys.platform == "win32" else "python3",
            args=["-I", "-S", "-B", variable + "/scripts/run.py"],
        )
        path.write_bytes((json.dumps(data, indent=2) + "\n").encode())
    return dict(
        python=sys.implementation.cache_tag,
        system=sys.platform,
        machine=platform.machine().lower(),
        packages=dict(sorted(packages.items())),
    )


def verify_files(root):
    root = Path(root)
    expected = json.loads((root / "runtime-files.json").read_text(encoding="utf-8"))
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    if actual != set(expected) | {"runtime-files.json"}:
        raise ValueError("Runtime file inventory mismatch")
    for name, digest in expected.items():
        safe_name(name)
        path = root / name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Runtime file hash mismatch: {name}")


def extract_runtime(archive, destination):
    with zipfile.ZipFile(archive) as z:
        names = set()
        size = 0
        for entry in z.infolist():
            # Reject names that zipfile rewrote before we could validate them.
            if entry.orig_filename != entry.filename:
                raise ValueError("Runtime archive path changed during ZIP decoding")
            path = safe_name(entry.filename)
            size += entry.file_size
            if (
                path.parts[0] != "cyclo-ai"
                or len(path.parts) < 2
                or entry.filename in names
                or stat.S_ISLNK(entry.external_attr >> 16)
                or entry.file_size >= (32 if path.parts[1] == "vendor" else 5) * 1024 * 1024
                or size >= 256 * 1024 * 1024
                or len(names) >= 8192
            ):
                raise ValueError("Invalid runtime archive path, type, count or size")
            names.add(entry.filename)
        z.extractall(destination)
    root = Path(destination) / "cyclo-ai"
    verify_files(root)
    return root


def build(root=ROOT, output_dir=None, offline=False):
    root = Path(root).resolve()
    check(root)
    version = json.loads((root / "plugin.json").read_text(encoding="utf-8"))["version"]
    output_dir = Path(output_dir) if output_dir else root / "artifacts"
    suffix = (
        f"-{sys.platform}-{platform.machine().lower()}-{sys.implementation.cache_tag}"
        if offline
        else ""
    )
    out = output_dir / f"cyclo-ai-{version}-install{suffix}.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="cyclo runtime build ") as tmp:
        stage = Path(tmp) / "cyclo-ai"
        stage.mkdir()
        for name in package_files(root):
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((root / name).read_bytes())
        dependencies = (
            bundle(root, stage)
            if offline
            else {
                "manager": "uv",
                "lockSHA256": hashlib.sha256((root / "uv.lock").read_bytes()).hexdigest(),
            }
        )
        (stage / "runtime-dependencies.json").write_bytes(
            (json.dumps(dependencies, indent=2) + "\n").encode("utf-8")
        )
        files = sorted(p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file())
        hashes = {name: hashlib.sha256((stage / name).read_bytes()).hexdigest() for name in files}
        (stage / "runtime-files.json").write_bytes(
            (json.dumps(hashes, indent=2) + "\n").encode("utf-8")
        )
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for name in sorted(files + ["runtime-files.json"]):
                info = zipfile.ZipInfo("cyclo-ai/" + name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, (stage / name).read_bytes())
        with tempfile.TemporaryDirectory(prefix="cyclo runtime extract ") as extracted:
            extract_runtime(out, extracted)
        result = {
            "artifact": out.name,
            "bytes": out.stat().st_size,
            "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
            "files": len(files) + 1,
            "runtimeLibraries": dependencies,
            "requires": {"python": sys.implementation.cache_tag}
            if offline
            else {"python": ">=3.10", "uv": True},
        }
    (output_dir / f"runtime-package-result{suffix}.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in result.items() if k != "runtimeLibraries"}, indent=2))
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--offline-bundle", action="store_true")
    args = parser.parse_args()
    build(output_dir=args.output_dir, offline=args.offline_bundle)
