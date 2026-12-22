"""Contract tests with representative Docusaurus output and a fake HTTP origin."""

import asyncio
from contextlib import nullcontext

import httpx
import pytest
from jsonschema import Draft202012Validator

from cyclo_ai import source_cache
from cyclo_ai.server import TOOLS, invoke
from cyclo_ai.tools import Tools

NAME = "robotis_source"
XM = "XM430-W350"
CID = "x_series/xm_series/xm430-w350"
DOC = "https://docs.robotis.com/docs/dxl/model_reference/" + CID + "/"
BODY = b"""
<nav>Not in article</nav>
<article><nav><li class="breadcrumbs__item--active"><span>XM430-W350-T/R</span></li></nav>
<h2 id=specifications>Specifications</h2>
<table><thead><tr><th>Item<th>Specifications<tbody><tr><td>Speed<td>12 rpm</table>
<h3 id=control-table-of-ram-area>Control Table of RAM Area</h3>
<table><thead><tr><th>Address<th>Size(Byte)<th>Data Name<th>Access<th>Initial<br/>Value<th>Range<th>Unit
<tbody><tr><td>116<td>4<td><a href=#goal>Goal Position</a><td>RW<td>-<td>0 ~ 4095<td>pulse</table>
<h4 id=goal>Goal Position(116)</h4><p>Sets the desired position.</p>
<script>skip</script><p>Next paragraph.</p></article>
"""
MAP = (
    "<urlset><url><loc>"
    + DOC.rstrip("/")
    + "</loc></url><url><loc>https://docs.robotis.com/docs/systems/omy/introduction</loc></url></urlset>"
).encode()
TOOL = next(t for t in TOOLS.tools if t.name == NAME)


def call(tool, **args):
    r = asyncio.run(invoke(tool.call, NAME, args))
    assert not r.is_error, r
    Draft202012Validator(TOOL.output_schema).validate(r.structured_content)
    return r.structured_content


def no_fetch(url):
    pytest.fail(f"Unexpected network request {url}")


def docs(url):
    return MAP if url.endswith("sitemap.xml") else BODY


def test_input_and_removed_tools():
    names = {t.name for t in TOOLS.tools}
    assert len(names) == 6 and "dynamixel_device" in names
    assert names.isdisjoint(
        {
            "dynamixel_registry",
            "dynamixel_ports",
            "dynamixel_ping",
            "dynamixel_scan",
            "dynamixel_select",
            "dynamixel_select_many",
            "dynamixel_targets",
            "robotis_code",
            "robotis_sources",
            "dynamixel_table",
            "dynamixel_manual",
            "dynamixel_models",
        }
    )
    tools = Tools({}, fetch=no_fetch)
    for args in (
        {},
        {"action": "shop", "query": "  "},
        {"query": "q", "region": "invalid"},
        {"action": "table", "model": XM},
        {"action": "manual"},
        {"action": "manual", "model": XM, "query": []},
        {"action": "manual", "model": XM, "query": ["x"] * 21},
        {"action": "manual", "model": XM, "query": ["  "]},
        {"action": "manual", "model": XM, "query": ["x"], "topic": "x"},
        {"action": "models", "query": ["x"]},
        {"action": "manual", "model": XM, "catalogId": CID},
        {"action": "models", "repository": "DynamixelSDK"},
        {"action": "code", "ref": "x"},
        {"action": "code", "package": "p"},
        {"action": "code", "profile": "p"},
        {"action": "manual", "model": XM, "pinned": True},
        {"action": "manual", "sourcePath": "test"},
        {"action": "shop", "query": "x", "live": "false"},
    ):
        assert asyncio.run(invoke(tools.call, NAME, args)).is_error
        with pytest.raises(ValueError):
            tools.call(NAME, args)


