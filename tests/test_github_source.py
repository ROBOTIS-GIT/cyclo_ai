import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from cyclo_ai.github_source import GithubInputError, github_search
from cyclo_ai.source_cache import CacheMiss, Reader, SourceCache

SHA = "a" * 40
REPO = {
    "full_name": "ROBOTIS-GIT/NewSDK",
    "private": False,
    "default_branch": "devel",
    "archived": False,
}
PRIVATE = dict(REPO, private=True)
OUTSIDE = dict(REPO, full_name="other/project")


def fixture(url):
    u = urlsplit(url)
    if u.netloc == "raw.githubusercontent.com":
        assert u.path == f"/ROBOTIS-GIT/NewSDK/{SHA}/sdk/group_sync_write.py"
        return b"# Copyright\nclass GroupSyncWrite:\n    pass"
    assert u.netloc == "api.github.com"
    if u.path.endswith("/commits"):
        assert parse_qs(u.query)["sha"][0] in ("devel", "release/v1", "v1", SHA)
        data = [{"sha": SHA}]
    elif u.path.endswith("/git/trees/" + SHA):
        data = {
            "truncated": False,
            "tree": [
                {"type": "blob", "path": "sdk/group_sync_write.py"},
                {"type": "tree", "path": "sdk"},
            ],
        }
    elif u.path == "/repos/ROBOTIS-GIT/NewSDK":
        data = REPO
    else:
        pytest.fail(url)
    return json.dumps(data).encode()


@pytest.mark.parametrize("ref", [None, "v1", "release/v1", SHA])
def test_live_code(ref):
    args = {"repository": "NewSDK", "query": "GroupSyncWrite"}
    if ref:
        args["ref"] = ref
    r = github_search(args, fixture)
    assert r["ref"] == (ref or "devel")
    hit = r["sources"][0]
    assert SHA in hit["url"] and hit["matches"][0]["line"] == 2
    r = github_search(dict(args, path=hit["path"], lineCount=1), fixture)
    assert r["lines"] == [{"line": 2, "text": "class GroupSyncWrite:"}] and r["nextLine"] == 3


@pytest.mark.parametrize(
    "args",
    [
        {"repository": "other/NewSDK"},
        {"repository": "../docs"},
        {"repository": "ros-controls/other"},
        {"repository": ".."},
        {"repository": "NewSDK", "path": "../x"},
        {"repository": "NewSDK", "ref": "bad?url"},
        {"path": "file.cpp"},
    ],
)
def test_invalid_location(args):
    with pytest.raises(GithubInputError):
        github_search(args, lambda url: pytest.fail(url))


def test_public_only():
    def reader(url):
        assert urlsplit(url).path == "/search/repositories"
        query = parse_qs(urlsplit(url).query)["q"][0]
        assert "org:ROBOTIS-GIT is:public" in query and "org:other" not in query
        return json.dumps(
            {"items": [OUTSIDE, PRIVATE, REPO], "total_count": 3, "incomplete_results": False}
        ).encode()

    r = github_search({"query": "NewSDK org:other"}, reader)
    assert [s["title"] for s in r["sources"]] == [REPO["full_name"]]
    with pytest.raises(GithubInputError):
        github_search({"repository": "NewSDK"}, lambda _: json.dumps(PRIVATE).encode())


def test_public_code_token_only_goes_to_code_search(monkeypatch, tmp_path):
    def respond(method, url, **kwargs):
        assert url == "https://api.github.com/search/code" and not kwargs["follow_redirects"]
        assert kwargs["headers"]["Authorization"] == "Bearer test"
        q = kwargs["params"]["q"]
        assert "org:ROBOTIS-GIT is:public" in q and "repo:other" not in q
        items = [{"repository": r, "path": "src/a.cpp"} for r in (PRIVATE, OUTSIDE, REPO)]
        return httpx.Response(
            200,
            request=httpx.Request(method, url),
            json={"items": items, "total_count": 3, "incomplete_results": False},
        )

    from contextlib import nullcontext

    monkeypatch.setattr(
        httpx, "stream", lambda *args, **kwargs: nullcontext(respond(*args, **kwargs))
    )
    cache = SourceCache({"CYCLO_SOURCE_CACHE": str(tmp_path), "CYCLO_GITHUB_PUBLIC_TOKEN": "test"})
    r = github_search({"action": "code", "query": "GroupSyncWrite repo:other"}, Reader(cache, True))
    assert [s["repository"] for s in r["sources"]] == [REPO["full_name"]]
    monkeypatch.setattr(httpx, "stream", lambda *a, **kw: pytest.fail("offline request"))
    with pytest.raises(CacheMiss, match="online only"):
        github_search(
            {"action": "code", "query": "GroupSyncWrite", "live": False}, Reader(cache, False)
        )
    assert not list(tmp_path.iterdir())


def test_symbol_search_continues_past_first_batch():
    def reader(url):
        if "/git/trees/" in url:
            return json.dumps(
                {
                    "tree": [{"type": "blob", "path": f"{n}.py"} for n in range(10)],
                    "truncated": False,
                }
            ).encode()
        if url.startswith("https://raw."):
            return b"def target():" if url.endswith("9.py") else b"# other"
        return fixture(url)

    args = {"repository": "NewSDK", "query": "target"}
    first = github_search(args, reader)
    assert not first["sources"] and first["truncated"] and first["nextOffset"] == 8
    second = github_search(dict(args, offset=first["nextOffset"]), reader)
    assert second["sources"][0]["path"] == "9.py" and second["nextOffset"] is None


def test_missing_cached_file_marks_incomplete_code_search():
    def reader(url):
        if url.startswith("https://raw."):
            raise CacheMiss("Not saved")
        return fixture(url)

    result = github_search({"repository": "NewSDK", "query": "MissingSymbol"}, reader)
    assert result["outcome"] == "partial" and result["sources"] == []
    assert result["unreadable"] == ["sdk/group_sync_write.py"]
