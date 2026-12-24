"""Dispatch read-only ROBOTIS searches without opening a device or changing its catalog."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timezone
from itertools import zip_longest

import httpx
from jsonschema import Draft202012Validator

from . import source_docs as docs
from .config import PACKAGE
from .dynamixel.cancellation import checkpoint
from .github_source import github_search
from .source_cache import CacheMiss, Reader
from .web_search import SHOPS, lookup

SCHEMA = next(
    t["inputSchema"]
    for t in json.loads((PACKAGE / "tools.json").read_bytes())["tools"]
    if t["name"] == "robotis_source"
)
VALIDATOR = Draft202012Validator(SCHEMA)
DEFAULTS = {
    name: field["default"] for name, field in SCHEMA["properties"].items() if "default" in field
}
RETRIEVAL_ERRORS = (ValueError, OSError, httpx.HTTPError, LookupError, TypeError)


def ranked(groups, query, limit):
    """Break equal scores by alternating sites, preserving each shop's ordering."""
    words = query.casefold().replace("_", " ").split()

    def score(row):
        text = (row["title"] + " " + row.get("snippet", "")).casefold()
        return -sum(w in text for w in words)

    unique = {}
    for rows in zip_longest(*groups):
        for row in rows:
            if row:
                unique.setdefault(row["url"].rstrip("/"), row)
    return sorted(unique.values(), key=score)[:limit]


def docs_search(a, reader):
    query = a["query"]
    routes = docs.docs_results(reader(docs.SITEMAP))
    words = query.casefold().replace("_", " ").split()
    urls = [url for url, title in routes.items() if all(w in title.casefold() for w in words)]
    status = {"site": "docs", "url": docs.SITEMAP, "truncated": len(urls) > a["limit"]}
    rows = {
        url: {
            "title": routes[url],
            "url": url,
            "family": "documentation",
            "coverage": "discovered-only",
            "execution": "none",
        }
        for url in urls[: a["limit"]]
    }
    # Inspect at most two plausible pages, including model-plus-topic queries.
    model, _, topic = query.partition(" ")
    candidates = docs.candidates(routes, model)
    model_urls = {m["canonicalCandidateUrl"]: m for m in candidates}
    for url in list(dict.fromkeys([*model_urls, *urls]))[:2]:
        try:
            doc = docs.page(url, reader)
        except RETRIEVAL_ERRORS:
            status["unreadable"] = status.get("unreadable", 0) + 1
            continue
        if url in model_urls and docs.norm(model) not in map(
            docs.norm, docs.aliases(doc, model_urls[url])
        ):
            continue
        hit = doc.match(topic if topic and url in model_urls else query)
        if hit is not None or (url in model_urls and not topic):
            row = rows.setdefault(
                url,
                {"url": url, "title": routes[url], "family": "documentation", "execution": "none"},
            )
            if hit is not None:
                anchor, text, _ = doc.blocks[hit]
                row["snippet"] = text[:350]
                if anchor:
                    row["anchor"] = anchor
    return list(rows.values()), dict(status, returned=len(rows))


def site_search(site, a, reader):
    try:
        if site == "docs":
            return docs_search(a, reader)
        if site == "github":
            data = github_search(a, reader)
            return data["sources"], {
                "site": site,
                "returned": len(data["sources"]),
                "truncated": data.get("truncated", False),
            }
        return lookup(site, a["query"], reader, a["limit"], a["detail"])
    except CacheMiss as exc:
        return [], {"site": site, "error": str(exc), "errorCode": "CACHE_MISS"}
    except RETRIEVAL_ERRORS:
        return [], {"site": site, "error": "Could not read or parse the public source."}


def search(a, reader):
    region = a["region"]
    query = a["query"].strip()
    sites = list(SHOPS) if region == "all" else [region]
    shop_args = a
    if a["action"] == "search":
        sites.extend(("docs", "github"))
        # A model number and topic should only send the model token to a shop.
        first, _, topic = query.partition(" ")
        if topic and any(c.isdigit() for c in first) and any(c.isalpha() for c in first):
            shop_args = dict(a, query=first)
    with ThreadPoolExecutor(max_workers=len(sites)) as pool:
        tasks = [
            pool.submit(
                copy_context().run, site_search, site, shop_args if site in SHOPS else a, reader
            )
            for site in sites
        ]
        groups, states = zip(*(task.result() for task in tasks))
    checkpoint()
    data = {
        "searches": list(states),
        "completePortfolio": False,
        "sources": ranked(groups, query, a["limit"]),
    }
    if all("error" in s for s in states):
        miss = any(s.get("errorCode") == "CACHE_MISS" for s in states)
        data.update(
            outcome="failed",
            errorCode="CACHE_MISS" if miss else "SEARCH_FAILED",
            error="No saved HTTP response. Run this query online first."
            if miss
            else "All searches failed",
        )
    elif any("error" in s or s.get("unreadable") for s in states) or any(
        "detailError" in r for group in groups for r in group
    ):
        data.update(outcome="partial")
    return data


def call(cache, fetch, a):
    if not VALIDATOR.is_valid(a):
        raise ValueError("Check the argument types and required fields for robotis_source")
    if isinstance(a.get("query"), list) and "limit" not in a:
        a = dict(a, limit=max(DEFAULTS["limit"], len(a["query"])))
    # JSON Schema treats 1.0 as an integer. Convert before slicing or pagination.
    a = {**DEFAULTS, **{k: int(v) if isinstance(v, float) else v for k, v in a.items()}}
    action = a["action"]
    reader = Reader(cache, a["live"], fetch)
    try:
        if action in ("search", "shop"):
            result = search(a, reader)
        elif action == "code":
            result = github_search(a, reader)
        else:
            result = docs.documents(a, reader)
    except CacheMiss as exc:
        result = {"outcome": "failed", "errorCode": "CACHE_MISS", "error": str(exc), "sources": []}
    response = {
        "action": action,
        "live": a["live"],
        "origin": "unavailable",
        "outcome": "completed",
        **reader.metadata(),
        **result,
    }
    if a["live"]:
        response["searchedAt"] = datetime.now(timezone.utc).isoformat()
    return response
