"""Read-only searches of public GitHub repositories, with links pinned to commits."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from pathlib import PurePosixPath
from urllib.parse import quote, urlencode

import httpx

from .dynamixel.cancellation import checkpoint
from .source_cache import CacheMiss, Reader

API = "https://api.github.com"
UPSTREAM = {"ros-controls/ros2_control", "ros-controls/ros2_controllers"}
SUFFIXES = {".py", ".cpp", ".hpp", ".c", ".h", ".cc", ".rs", ".java", ".js", ".ts", ".m", ".cs"}
SAMPLE_SIZE = 8


class GithubInputError(ValueError):
    """The requested repository, file or revision is outside the supported scope."""


def repository_name(value):
    if "/" not in value:
        value = "ROBOTIS-GIT/" + value
    if value in UPSTREAM:
        return value
    if not re.fullmatch(r"ROBOTIS-GIT/[a-zA-Z0-9_.-]+", value) or value.endswith(("/.", "/..")):
        raise GithubInputError(
            "Choose a public ROBOTIS-GIT repository or a supported ros-controls package"
        )
    return value


def public(repo):
    return repo.get("private") is False and repo.get("visibility", "public") == "public"


def public_code(params, token):
    # Never forward authentication to a URL or redirect supplied by a caller.
    checkpoint()
    with httpx.stream(
        "GET",
        f"{API}/search/code",
        params=params,
        headers={"Authorization": f"Bearer {token}"},
        follow_redirects=False,
        timeout=6,
    ) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes(chunk_size=65536):
            checkpoint()
            if len(data) + len(chunk) > 2 * 1024 * 1024:
                raise ValueError("GitHub search exceeded the response limit")
            data.extend(chunk)
    return json.loads(data)


def repositories(query, offset, limit, reader, token=None):
    # Keep GitHub search qualifiers under our control. Validate every result as well.
    terms = " ".join(re.findall(r"[\w.+-]+", query))
    if offset >= 1000:
        raise GithubInputError("GitHub repository search supports the first 1000 results")
    params = {
        "q": f"org:ROBOTIS-GIT is:public fork:true {terms} in:name,description,readme",
        "per_page": 100,
        "page": 1 + offset // 100,
    }
    if token:
        params["q"] = f"org:ROBOTIS-GIT is:public fork:true {terms} in:file,path"
        page = public_code(params, token)
    else:
        page = json.loads(reader(f"{API}/search/repositories?{urlencode(params)}"))
    rows = []
    for item in page["items"][offset % 100 :]:
        repo = item["repository"] if token else item
        name = repo["full_name"]
        if (
            not public(repo)
            or not re.fullmatch(r"ROBOTIS-GIT/[\w.-]+", name)
            or name.endswith(("/.", "/.."))
        ):
            continue
        if token:
            path = item["path"]
            if not valid_path(path):
                continue
            rows.append(
                {
                    "title": name + "/" + path,
                    "family": "github",
                    "repository": name,
                    "path": path,
                    "url": f"https://github.com/{name}/blob/HEAD/{quote(path)}",
                }
            )
        else:
            rows.append(
                {
                    "title": name,
                    "url": f"https://github.com/{name}",
                    "family": "github",
                    "defaultBranch": repo["default_branch"],
                    "archived": repo["archived"],
                    "description": (repo.get("description") or "")[:300],
                }
            )
        if len(rows) == limit:
            break
    end = offset + len(rows)
    return {
        "sources": rows,
        "scope": "Public ROBOTIS-GIT code on default branches"
        if token
        else "Public ROBOTIS-GIT repository names, descriptions and READMEs",
        **({"origin": "live"} if token else {}),
        "nextOffset": end if rows and end < min(page["total_count"], 1000) else None,
        "truncated": page["incomplete_results"] or page["total_count"] > 1000,
    }


def valid_path(path):
    return (
        bool(path)
        and not any(part in ("", ".", "..") for part in path.split("/"))
        and not re.search(r"[\\\x00-\x1f]", path)
    )


def read_file(repo, revision, path, reader):
    checkpoint()
    data = reader(f"https://raw.githubusercontent.com/{repo}/{revision}/{quote(path)}")
    if len(data) > 1024 * 1024 or b"\x00" in data:
        raise ValueError("Choose a text file of at most 1 MiB")
    return data.decode("utf-8").splitlines()


def find_lines(repo, revision, path, query, reader):
    try:
        lines = read_file(repo, revision, path, reader)
    except (httpx.HTTPError, OSError, ValueError):
        return None
    return [
        {"line": i, "text": line[:300]}
        for i, line in enumerate(lines, 1)
        if query in line.casefold()
    ][:3]


def github_search(args, reader):
    """Resolve one branch, tag or commit before reading any paths in a repository."""
    query = args.get("query", "").strip()
    offset, limit = args.get("offset", 0), args.get("limit", 10)
    if not args.get("repository"):
        if args.get("ref") or args.get("path"):
            raise GithubInputError("Specify repository when requesting a ref or path")
        token = None
        if (
            query
            and args.get("action") == "code"
            and isinstance(reader, Reader)
            and reader.fetch is None
        ):
            # An anonymous repository search has a different scope from code search.
            # Never return its cached results in place of a token-backed query.
            token = reader.cache.public_code_token
            if token and not (args.get("live", True) and reader.live):
                raise CacheMiss("Authenticated GitHub code searches are available online only.")
        return repositories(query, offset, limit, reader, token)

    repo = repository_name(args["repository"])
    path, ref = args.get("path"), args.get("ref")
    if path is not None and not valid_path(path):
        raise GithubInputError("Choose a file path inside the repository")
    if ref is not None and (not valid_path(ref) or not re.fullmatch(r"[\w./+-]+", ref)):
        raise GithubInputError("Choose a branch, tag or commit")
    base = f"{API}/repos/{repo}"
    meta = json.loads(reader(base))
    if not public(meta) or meta["full_name"].casefold() != repo.casefold():
        raise GithubInputError("The requested public repository could not be verified")
    branch = ref or meta["default_branch"]
    commits = json.loads(reader(base + "/commits?" + urlencode({"sha": branch, "per_page": 1})))
    if not commits or not re.fullmatch("[a-f0-9]{40}", commits[0]["sha"]):
        raise ValueError("Missing GitHub revision")
    revision = commits[0]["sha"]
    if re.fullmatch("[0-9a-fA-F]{40}", branch) and branch.lower() != revision:
        raise GithubInputError("GitHub returned a different commit")
    result = {"repository": repo, "ref": branch, "revision": revision}
    blob = f"https://github.com/{repo}/blob/{revision}/"
    if path:
        lines = read_file(repo, revision, path, reader)
        start, count = args.get("startLine", 1), args.get("lineCount", 100)
        if query and "startLine" not in args:
            hit = next(
                (i for i, line in enumerate(lines, 1) if query.casefold() in line.casefold()), None
            )
            if hit is None:
                return dict(result, sources=[], lines=[], nextLine=None)
            start = max(1, hit - min(3, count - 1))
        rows = []
        size = 0
        for number, line in enumerate(lines[start - 1 : start - 1 + count], start):
            size += len(line.encode())
            if size > 65536:
                if not rows:
                    raise ValueError("Source line exceeds 64 KiB")
                break
            rows.append({"line": number, "text": line})
        end = start + len(rows)
        return dict(
            result,
            sources=[{"title": path, "family": "github", "url": blob + quote(path) + f"#L{start}"}],
            path=path,
            lines=rows,
            nextLine=end if end <= len(lines) else None,
        )

    tree = json.loads(reader(f"{base}/git/trees/{revision}?recursive=1"))
    paths = [
        item["path"] for item in tree["tree"] if item["type"] == "blob" and valid_path(item["path"])
    ]

    def compact(name):
        return re.sub(r"[\W_]", "", name.casefold())

    term = compact(query)
    matches = [
        p
        for p in paths
        if not query or (term and term in compact(p)) or query.casefold() in p.casefold()
    ]
    if query:
        matches.sort(key=lambda p: (compact(PurePosixPath(p).stem) != term, len(p)))
    filenames_only = bool(matches) or not query
    if filenames_only:
        selected = matches[offset : offset + limit]
        end = offset + limit
    else:
        matches = [p for p in paths if PurePosixPath(p).suffix in SUFFIXES]
        end = offset + min(limit, SAMPLE_SIZE)
        selected = matches[offset:end]
    snippets = {}
    if query:
        # Anonymous GitHub search has no global code index. Bound source inspection
        # to likely matches, and expose exactly which files were inspected.
        candidates = [p for p in selected if PurePosixPath(p).suffix in SUFFIXES][:SAMPLE_SIZE]
        if candidates:
            with ThreadPoolExecutor(max_workers=4) as pool:
                tasks = {
                    p: pool.submit(
                        copy_context().run, find_lines, repo, revision, p, query.casefold(), reader
                    )
                    for p in candidates
                }
                snippets = {p: task.result() for p, task in tasks.items()}
            checkpoint()
            if not filenames_only:
                selected = [p for p in candidates if snippets[p]]
    rows = []
    for name in selected:
        row = {"title": name, "path": name, "family": "github", "url": blob + quote(name)}
        if snippets.get(name):
            row["matches"] = snippets[name]
        rows.append(row)
    unreadable = [p for p, lines in snippets.items() if lines is None]
    return dict(
        result,
        sources=rows,
        scope="Repository paths and a bounded sample of source files",
        inspected=[p for p, lines in snippets.items() if lines is not None],
        unreadable=unreadable,
        outcome="partial" if unreadable else "completed",
        truncated=tree["truncated"] or end < len(matches),
        nextOffset=end if end < len(matches) else None,
    )
