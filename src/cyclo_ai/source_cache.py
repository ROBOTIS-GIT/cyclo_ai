"""A bounded cache of public HTTP responses shared by source requests."""

import hashlib
import os
import sqlite3
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from time import time

import httpx

from .dynamixel.cancellation import checkpoint

MiB = 1024 * 1024


class CacheMiss(ValueError):
    """The requested response was never saved or has been evicted."""


def download(url, previous):
    headers = {}
    if previous:
        _, etag, modified, data = previous
        if etag:
            headers["If-None-Match"] = etag
        if modified:
            headers["If-Modified-Since"] = modified
    limit = 6 * MiB if url.startswith("https://api.github.com/") else MiB
    with httpx.stream("GET", url, headers=headers, follow_redirects=False, timeout=6) as r:
        if r.status_code == 304:
            if not headers:
                raise ValueError("Unexpected 304 without cache validators")
            return "revalidated", (etag, modified, data)
        r.raise_for_status()
        body = bytearray()
        for chunk in r.iter_bytes(chunk_size=65536):
            checkpoint()
            if len(body) + len(chunk) > limit:
                raise ValueError("Public source exceeds the download limit")
            body.extend(chunk)
        return "live", (r.headers.get("etag"), r.headers.get("last-modified"), bytes(body))


class SourceCache:
    """Store at most 16 responses in memory and 64 on disk. Keep queries out of keys."""

    def __init__(self, env):
        self.public_code_token = env.get("CYCLO_GITHUB_PUBLIC_TOKEN")
        root = env.get("CYCLO_SOURCE_CACHE")
        if not root:
            parent = env.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
            root = Path(parent) / "cyclo-ai" / "sources"
        self.path = Path(root) / "responses.sqlite3"
        self.memory = OrderedDict()
        self.lock = Lock()

    def disk(self, key, entry=None):
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path, timeout=0.2)
            try:
                with conn:
                    conn.execute(
                        "CREATE TABLE IF NOT EXISTS cache "
                        "(key TEXT PRIMARY KEY, stamp REAL, etag TEXT, modified TEXT, body BLOB)"
                    )
                    if entry is None:
                        return conn.execute(
                            "SELECT stamp,etag,modified,body FROM cache WHERE key=?", (key,)
                        ).fetchone()
                    conn.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?,?,?)", (key, *entry))
                    conn.execute(
                        "DELETE FROM cache WHERE key IN "
                        "(SELECT key FROM cache ORDER BY stamp DESC LIMIT -1 OFFSET 64)"
                    )
            finally:
                conn.close()
        except (OSError, sqlite3.Error):
            # A read-only installation still has the memory cache.
            return None

    def read(self, url, live, fetch=None):
        key = hashlib.sha256(url.encode()).hexdigest()
        if fetch is not None:
            key = "injected-" + key
        with self.lock:
            entry = self.memory.get(key)
            if not entry and fetch is None:
                entry = self.disk(key)
        if not live:
            if entry is None:
                raise CacheMiss("No saved HTTP response. Run this query online first.")
            return entry[3], "cache", entry[0]
        if fetch is not None:
            mode, data = "live", (None, None, fetch(url))
        else:
            mode, data = download(url, entry)
        now = time()
        with self.lock:
            self.memory[key] = (now, *data)
            self.memory.move_to_end(key)
            if len(self.memory) > 16:
                self.memory.popitem(last=False)
            if fetch is None:
                self.disk(key, self.memory[key])
        return data[2], mode, now


class Reader:
    """Track retrieval times across the concurrent parts of one request."""

    def __init__(self, cache, live, fetch=None):
        self.cache = cache
        self.live = live
        self.fetch = fetch
        self.lock = Lock()
        self.counts = {}
        self.oldest = None

    def __call__(self, url):
        checkpoint()
        data, mode, stamp = self.cache.read(url, self.live, self.fetch)
        checkpoint()
        with self.lock:
            self.counts[mode] = self.counts.get(mode, 0) + 1
            if self.oldest is None or stamp < self.oldest:
                self.oldest = stamp
        return data

    def metadata(self):
        if not self.counts:
            return {}
        return {
            "origin": "mixed" if len(self.counts) > 1 else next(iter(self.counts)),
            "cache": self.counts,
            "oldestRetrieval": datetime.fromtimestamp(self.oldest, timezone.utc).isoformat(),
        }