def test_online_and_offline_tables_only_use_the_official_response():
    def reader(url):
        if url.endswith("sitemap.xml"):
            return MAP
        assert url == DOC
        return BODY.replace(b"116", b"300")

    tools = Tools({}, fetch=reader)
    assert call(tools, action="models", query="XM430")["models"][0]["id"] == CID
    assert call(tools, action="models", model=XM)["specifications"] == [
        {"item": "Speed", "value": "12 rpm"}
    ]
    args = {"action": "manual", "model": XM + "-R", "query": "goal_position"}
    item = call(tools, **args)["items"][0]
    assert item["address"] == 300 and item["width"] == 4 and item["memory"] == "RAM"
    tools.fetch = no_fetch
    offline = call(tools, **args, live=False)
    assert offline["origin"] == "cache" and offline["items"] == [item]

    def fail(url):
        raise OSError("offline")

    tools.fetch = fail
    with pytest.raises(OSError, match="offline"):
        tools.call(NAME, args)
    tools.fetch = lambda url: (
        MAP if url.endswith("sitemap.xml") else b"<title>Unexpected response</title>"
    )
    with pytest.raises(ValueError, match="Missing article text"):
        tools.call(NAME, args)


def test_model_discovery_uses_the_current_sitemap():
    new_id = "new_series/n999-foo"
    sitemap = MAP.replace(CID.encode(), new_id.encode())
    tools = Tools({}, fetch=docs)
    assert call(tools, action="models")["models"][0]["id"] == CID
    tools.fetch = lambda url: sitemap if url.endswith("sitemap.xml") else BODY
    assert call(tools, action="models")["models"][0]["id"] == new_id
    assert call(tools, action="manual", model="N999-FOO")["catalogId"] == new_id
    assert call(tools, action="models", live=False)["models"][0]["id"] == new_id
    assert call(tools, action="models", query="로봇")["models"] == []
    assert call(tools, action="models", query="---")["models"] == []
    for args in ({"model": XM}, {"catalogId": CID}, {"guide": "docs/systems/not-published"}):
        with pytest.raises(ValueError):
            tools.call(NAME, dict(args, action="manual"))


@pytest.mark.parametrize(
    ("slug", "label", "alias"),
    [
        ("xm430-w350", "XM430-W350-T/R", "XM430-W350-T"),
        ("xm430-w350", "XM430-W350-T/R", "XM430-W350-R"),
        ("ax-12a", "AX-12A, AX-12+", "AX-12+"),
        ("mx-64-2", "MX-64AT/AR(2.0)", "MX-64AT(2.0)"),
        ("mx-28", "MX-28T/R/AT/AR", "MX-28T/R/AT/AR"),
        ("mx-64-2", "MX-64T/R/AT/AR(2.0)", "MX-64T/R/AT/AR(2.0)"),
        ("xl320", "XL-320", "XL-320"),
        ("h42-20-s300-ra", "H42-20-S300-R(A)", "H42-20-S300-R(A)"),
    ],
)
def test_confirm_aliases_on_published_model_page(slug, label, alias):
    def reader(url):
        if url.endswith("sitemap.xml"):
            return MAP.replace(b"xm430-w350", slug.encode())
        return BODY.replace(b"XM430-W350-T/R", label.encode())

    tools = Tools({}, fetch=reader)
    result = call(tools, action="models", model=alias)
    assert result["catalogId"].endswith("/" + slug)
    assert alias in result["aliases"]
    for name in result["aliases"]:
        assert call(tools, action="manual", model=name)["catalogId"] == result["catalogId"]
    assert call(tools, action="models", query=alias)["totalMatched"] == 1


def test_unpublished_suffix_is_rejected():
    tools = Tools({}, fetch=lambda url: docs(url).replace(b"-T/R", b"-T"))
    with pytest.raises(ValueError, match="alias"):
        tools.call(NAME, {"action": "manual", "model": XM + "-R"})


def test_protocol_two_heading_cannot_advertise_a_legacy_alias():
    def reader(url):
        if url.endswith("sitemap.xml"):
            legacy = DOC.replace("xm430-w350", "mx-64").rstrip("/")
            routes = f"{legacy}</loc></url><url><loc>{legacy}-2"
            return MAP.replace(DOC.rstrip("/").encode(), routes.encode())
        if url.endswith("/mx-64-2/"):
            label = b"MX-64T/R/AT/AR(2.0)"
            return BODY.replace(b"XM430-W350-T/R", label).replace(
                b"</nav>", b"</nav><h1>MX-64AT (Protocol 2.0), MX-64AR</h1>"
            )
        return BODY.replace(b"XM430-W350-T/R", b"MX-64T/R/AT/AR").replace(b"116", b"30")

    tools = Tools({}, fetch=reader)
    result = call(tools, action="models", model="MX-64(2.0)")
    assert "MX-64AR" not in result["aliases"] and "MX-64AR(2.0)" in result["aliases"]
    for alias in result["aliases"]:
        assert call(tools, action="manual", model=alias)["items"][0]["address"] == 116
    assert call(tools, action="manual", model="MX-64AR")["items"][0]["address"] == 30


