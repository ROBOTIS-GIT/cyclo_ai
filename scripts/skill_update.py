"""Prepare a pinned upstream review and stage only the approved kinds of changes."""

import argparse
import base64
import difflib
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import PurePosixPath
from urllib.parse import quote

import check_skill_sources as checker

ROOT = checker.ROOT
INVENTORY = "references/skill-sources.json"
ARTIFACTS = "artifacts"
MAX_EVIDENCE_BYTES = 2_000_000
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
    if data["path"] != path or data["type"] != "file" or data["encoding"] != "base64":
        raise ValueError("Unexpected source file")
    raw = base64.b64decode(data["content"].replace("\n", ""), validate=True)
    if len(raw) != data["size"] or not 0 < len(raw) <= limit or b"\0" in raw:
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
        if not (name.lower().endswith(".csv") and previous.lower().endswith(".csv")):
            raise ValueError(f"Missing patch for {name!r}. Review the comparison manually.")
        patch = entry["patch"] = csv_patch(row, item)
    if not patch or not patch_matches(patch, item):
        raise ValueError(f"Incomplete text patch for {name!r}")
    if LFS_POINTER.search(patch):
        raise ValueError(f"Unsupported Git LFS pointer for {name!r}")
    return entry


def collect_evidence(updates):
    """Collect watched patches and pinned supporting text for one repository."""
    evidence = []
    csv_patches = {}
    size = 2
    for row in updates:
        repo = row["repository"]
        commits = f"{row['baselineCommit']}...{row['headCommit']}"
        comparison = checker.fetch_github(f"/repos/{repo}/compare/{commits}")
        if (
            comparison["status"] != "ahead"
            or comparison.get("behind_by", 0) != 0
            or checker.matched_files(comparison, row["watchPaths"]) != row["files"]
        ):
            raise ValueError("Comparison no longer matches the report")
        files = []
        record = {
            "compare": f"https://github.com/{repo}/compare/{commits}",
            "skills": row["affectedSkills"],
            "files": files,
        }
        if repo == "ROBOTIS-GIT/cyclo_firmware":
            record["sourceContext"] = firmware_context(row)
        size += len(json.dumps(record))
        for item in comparison["files"]:
            if (
                item["filename"] not in row["files"]
                and item.get("previous_filename") not in row["files"]
            ):
                continue
            entry = file_evidence(row, item)
            if not item.get("patch", "").strip() and "assetKind" not in entry:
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
    evidence = collect_evidence(changes(report, manifest, repository))
    (directory / "evidence.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
