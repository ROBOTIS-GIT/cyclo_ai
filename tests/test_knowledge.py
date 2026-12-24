import hashlib

import pytest

from cyclo_ai import knowledge as k
from cyclo_ai.tools import Tools


def test_models_and_routes():
    for m in k.index("dynamixel-docs")["models"]:
        assert k.resolve_model(k.index("dynamixel-docs"), dict(model=m["id"])) == m
    for q in ("OMY", "DYNAMIXEL", "AI Worker", "OpenMANIPULATOR", "XM430"):
        matches = k.robotis_sources(dict(query=q))["sources"]
        assert matches and len({s["url"].rstrip("/") for s in matches}) == len(matches)


@pytest.mark.parametrize("manual", [True, False])
def test_verified_evidence(monkeypatch, manual):
    data = b"# heading\n# original\nthird"
    blob = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
    if manual:
        index = k.index("dynamixel-docs")
        m = index["models"][0]
        meta = index["files"][m["sourcePath"]]
        args = dict(model=m["id"], startLine=2, lineCount=1)
        read = k.dynamixel_manual
        invalid = dict(sourcePath="../x.mdx")
    else:
        hit = k.robotis_code(dict(action="index", limit=1))["matches"][0]
        meta = k.index("dhi-sources")["packages"][hit["package"]]["profiles"][hit["profile"]][
            "files"
        ][hit["path"]]
        args = dict(
            action="read",
            package=hit["package"],
            profile=hit["revision"],
            path=hit["path"],
            startLine=2,
            lineCount=1,
        )
        read = k.robotis_code
        invalid = dict(profile="missing-branch")
    monkeypatch.setitem(meta, "blobSha", blob)
    for bad in (b"changed", b"x" * (k.LIMIT + 1)):
        with pytest.raises(ValueError):
            read(args, lambda url, bad=bad: bad)
    with pytest.raises(ValueError):
        read(dict(args, **invalid), lambda url: pytest.fail("unexpected fetch"))
    r = read(args, lambda url: data)
    assert r["sourceLines" if manual else "lines"] == [dict(line=2, text="# original")]
    assert r["nextLine"] == 3


