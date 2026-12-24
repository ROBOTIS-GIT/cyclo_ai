import hashlib

import pytest

from cyclo_ai import knowledge as k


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
    with pytest.raises(ValueError, match="reader"):
        read(args)
    monkeypatch.setitem(meta, "blobSha", blob)
    for bad in (b"changed", b"x" * (k.LIMIT + 1)):
        with pytest.raises(ValueError):
            read(args, lambda url, bad=bad: bad)
    with pytest.raises(ValueError):
        read(dict(args, **invalid), lambda url: pytest.fail("unexpected fetch"))
    r = read(args, lambda url: data)
    assert r["sourceLines" if manual else "lines"] == [dict(line=2, text="# original")]
    assert r["nextLine"] == 3