def test_rendered_manual_pagination():
    tools = Tools({}, fetch=docs)
    args = {"action": "manual", "catalogId": CID, "query": "goal_position"}
    r = call(tools, **args, lineCount=1)
    assert r["sources"][0]["url"] == DOC + "#goal"
    assert r["sourceLines"][0]["text"] == "Goal Position(116)"
    page = call(tools, **args, startLine=r["nextLine"])
    assert [line["text"] for line in page["sourceLines"]] == [
        "Sets the desired position.",
        "Next paragraph.",
    ]
    assert call(tools, action="manual", model=XM, query="nonexistent")["matched"] is False


def test_search_finds_text_outside_the_url():
    def reader(url):
        if url.endswith("sitemap.xml"):
            return MAP
        if url == DOC:
            return BODY
        raise OSError()

    tools = Tools({}, fetch=reader)
    r = call(tools, query=XM + " goal_position", limit=1)
    tools.fetch = no_fetch
    offline = call(tools, query=XM + " goal_position", limit=1, live=False)
    assert offline["origin"] == "cache" and offline["outcome"] == "partial"
    assert offline["sources"] == r["sources"]
    assert r["action"] == "search" and r["live"] and r["outcome"] == "partial"
    assert r["sources"][0]["snippet"] == "Goal Position(116)"
    shops = [s for s in r["searches"] if s["site"] not in ("docs", "github")]
    assert len(shops) == 4 and all(XM in s["url"] and "Goal" not in s["url"] for s in shops)


def test_explicit_shop_query_keeps_the_entire_product_description():
    args = {"action": "shop", "region": "korea", "query": XM + " starter kit"}
    result = asyncio.run(invoke(Tools({}, fetch=no_fetch).call, NAME, args))
    assert result.is_error
    r = result.structured_content
    assert "2 to 20" in r["searches"][0]["error"]
    assert "starter+kit" in r["searches"][0]["url"]


def test_no_network_and_explicit_cache_miss():
    tools = Tools({}, fetch=no_fetch)
    for args in [
        {"query": XM},
        {"action": "models"},
        {"action": "manual", "model": XM, "query": ["goal_position"]},
        {"action": "shop", "query": "shop"},
        {"action": "manual", "model": XM},
        {"action": "code", "query": "read"},
    ]:
        r = asyncio.run(invoke(tools.call, NAME, dict(args, live=False)))
        assert r.is_error and r.structured_content["errorCode"] == "CACHE_MISS"
        assert r.structured_content["origin"] == "unavailable"
        assert r.structured_content["sources"] == []
    with pytest.raises(ValueError):
        tools.call(NAME, {"action": "code", "repository": "outside/owner"})


def test_disk_cache_revalidation_on_every_call_and_no_stale_fallback(monkeypatch, tmp_path):
    calls = []
    modified = "Mon, 30 Sep 2024 20:00:00 GMT"

    def stream(method, url, **opts):
        calls.append(url)
        assert not opts["follow_redirects"]
        req = httpx.Request(method, url)
        if len(calls) <= 2:
            body = MAP if url.endswith("sitemap.xml") else BODY
            return httpx.Response(
                200, headers={"ETag": '"v1"', "Last-Modified": modified}, content=body, request=req
            )
        assert opts["headers"]["If-None-Match"] == '"v1"'
        assert opts["headers"]["If-Modified-Since"] == modified
        if len(calls) <= 4:
            return httpx.Response(304, request=req)
        raise httpx.ConnectError("unavailable")

    monkeypatch.setattr(
        source_cache.httpx, "stream", lambda *a, **kw: nullcontext(stream(*a, **kw))
    )
    env = {"CYCLO_SOURCE_CACHE": str(tmp_path)}
    args = {"action": "manual", "guide": "docs/systems/omy/introduction"}
    t = Tools(env)
    assert call(t, **args)["origin"] == "live"
    assert call(t, **args)["origin"] == "revalidated"
    assert len(calls) == 4
    t = Tools(env)
    assert call(t, **args, live=False)["origin"] == "cache"
    assert len(calls) == 4
    with pytest.raises(httpx.ConnectError):
        t.call(NAME, args)
    assert len(calls) == 5