def test_sources_do_not_open_local_catalogs(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Source lookup touched a bundled device or source index")

    monkeypatch.setattr("cyclo_ai.tools.Registry", forbidden)
    monkeypatch.setattr(k, "index", forbidden)
    tools = Tools({}, fetch=lambda _: SHOP_PAGE)
    args = {"action": "shop", "region": "korea", "query": "XM430"}
    result = tools.call("robotis_source", args)
    assert result["sources"][0]["title"] == "XM430"
    tools.fetch = forbidden
    cached = tools.call("robotis_source", dict(args, live=False))
    assert cached["origin"] == "cache" and cached["sources"] == result["sources"]


SHOP_PAGE = b"""
<section><ul class="search-products">
<a href="/shop/item.php?it_id=902-0118-000"><span class="search-product-name">XM430</span></a>
<a href="//other.invalid/shop/item.php?it_id=123"><span class="search-product-name">Bad</span></a>
<a href="/shop/item.php?it_id=902-0118-000"><span class="search-product-name">XM430</span></a>
</ul></section>
"""
JAPAN_PAGE = b"""
<section class="__list __list--row">
<a href="/product.php?id=44"><h2 class="__title">XM430 &amp; Kit</h2></a>
</section>
<section><a href="/product.php?id=45"><h2 class="__title">Recommended</h2></a></section>
"""
AMERICA_PAGE = b"""{"resources":{"results":{"products":[
    {"title":"XM430","url":"/products/xm430?_pos=1"},
    {"title":"Unrelated","url":"/cart"},
    {"title":"Wrong host","url":"https://robotis.us.example.org/products/xm430"}
]}}}"""
SITEMAP = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://docs.robotis.com/docs/dxl/xm430</loc></url>
<url><loc>https://docs.robotis.com/docs/dxl/xh430</loc></url>
<url><loc>https://untrusted.invalid/docs/xm430</loc></url>
</urlset>"""


def test_live_sources_and_links():
    from urllib.parse import urlsplit

    responses = {
        "docs.robotis.com": SITEMAP,
        "shop-kr.robotis.com": SHOP_PAGE,
        "shop-global.robotis.com": SHOP_PAGE,
        "robotis.us": AMERICA_PAGE,
        "e-shop.robotis.co.jp": JAPAN_PAGE,
    }
    responses["api.github.com"] = b'{"items":[],"incomplete_results":false,"total_count":0}'

    def read(url):
        if url.endswith("xm430/"):
            return b"<article><h1>XM430</h1></article>"
        return responses[urlsplit(url).netloc]

    r = Tools({}, fetch=read).call("robotis_source", {"query": "XM430"})
    assert r["outcome"] == "completed" and r["searchedAt"]
    assert {s["site"]: s["returned"] for s in r["searches"]} == {
        "korea": 1,
        "international": 1,
        "america": 1,
        "japan": 1,
        "docs": 1,
        "github": 0,
    }
    assert {s["url"] for s in r["sources"]} == {
        "https://docs.robotis.com/docs/dxl/xm430",
        "https://shop-kr.robotis.com/shop/item.php?it_id=902-0118-000",
        "https://shop-global.robotis.com/shop/item.php?it_id=902-0118-000",
        "https://robotis.us/products/xm430",
        "https://e-shop.robotis.co.jp/product.php?id=44",
    }
    assert any(s["title"] == "XM430 & Kit" for s in r["sources"])
    assert all(s["execution"] == "none" for s in r["sources"])


def shop(args, reader):
    return Tools({}, fetch=reader).call("robotis_source", dict(args, action="shop"))


def test_region_query_and_validation():
    import asyncio
    from urllib.parse import parse_qs, urlsplit

    from cyclo_ai.server import invoke

    requests = []

    def reader(url):
        requests.append(urlsplit(url))
        return JAPAN_PAGE

    tools = Tools({}, fetch=reader)
    args = {"action": "shop", "query": "모터 & x=1 #+?", "live": True, "region": "japan"}
    for invalid in ({"region": "https://example.org"}, {"live": "true"}, {"query": "   "}):
        r = asyncio.run(invoke(tools.call, "robotis_source", dict(args, **invalid)))
        assert r.is_error
    assert not requests
    r = asyncio.run(invoke(tools.call, "robotis_source", args))
    assert not r.is_error and r.structured_content["sources"][0]["region"] == "japan"
    assert len(requests) == 1
    assert requests[0].netloc == "e-shop.robotis.co.jp"
    assert parse_qs(requests[0].query) == {"keyword": [args["query"]]}


def test_site_errors_preserve_other_results():
    def reader(url):
        if url.startswith("https://shop-kr.robotis.com/"):
            raise TimeoutError()
        if url.startswith("https://shop-global.robotis.com/"):
            return SHOP_PAGE
        return b"<html>unrecognized page</html>"

    r = shop({"query": "XM430", "live": True, "region": "all"}, reader)
    assert r["outcome"] == "partial"
    assert [s["region"] for s in r["sources"]] == ["international"]
    assert [s["site"] for s in r["searches"] if "error" in s] == ["korea", "america", "japan"]
    r = shop({"query": "XM430", "live": True, "region": "america"}, reader)
    assert r["outcome"] == "failed" and r["errorCode"] == "SEARCH_FAILED"


@pytest.mark.parametrize(
    "region,body",
    [
        ("korea", b'<ul class="search-products"></ul><p class="search-empty">None</p>'),
        ("japan", b'<section class="__list"><div class="__no-result"></div></section>'),
        ("america", b'{"resources":{"results":{"products":[]}}}'),
    ],
)
def test_empty_shop_results(region, body):
    r = shop({"query": "absent", "region": region, "live": True}, lambda _: body)
    assert r["sources"] == [] and r["outcome"] == "completed"


def test_live_result_limit_and_shop_input_bounds():
    args = {"query": "XM430", "region": "korea", "live": True, "limit": 12}
    body = b"".join(SHOP_PAGE.replace(b"902-0118-000", str(i).encode()) for i in range(14))
    r = shop(args, lambda _: body)
    assert len(r["sources"]) == 12 and r["searches"][0]["truncated"]
    r = shop(dict(args, query="x" * 21), lambda _: pytest.fail("unexpected fetch"))
    assert r["outcome"] == "failed"
