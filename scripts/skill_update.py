"""Prepare a pinned upstream review and stage only the approved kinds of changes."""

import argparse
import base64
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.parse import quote

import check_skill_sources as checker

ROOT = checker.ROOT
INVENTORY = "references/skill-sources.json"
ARTIFACTS = "artifacts"
MAX_EVIDENCE_BYTES = 2_000_000
RADIO_MODE_FILES = {
    "sdcard/RADIO/k1-modes.txt",
    "sdcard/SCRIPTS/TELEMETRY/ROBOT.lua",
    "sdcard/SCRIPTS/TOOLS/MODE.lua",
    "tests/mode-table.lua",
}
LFS_POINTER = re.compile(
    r"^[+ -](?:version https://git-lfs\.github\.com/spec/v1|oid sha256:[0-9a-f]{64})\r?$",
    re.MULTILINE,
)
ASSET_TYPES = {
    ext: kind
    for kind, extensions in {
        "image": (".png", ".jpg", ".jpeg", ".webp"),
        "model": (".onnx", ".pt", ".pth"),
        "geometry": (".usd", ".usdc", ".usdz", ".stl", ".mesh", ".glb"),
    }.items()
    for ext in extensions
}


def asset_kind(path):
    return ASSET_TYPES.get(PurePosixPath(path).suffix.lower())


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def changes(report, manifest, repository):
    """Recompute scope from the trusted checkout on every runner."""
    checker.validate(manifest)
    if report["live"] is not True or report["baselineDate"] != manifest["checkedOn"]:
        raise ValueError("Expected a live check against this inventory")
    updates = []
    for source, result in zip(manifest["sources"], report["sources"], strict=True):
        if any(result[key] != value for key, value in source.items()):
            raise ValueError("Report does not match the inventory")
        head = result["headCommit"]
        status = result["status"]
        if status not in ("unchanged", "unrelated", "changed") or not checker.SHA.fullmatch(
            head or ""
        ):
            raise ValueError("Incomplete branch check")
        if (status == "unchanged") != (head == source["baselineCommit"]):
            raise ValueError("Inconsistent head commit")
        if status != "changed":
            if result["files"] or result["affectedSkills"]:
                raise ValueError("Unexpected changes")
            continue
        names = result["files"]
        if not names or any(
            not any(checker.matches_path(name, p) for p in source["watchPaths"]) for name in names
        ):
            raise ValueError("Expected watched files")
        if checker.affected_skills(source, names) != result["affectedSkills"]:
            raise ValueError("Incorrect skill scope")
        if source["repository"] == repository:
            updates.append(result)
    if not updates:
        raise ValueError("No watched changes for the selected repository")
    return updates


def pinned_text(repo, commit, path, limit):
    """Read a bounded UTF-8 file at an immutable revision and verify its Git blob."""
    data = checker.fetch_github(f"/repos/{repo}/contents/{quote(path)}?ref={commit}")
    if data["path"] != path or data["type"] != "file" or not 0 < data["size"] <= limit:
        raise ValueError("Unexpected source file")
    if data["encoding"] == "none" and checker.SHA.fullmatch(data["sha"]):
        # The contents endpoint omits the bytes of large files.
        blob = checker.fetch_github(f"/repos/{repo}/git/blobs/{data['sha']}")
        if blob["sha"] != data["sha"] or blob["size"] != data["size"]:
            raise ValueError("Unexpected Git blob")
        data = blob
    if data["encoding"] != "base64":
        raise ValueError("Missing source content")
    raw = base64.b64decode(data["content"].replace("\n", ""), validate=True)
    if len(raw) != data["size"] or b"\0" in raw:
        raise ValueError("Incomplete, binary or oversized source")
    blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False)
    if blob.hexdigest() != data["sha"]:
        raise ValueError("Source does not match its Git blob")
    return {"commit": commit, "path": path, "blob": data["sha"], "text": raw.decode()}


