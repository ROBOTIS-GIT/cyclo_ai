"""Validate skill sources offline or compare their pinned commits with GitHub."""

import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "references/skill-sources.json"
MAX_BYTES = 8 * 1024 * 1024
DEFAULT_BUDGET = 720
REQUEST_TIMEOUT = 12
EXPIRED = "GitHub lookup time budget exhausted"
SOURCE_KEYS = {"repository", "branch", "baselineCommit", "watchPaths", "skills"}
SHA = re.compile(r"[0-9a-f]{40}")


def validate_branch(branch: str, repo: str) -> None:
    if (
        not isinstance(branch, str)
        or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]*", branch)
        or branch == "HEAD"
        or ".." in branch
        or any(
            not part or part.startswith(".") or part.endswith((".", ".lock"))
            for part in branch.split("/")
        )
    ):
        raise ValueError(f"Invalid branch for {repo}")


def validate_source(source: dict) -> None:
    if not isinstance(source, dict) or source.keys() - {"pathSkills"} != SOURCE_KEYS:
        raise ValueError(f"Expected source fields {sorted(SOURCE_KEYS)}")
    repo = source["repository"]
    if (
        not isinstance(repo, str)
        or not re.fullmatch(
            r"ROBOTIS-GIT/[A-Za-z0-9_-][A-Za-z0-9._-]*|huggingface/lerobot|mujocolab/mjlab", repo
        )
        or repo.lower().endswith(".git")
    ):
        raise ValueError("Invalid repository")
    validate_branch(source["branch"], repo)
    if not isinstance(source["baselineCommit"], str) or not SHA.fullmatch(source["baselineCommit"]):
        raise ValueError(f"Invalid baselineCommit for {repo}")
    validate_targets(source)


def matches_path(name: str, path: str) -> bool:
    return path == "/" or name == path or (path.endswith("/") and name.startswith(path))


def validate_paths(repo: str, paths: list, skills: list) -> None:
    for key, values in (("skills", skills), ("paths", paths)):
        if (
            not isinstance(values, list)
            or not values
            or not all(isinstance(item, str) and item for item in values)
            or len(set(values)) != len(values)
        ):
            raise ValueError(f"Expected a nonempty list of unique strings in {repo} {key}")
    for path in paths:
        if path != "/" and any(
            part in (".", "..") or not re.fullmatch(r"[A-Za-z0-9._+-]+", part)
            for part in path.removesuffix("/").split("/")
        ):
            raise ValueError(f"Invalid path for {repo}")


def validate_targets(source: dict) -> None:
    repo = source["repository"]
    validate_paths(repo, source["watchPaths"], source["skills"])
    if "pathSkills" not in source:
        return
    rules = source["pathSkills"]
    if not isinstance(rules, list) or not rules:
        raise ValueError(f"Expected a nonempty list of pathSkills for {repo}")
    seen = set()
    for rule in rules:
        if not isinstance(rule, dict) or rule.keys() != {"paths", "skills"}:
            raise ValueError(f"Expected paths and skills in {repo} pathSkills")
        validate_paths(repo, rule["paths"], rule["skills"])
        if not set(rule["skills"]).issubset(source["skills"]):
            raise ValueError(f"Unlisted skill in {repo} pathSkills")
        for path in rule["paths"]:
            if path in seen or not any(matches_path(path, p) for p in source["watchPaths"]):
                raise ValueError(f"Duplicate or unwatched path in {repo} pathSkills: {path}")
            seen.add(path)


def validate(manifest: dict) -> None:
    if not isinstance(manifest, dict) or manifest.keys() != {
        "schemaVersion",
        "checkedOn",
        "sources",
    }:
        raise ValueError("Expected schemaVersion, checkedOn and sources")
    if type(manifest["schemaVersion"]) is not int or manifest["schemaVersion"] != 1:
        raise ValueError("Expected schemaVersion 1")
    day = manifest["checkedOn"]
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError("Expected checkedOn in YYYY-MM-DD format")
    if not isinstance(manifest["sources"], list) or not manifest["sources"]:
        raise ValueError("Expected a nonempty list of sources")
    seen = set()
    covered = set()
    for source in manifest["sources"]:
        validate_source(source)
        key = (source["repository"].lower(), source["branch"])
        if key in seen:
            raise ValueError(f"Duplicate repository and branch {key}")
        seen.add(key)
        covered.update(source["skills"])
    expected = {
        path.parent.name
        for path in (ROOT / "skills").glob("*/SKILL.md")
        if re.fullmatch(r"(ai-sapiens|ai-worker|omx|omy)(-[a-z0-9-]+)?", path.parent.name)
    }
    if len(expected) != 24 or covered != expected:
        raise ValueError(
            f"Expected all 24 product skills. Missing {sorted(expected - covered)}, "
            f"unexpected {sorted(covered - expected)}"
        )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class IncompleteResponse(ValueError):
    """Only include local diagnostics in the report, never raw HTTP headers or bodies."""


def fetch_github(path: str, *, timeout: float = REQUEST_TIMEOUT) -> dict:
    if not path.startswith("/repos/"):
        raise ValueError("Expected a GitHub repository API path")
    request = Request(
        "https://api.github.com" + path, headers={"Accept": "application/vnd.github+json"}
    )
    if token := os.environ.get("GITHUB_TOKEN"):
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
        data = response.read(MAX_BYTES + 1)
        if response.status != 200 or len(data) > MAX_BYTES:
            raise IncompleteResponse("Unexpected HTTP status or oversized GitHub response")
        if len(data) != int(response.headers.get("Content-Length", len(data))):
            raise IncompleteResponse("Incomplete GitHub response")
    return json.loads(data)


