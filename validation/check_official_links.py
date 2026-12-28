"""Explicit public-source link and anchor check; not run by default/offline CI.

python3 validation/check_official_links.py --live
Records retrieval evidence only, never promotes content to reviewed status.
"""

import argparse, json, hashlib, concurrent.futures, re, urllib.request, urllib.parse
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = "docs.robotis.com"
SHOPS = {
    "shop-kr.robotis.com",
    "shop-global.robotis.com",
    "robotis.us",
    "e-shop.robotis.co.jp",
}
ALLOWED = SHOPS | {DOCS, "github.com", "zenoh.io", "control.ros.org"}
MAX_BYTES = 2 * 1024 * 1024


def official_url(url):
    try:
        p = urllib.parse.urlparse(url)
        return (
            p.scheme == "https"
            and p.hostname in ALLOWED
            and p.username is None
            and p.port in (None, 443)
            and (p.hostname != "github.com" or p.path.startswith("/ROBOTIS-GIT/"))
        )
    except ValueError:
        return False


def manual_links(root):
    """Collect ROBOTIS manual URLs directly cited by packaged Markdown."""
    for file in json.loads((root / "release-files.json").read_bytes()):
        if not (file.startswith(("skills/", "references/")) and file.endswith(".md")):
            continue
        text = (root / file).read_text(encoding="utf-8")
        for url in re.findall(r"""https?://[^\s<>"'`\])]+""", text, re.I):
            host = urllib.parse.urlsplit(url).hostname or ""
            if host in SHOPS or not re.search(r"(^|\.)robotis\.com(\.|$)", host):
                continue
            if host != DOCS or not official_url(url):
                raise ValueError(f"Unexpected ROBOTIS manual URL in {file}: {url}")
            yield url


def check_destination(source, destination):
    if not official_url(destination) or (
        urllib.parse.urlsplit(source).hostname == DOCS
        and urllib.parse.urlsplit(destination).hostname != DOCS
    ):
        raise ValueError("Redirect leaves verified public source routes")


class OfficialRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_destination(req.full_url, newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "a" and "name" in attrs:
            self.ids.add(attrs["name"])


def check(url):
    try:
        if not official_url(url):
            raise ValueError("URL is outside verified public source routes")
        request = urllib.request.Request(
            url, headers={"User-Agent": "CycloPluginSourceCheck/0.4.0"}
        )
        with urllib.request.build_opener(OfficialRedirect()).open(request, timeout=12) as r:
            check_destination(url, r.url)
            data = r.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("Response exceeds bounded complete-page retrieval")
            length = r.headers.get("Content-Length")
            if length is not None and len(data) != int(length):
                raise ValueError(f"Content-Length declares {length} bytes, received {len(data)}")
            if urllib.parse.urlsplit(r.url).hostname == DOCS and re.search(
                rb"<title\b[^>]*>\s*(?:page\s+moved|page\s+not\s+found|404)\b",
                data,
                re.I,
            ):
                raise ValueError("Manual page moved or missing despite HTTP success")
            fragment = urllib.parse.unquote(urllib.parse.urlparse(url).fragment)
            if fragment:
                anchors = Anchors()
                anchors.feed(data.decode("utf-8"))
                if fragment not in anchors.ids:
                    raise ValueError(f"Missing page anchor: {fragment}")
            return {
                "url": url,
                "status": r.status,
                "finalUrl": r.url,
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "anchorVerified": fragment or None,
            }
    except Exception as e:
        return {"url": url, "error": str(e)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not args.live:
        parser.error("--live is required for public-network retrieval")
    index = json.loads((ROOT / "references/robotis-sources.json").read_text())
    migration = json.loads((ROOT / "validation/official-docs-migration.json").read_text())
    urls = sorted(
        {s["url"] for s in index["sources"]}
        | {s["url"] for s in migration["verifiedAnchors"]}
        | set(manual_links(ROOT))
    )
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(check, urls))
    result = {
        "checkedOn": datetime.now(timezone.utc).date().isoformat(),
        "kind": "public page/anchor retrieval; not semantic or runtime verification",
        "total": len(results),
        "retrieved": sum("error" not in r for r in results),
        "results": results,
    }
    output = ROOT / "validation/current/source-links.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "results"}))
    if result["retrieved"] != result["total"]:
        raise SystemExit(1)