def firmware_context(row):
    """Include radio pins and the full EEPROM implementation when it changes."""
    paths = ["docs/radio-sources.md"]
    eeprom = "libs/stm32_eeprom/src/stm32_eeprom.c"
    if eeprom in row["files"]:
        paths.append(eeprom)
    return [
        pinned_text(row["repository"], commit, path, 128_000)
        for commit in (row["baselineCommit"], row["headCommit"])
        for path in paths
    ]


def radio_context(sources):
    """Keep robot mappings and instructions separate from the SD update scope."""
    guide = "docusaurus/docs/systems/aisapiens/quick_start_guide/operation_guide/"
    config = "ai_sapiens_sim2real/config/k1_config.yaml"
    dependencies = {
        ("ROBOTIS-GIT/ai_sapiens", "main"): [config],
        ("ROBOTIS-GIT/ai_sapiens", "jazzy"): [config],
        ("ROBOTIS-GIT/docs", "main"): [guide + "_SelectMotion.mdx", guide + "_PlayMimic.mdx"],
    }
    by_branch = {(s["repository"], s["branch"]): s for s in sources}
    context = []
    for (repo, branch), paths in dependencies.items():
        row = by_branch.get((repo, branch))
        if row is None:
            raise ValueError(f"Missing RadioMaster dependency: {repo} {branch}")
        changed = set(paths).intersection(row["files"])
        files = {item["filename"]: item for item in compared_files(row)} if changed else {}
        for path in paths:
            snapshot = pinned_text(repo, row["headCommit"], path, 128_000)
            snapshot.update(repository=repo, branch=branch)
            if path in changed:
                if path not in files or files[path].get("sha") != snapshot["blob"]:
                    raise ValueError(f"RadioMaster dependency differs from the comparison: {path}")
                patch = file_evidence(row, files[path])["patch"]
                snapshot.update(baselineCommit=row["baselineCommit"], patch=patch)
            context.append(snapshot)
    return context


def patch_matches(patch, item):
    """Check the line totals when GitHub reports them, including zero-line changes."""
    if "additions" not in item and "deletions" not in item:
        return True
    lines = patch.split("\n")
    added = sum(line.startswith("+") for line in lines)
    deleted = sum(line.startswith("-") for line in lines)
    return (
        added == item.get("additions")
        and deleted == item.get("deletions")
        and added + deleted == item.get("changes")
    )


def csv_patch(row, item):
    """Recover a suppressed CSV diff only when both the blob and line counts agree."""
    status = item["status"]
    name = item["filename"]
    previous = item.get("previous_filename", name)
    if status not in ("added", "removed", "modified", "renamed") or "additions" not in item:
        raise ValueError("Unsupported CSV change")
    old = new = None
    if status != "added":
        old = pinned_text(row["repository"], row["baselineCommit"], previous, 512_000)
    if status != "removed":
        new = pinned_text(row["repository"], row["headCommit"], name, 512_000)
    if (new or old)["blob"] != item["sha"]:
        raise ValueError("CSV blob differs from the comparison")
    before = old["text"].splitlines(keepends=True) if old else []
    after = new["text"].splitlines(keepends=True) if new else []
    lines = list(difflib.unified_diff(before, after))[2:]
    return "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in lines
    )


def lock_patch(row, item):
    """Use Git's line matching for LeRobot's large, repetitive lockfile."""
    with TemporaryDirectory() as directory:
        for side in ("baseline", "head"):
            source = pinned_text(
                row["repository"], row[side + "Commit"], "uv.lock", MAX_EVIDENCE_BYTES
            )
            if side == "head" and source["blob"] != item["sha"]:
                raise ValueError("Lockfile blob differs from the comparison")
            (Path(directory) / side).write_bytes(source["text"].encode())
        result = subprocess.run(
            [
                "git",
                "-c",
                "core.autocrlf=false",
                "diff",
                "--no-index",
                "--no-ext-diff",
                "--no-textconv",
                "--no-color",
                "--",
                "baseline",
                "head",
            ],
            cwd=directory,
            check=False,
            stdout=subprocess.PIPE,
        )
    # A normal text diff has a four-line file header. Git returns 1 for differences.
    patch = result.stdout.split(b"\n", 4)[-1]
    if result.returncode != 1 or not patch.startswith(b"@@ "):
        raise ValueError("Could not reconstruct the lockfile patch")
    return patch.decode()