def test_304_requires_a_validator(monkeypatch, tmp_path):
    def stream(method, url, **opts):
        return nullcontext(httpx.Response(304, request=httpx.Request(method, url)))

    monkeypatch.setattr(source_cache.httpx, "stream", stream)
    tools = Tools({"CYCLO_SOURCE_CACHE": str(tmp_path)})
    with pytest.raises(ValueError, match="304"):
        tools.call(NAME, {"action": "models"})


def test_extended_registers_skip_placeholders_and_keep_limits():
    body = b"""<article><table><tr><th>Address<th>Size(Byte)<th>Data Name<th>Area<th>Access<th>Min<th>Max
    <tr><td>...<td>...<td>...<td>...<td>...<td>...<td>...
    <tr><td>N/A<td>4<td>Command<td>RAM<td>W<td>1<td>2</table></article>"""
    tools = Tools({}, fetch=lambda url: MAP if url.endswith("sitemap.xml") else body)
    result = call(tools, action="manual", model=XM, limit=1.0, offset=0.0)
    assert result["omittedEllipsisRows"] == 1
    assert result["items"] == [
        {
            "name": "Command",
            "address": "N/A",
            "width": 4,
            "memory": "RAM",
            "access": "W",
            "min": "1",
            "max": "2",
        }
    ]


def test_batch_manual_combines_rows_with_their_own_sections():
    requests = []
    body = BODY.replace(
        b"pulse</table>",
        b"""pulse<tr><td>132<td>4<td><a href=#present>Present Position</a><td>R<td>-<td>-<td>pulse</table>""",
    ).replace(
        b"</article>",
        b"""<table><tr><th>Mode<th>Range<th>Unit<tr><td>Extended<td>-100 ~ 100<td>0.088 [deg/pulse]</table>
        <p>Reset on reboot.</p><h4 id=present>Present Position(132)</h4>
        <p>Reports the current position.</p><h4 id=other>Another heading</h4></article>""",
    )

    def read(url):
        requests.append(url)
        return MAP if url.endswith("sitemap.xml") else body

    tools = Tools({}, fetch=read)
    result = call(
        tools,
        action="manual",
        model=XM,
        query=["goal_position", "Present Position", "Specifications", "absent"],
    )
    assert requests == ["https://docs.robotis.com/sitemap.xml", DOC]
    assert result["model"] == XM and result["catalogId"] == CID
    assert [t["kind"] for t in result["topics"]] == ["register", "register", "text", "missing"]
    assert result["topics"][2]["anchor"] == "specifications" and result["missing"] == ["absent"]
    goal, present = result["items"]
    assert goal["address"] == 116 and goal["access"] == "RW" and goal["anchor"] == "goal"
    assert goal["description"] == "Sets the desired position."
    assert [line["text"] for line in goal["section"]["sourceLines"]][-2:] == [
        "Extended | -100 ~ 100 | 0.088 [deg/pulse]",
        "Reset on reboot.",
    ]
    assert present["address"] == 132 and present["anchor"] == "present"
    assert [line["text"] for line in present["section"]["sourceLines"]] == [
        "Present Position(132)",
        "Reports the current position.",
    ]
    tools.fetch = no_fetch
    page = call(tools, action="manual", catalogId=CID, live=False, limit=1)
    assert page["toc"][0]["title"] == "Specifications"
    assert page["nextOffset"] == 1 and page["totalMatched"] == 2
    page = call(tools, action="manual", model=XM, live=False, limit=1, offset=1)
    assert [i["name"] for i in page["items"]] == ["Present Position"]