def matched_files(comparison: dict, paths: list[str]) -> list[str]:
    files = comparison["files"]
    if not isinstance(files, list) or not files or len(files) >= 300 or comparison.get("truncated"):
        raise IncompleteResponse("Missing or possibly truncated file list")
    matches = set()
    for entry in files:
        names = [entry["filename"]]
        if "previous_filename" in entry or entry.get("status") == "renamed":
            names.append(entry["previous_filename"])
        for name in names:
            if not isinstance(name, str) or any(
                part in ("", ".", "..") for part in name.split("/")
            ):
                raise IncompleteResponse("Invalid file name")
            if any(matches_path(name, path) for path in paths):
                matches.add(name)
    return sorted(matches)


def affected_skills(source: dict, files: list[str]) -> list[str]:
    """Use the most specific rule for each path, including both sides of a rename."""
    rules = {
        path: rule["skills"] for rule in source.get("pathSkills", []) for path in rule["paths"]
    }
    paths = sorted(rules, key=lambda path: len(path.rstrip("/")), reverse=True)
    affected = set()
    for name in files:
        match = next((path for path in paths if matches_path(name, path)), None)
        if match is None:
            return source["skills"]
        affected.update(rules[match])
    return [skill for skill in source["skills"] if skill in affected]


def check_source(source: dict, fetch) -> dict:
    result = {
        **source,
        "status": "validated",
        "headCommit": None,
        "files": [],
        "affectedSkills": [],
    }
    if fetch is None:
        return result
    base = source["baselineCommit"]
    repo = source["repository"]
    branch = quote(source["branch"], safe="")
    try:
        head = fetch(f"/repos/{repo}/branches/{branch}")["commit"]["sha"]
        if not SHA.fullmatch(head):
            raise IncompleteResponse("Invalid branch head")
        result["headCommit"] = head
        if head == base:
            result["status"] = "unchanged"
            return result
        result["compareUrl"] = f"https://github.com/{repo}/compare/{base}...{head}"
        comparison = fetch(f"/repos/{repo}/compare/{base}...{head}")
        if comparison["status"] in ("behind", "diverged"):
            raise IncompleteResponse(
                f"Branch history is {comparison['status']} relative to the baseline"
            )
        if comparison["status"] != "ahead" or comparison.get("behind_by", 0) != 0:
            raise IncompleteResponse("Inconsistent comparison status")
        result["files"] = matched_files(comparison, source["watchPaths"])
        result["status"] = "changed" if result["files"] else "unrelated"
    except IncompleteResponse as exc:
        result["error"] = str(exc)
    except HTTPError as exc:
        result["error"] = f"GitHub returned HTTP {exc.code}"
    except (OSError, HTTPException) as exc:
        result["error"] = f"GitHub request failed ({type(exc).__name__})"
    except (ValueError, KeyError, TypeError, RecursionError):
        result["error"] = "Invalid or incomplete GitHub response"
    if "error" in result:
        result["status"] = "unknown"
        result["affectedSkills"] = source["skills"]
    elif result["status"] == "changed":
        result["affectedSkills"] = affected_skills(source, result["files"])
    return result


def summarize(manifest: dict, results: list[dict], live: bool) -> dict:
    return {
        "live": live,
        "checkedAt": datetime.now(timezone.utc).isoformat(),
        "baselineDate": manifest["checkedOn"],
        "counts": Counter(result["status"] for result in results),
        "affectedSkills": sorted({name for result in results for name in result["affectedSkills"]}),
        "sources": results,
    }


def save_report(output: Path, report: dict) -> None:
    with TemporaryDirectory(dir=output.parent) as directory:
        temporary = Path(directory) / "report.json"
        temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        temporary.replace(output)


def build_report(manifest: dict, fetch=None, *, output=None, budget_seconds=DEFAULT_BUDGET) -> dict:
    validate(manifest)
    results = [check_source(source, None) for source in manifest["sources"]]
    if fetch is not None:
        deadline = monotonic() + budget_seconds

        def timed_fetch(path):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise IncompleteResponse(EXPIRED)
            return fetch(path, timeout=min(REQUEST_TIMEOUT, remaining))

        for result in results:
            result.update(status="unknown", error="Check pending", affectedSkills=result["skills"])
        for index, source in enumerate(manifest["sources"]):
            if monotonic() >= deadline:
                for result in results[index:]:
                    result["error"] = EXPIRED
                break
            if output:
                save_report(output, summarize(manifest, results, True))
            results[index] = check_source(source, timed_fetch)
    report = summarize(manifest, results, fetch is not None)
    if output:
        save_report(output, report)
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Check branch heads on GitHub")
    parser.add_argument(
        "--budget-seconds",
        type=int,
        default=DEFAULT_BUDGET,
        help="Live lookup budget in seconds (default %(default)s)",
    )
    parser.add_argument(
        "--fail-on-change", action="store_true", help="Exit 1 if watched files changed"
    )
    parser.add_argument("--output", type=Path, help="Write the JSON report to this file")
    args = parser.parse_args(argv)
    if args.budget_seconds <= 0:
        parser.error("--budget-seconds must be positive")
    try:
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            if args.output.exists() and args.output.samefile(MANIFEST):
                raise ValueError("Choose an output file other than the manifest")
        manifest = json.loads(MANIFEST.read_bytes())
        report = build_report(
            manifest,
            fetch_github if args.live else None,
            output=args.output,
            budget_seconds=args.budget_seconds,
        )
        if not args.output:
            sys.stdout.write(json.dumps(report, indent=2) + "\n")
    except (OSError, ValueError, RecursionError) as exc:
        print(exc, file=sys.stderr)
        return 2
    if report["counts"]["unknown"]:
        return 2
    return int(args.fail_on_change and report["counts"]["changed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