def file_evidence(row, item):
    fields = ("filename", "previous_filename", "status", "additions", "deletions", "patch")
    entry = {k: item[k] for k in fields if k in item}
    name = item["filename"]
    previous = item.get("previous_filename", name)
    kind = asset_kind(name)
    if kind != asset_kind(previous):
        raise ValueError("A rename across asset types needs manual review")
    patch = entry.get("patch", "")
    if not isinstance(patch, str):
        raise TypeError("Invalid patch")
    if kind:
        if (
            item.get("status") not in ("added", "removed", "modified", "renamed")
            or not checker.SHA.fullmatch(item.get("sha") or "")
            or "additions" not in item
            or not patch_matches(patch, item)
        ):
            raise ValueError(f"Incomplete asset evidence for {name!r}")
        entry.update(assetKind=kind, sha=item["sha"])
        return entry
    if not patch.strip():
        if name.lower().endswith(".csv") and previous.lower().endswith(".csv"):
            patch = entry["patch"] = csv_patch(row, item)
        elif (
            name == previous == "uv.lock"
            and row["repository"] == "huggingface/lerobot"
            and item.get("status") == "modified"
            and "additions" in item
        ):
            patch = entry["patch"] = lock_patch(row, item)
        else:
            raise ValueError(f"Missing patch for {name!r}. Review the comparison manually.")
    if not patch or not patch_matches(patch, item):
        raise ValueError(f"Incomplete text patch for {name!r}")
    if LFS_POINTER.search(patch):
        raise ValueError(f"Unsupported Git LFS pointer for {name!r}")
    return entry


def compared_files(row):
    commits = f"{row['baselineCommit']}...{row['headCommit']}"
    comparison = checker.fetch_github(f"/repos/{row['repository']}/compare/{commits}")
    if (
        comparison["status"] != "ahead"
        or comparison.get("behind_by", 0) != 0
        or checker.matched_files(comparison, row["watchPaths"]) != row["files"]
    ):
        raise ValueError("Comparison no longer matches the report")
    return comparison["files"]


def collect_evidence(updates, sources=()):
    """Collect watched patches and pinned supporting text for one repository."""
    evidence = []
    csv_patches = {}
    size = 2
    for row in updates:
        repo = row["repository"]
        commits = f"{row['baselineCommit']}...{row['headCommit']}"
        comparison = compared_files(row)
        files = []
        record = {
            "compare": f"https://github.com/{repo}/compare/{commits}",
            "skills": row["affectedSkills"],
            "files": files,
        }
        if repo == "ROBOTIS-GIT/cyclo_firmware":
            record["sourceContext"] = firmware_context(row)
        elif repo == "ROBOTIS-GIT/radiomaster_sdcard" and RADIO_MODE_FILES.intersection(
            row["files"]
        ):
            record["sourceContext"] = radio_context(sources)
        size += len(json.dumps(record))
        for item in comparison:
            if (
                item["filename"] not in row["files"]
                and item.get("previous_filename") not in row["files"]
            ):
                continue
            entry = file_evidence(row, item)
            if not item.get("patch", "").strip() and item["filename"].lower().endswith(".csv"):
                # Multiple upstream branches often carry identical large motion CSV diffs.
                patch = entry["patch"]
                if patch in csv_patches:
                    del entry["patch"]
                    entry["patchRef"] = csv_patches[patch]
                else:
                    csv_patches[patch] = f"#/{len(evidence)}/files/{len(files)}/patch"
            size += len(json.dumps(entry)) + 2
            if size > MAX_EVIDENCE_BYTES:
                raise ValueError("Upstream changes exceed the automated review limit")
            files.append(entry)
        if not any("assetKind" not in entry for entry in files):
            raise ValueError("Asset-only changes need manual review")
        evidence.append(record)
    return evidence