def test_exact_register_heading_and_shared_sections():
    body = b"""<article><table><tr><th>Address<th>Data Name<th>Access
        <tr><td>122<td>Moving<td>R<tr><td>123<td>Moving Status<td>R
        <tr><td>596<td><a href=#both>Goal Position</a><td>RW
        <tr><td>611<td><a href=#both>Present Position</a><td>R</table>
        <h4 id=status>Moving Status(123)</h4><p>Other.</p>
        <h4 id=moving>Moving (122)</h4><p>Motion.</p>
        <h4 id=both>Goal Position(596), Present Position(611)</h4><p>Shared.</p></article>"""
    tools = Tools({}, fetch=lambda url: MAP if url.endswith("sitemap.xml") else body)
    result = call(tools, action="manual", model=XM, query="Moving")
    assert result["totalMatched"] == 1 and result["items"][0]["anchor"] == "moving"
    assert [r["text"] for r in result["sourceLines"]] == ["Moving (122)", "Motion."]
    shared = call(tools, action="manual", model=XM, query=["goal_position", "present_position"])
    assert [r["address"] for r in shared["items"]] == [596, 611]
    assert all(item["description"] == "Shared." for item in shared["items"])


def test_manual_continuation_and_detail_are_bounded_by_section():
    body = BODY.replace(b"</article>", b"<p>More.</p>" * 25 + b"<h4>Next topic</h4></article>")
    tools = Tools({}, fetch=lambda url: MAP if url.endswith("sitemap.xml") else body)
    args = {"action": "manual", "model": XM, "topic": "Goal Position"}
    compact = call(tools, **args)
    section = compact["items"][0]["section"]
    assert "rawCells" not in compact["items"][0]
    assert section["nextLine"] == compact["nextLine"]
    remaining = call(tools, **args, startLine=section["nextLine"])
    full = call(tools, **args, detail="full")
    assert full["items"][0]["rawCells"]["address"] == "116"
    assert compact["sourceLines"] + remaining["sourceLines"] == full["sourceLines"]
    assert full["nextLine"] is None and full["sourceLines"][-1]["text"] == "More."


def test_guide_without_control_table():
    body = b"<article><h2 id=setup>Setup</h2><p>Connect the cable.</p></article>"
    tools = Tools({}, fetch=lambda url: MAP if url.endswith("sitemap.xml") else body)
    result = call(tools, action="manual", guide="docs/systems/omy/introduction", query="setup")
    assert result["items"] == [] and result["matched"]
    assert result["sourceLines"][-1]["text"] == "Connect the cable."


def test_array_default_limit_and_explicit_pagination():
    names = [f"Register {i}" for i in range(20)]
    rows = "".join(f"<tr><td>{i}<td>{name}<td>R" for i, name in enumerate(names))
    body = (
        f"<article><table><tr><th>Address<th>Data Name<th>Access{rows}</table></article>".encode()
    )
    tools = Tools({}, fetch=lambda url: MAP if url.endswith("sitemap.xml") else body)
    args = {"action": "manual", "catalogId": CID, "query": names}
    result = call(tools, **args)
    assert [r["name"] for r in result["items"]] == names
    assert not result["missing"]
    result = call(tools, **args, limit=3, offset=1)
    assert result["nextOffset"] == 4 and [r["name"] for r in result["items"]] == names[1:4]


def test_empty_normalized_terms_do_not_match_the_first_heading():
    tools = Tools({}, fetch=docs)
    single = call(tools, action="manual", model=XM, query="___")
    assert not single["matched"] and single["sourceLines"] == [] and single["items"] == []
    batch = call(tools, action="manual", model=XM, query=["___", "goal_position"])
    assert batch["missing"] == ["___"]


@pytest.mark.parametrize("query", ["goal_position", ["goal_position", "Specifications"]])
def test_past_end_never_restarts_a_section(query):
    tools = Tools({}, fetch=docs)
    result = call(tools, action="manual", model=XM, query=query, startLine=999999)
    assert not result["matched"]
    assert result["items"][0]["section"] == {"sourceLines": [], "nextLine": None}
    if isinstance(query, list):
        assert result["topics"][1]["sourceLines"] == []
        assert result["topics"][1]["nextLine"] is None
    else:
        assert result["sourceLines"] == [] and result["nextLine"] is None