def candidate_files(updates, proposal, report, manifest):
    """Accept literal replacements in existing product Markdown only."""
    edits = proposal["edits"]
    if (
        proposal.keys() == {"decision", "reason", "edits"}
        and proposal["decision"] == "blocked"
        and isinstance(proposal["reason"], str)
        and proposal["reason"].strip()
        and edits == []
    ):
        print("CYCLO_SKILL_REFRESH=proposal_blocked", file=sys.stderr)
    if proposal["decision"] not in ("update", "no_change") or not proposal["reason"].strip():
        raise ValueError("The proposed update needs manual review")
    if not isinstance(edits, list) or bool(edits) != (proposal["decision"] == "update"):
        raise ValueError("Decision and edits disagree")
    skills = {name for row in updates for name in row["affectedSkills"]}
    allowed = {
        name
        for name in json.loads((ROOT / "release-files.json").read_bytes())
        if name.endswith(".md") and name.startswith(tuple(f"skills/{s}/" for s in skills))
    }
    files = {}
    for edit in edits:
        path, before, after = edit["path"], edit["before"], edit["after"]
        if path not in allowed or not before.strip() or not after.strip() or before == after:
            raise ValueError("Invalid Markdown edit")
        target = ROOT / path
        if target.resolve(strict=True) != target or "\x00" in after or "\r" in after:
            raise ValueError("Invalid edit target or content")
        original = target.read_text(encoding="utf-8")
        content = files.get(path, original)
        if content.count(before) != 1:
            raise ValueError(f"Expected one exact match in {path}")
        revised = content.replace(before, after, 1)
        if path.endswith("/SKILL.md"):
            header, marker, _ = original.partition("\n---\n")
            if not marker or not revised.startswith(header + marker):
                raise ValueError("Skill metadata must stay unchanged")
        if revised == original:
            raise ValueError("Edits cancel each other")
        files[path] = revised

    files[INVENTORY] = update_inventory(updates, report["checkedAt"], manifest)
    return files


def update_inventory(updates, checked_at, manifest):
    # Preserve formatting, including compact path rules. Some branches share an old SHA.
    text = (ROOT / INVENTORY).read_text(encoding="utf-8")
    day = datetime.fromisoformat(checked_at).astimezone(timezone.utc).date().isoformat()
    heads = {(r["repository"], r["branch"]): r["headCommit"] for r in updates}
    sources = []
    for source in manifest["sources"]:
        key = (source["repository"], source["branch"])
        sources.append({**source, "baselineCommit": heads.get(key, source["baselineCommit"])})
    pins = iter(sources)
    text = re.sub(r'("checkedOn"\s*:\s*)"[^"]+"', lambda m: m[1] + json.dumps(day), text)
    text = re.sub(
        r'("baselineCommit"\s*:\s*)"[a-f0-9]{40}"',
        lambda m: m[1] + json.dumps(next(pins)["baselineCommit"]),
        text,
    )
    if json.loads(text) != {**manifest, "checkedOn": day, "sources": sources}:
        raise ValueError("Unexpected inventory changes")
    return text


def stage(repository):
    directory = ROOT / ARTIFACTS
    report = json.loads((directory / "skill-sources.json").read_bytes())
    manifest = json.loads((ROOT / INVENTORY).read_bytes())
    updates = changes(report, manifest, repository)
    proposal = json.loads((directory / "proposal.json").read_bytes())
    files = candidate_files(updates, proposal, report, manifest)
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Expected a clean checkout")
    for name, content in files.items():
        (ROOT / name).write_text(content, encoding="utf-8", newline="\n")
    git("add", "--", *files)
    git("diff", "--cached", "--check")
    if set(git("diff", "--cached", "--name-only").splitlines()) != set(files):
        raise ValueError("Unexpected staged changes")
    return git("write-tree")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["evidence", "stage"])
    command = parser.parse_args().command
    repository = os.environ["SKILL_SOURCE"]
    if command == "stage":
        print(stage(repository))
        return
    directory = ROOT / ARTIFACTS
    manifest = json.loads((ROOT / INVENTORY).read_bytes())
    report = json.loads((directory / "skill-sources.json").read_bytes())
    evidence = collect_evidence(changes(report, manifest, repository), report["sources"])
    (directory / "evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
