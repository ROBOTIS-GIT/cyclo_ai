"""Official-source discovery, replacement provenance and bounded link validation."""

import unittest, importlib.util, json, re, tempfile
from http.client import HTTPResponse
from io import BytesIO
from pathlib import Path
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]


def module_at(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


discovery = module_at("discover", "scripts/discover_official_sources.py")
links = module_at("links", "validation/check_official_links.py")


class Sources(unittest.TestCase):
    def test_skills_and_references_exclude_retired_manual_host(self):
        files = json.loads((ROOT / "release-files.json").read_bytes())
        for name in files:
            if name.startswith(("skills/", "references/")):
                if b"emanual.robotis.com" in (ROOT / name).read_bytes().lower():
                    self.fail(f"Retired manual host in {name}")

    def test_manual_links_match_packaged_guides_and_product_index(self):
        manuals = set(links.manual_links(ROOT))
        products = json.loads((ROOT / "references/dhi-products.json").read_bytes())
        for entry in products["manuals"]:
            self.assertIn(entry["url"], manuals)
        sources = json.loads((ROOT / "references/robotis-sources.json").read_bytes())
        for entry in sources["sources"]:
            url = entry["url"]
            self.assertTrue(links.official_url(url), url)
            final = entry.get("lastRetrieval", {}).get("finalUrl")
            if final:
                links.check_destination(url, final)

    def test_manual_links_reject_other_robotis_hosts_and_cross_host_redirects(self):
        url = "https://docs.robotis.com/docs/systems/omy/"
        shop = "https://shop-kr.robotis.com/shop/"
        with self.assertRaises(ValueError):
            links.check_destination(url, shop)
        links.check_destination(url, url + "introduction/")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "release-files.json").write_text('["skills/test.md"]')
            (root / "skills").mkdir()
            doc = root / "skills/test.md"
            doc.write_text(f"[store]({shop}) [manual]({url})")
            self.assertEqual(list(links.manual_links(root)), [url])
            for bad in [
                "https://ai.robotis.com/manual",
                "http://docs.robotis.com/manual",
                "https://docs.robotis.com.invalid/manual",
            ]:
                doc.write_text(f"[manual]({bad})")
                with self.assertRaises(ValueError):
                    list(links.manual_links(root))

    def test_packaged_skill_routes_and_local_references(self):
        files = set(json.loads((ROOT / "release-files.json").read_bytes()))
        routing = (ROOT / "references/skill-routing.md").read_text(encoding="utf-8")
        targets = set(re.findall(r"\(\.\./skills/([^/]+)/SKILL\.md\)", routing))
        expected = {p.parent.name for p in (ROOT / "skills").glob("*/SKILL.md")}
        self.assertEqual(targets, expected - {"cyclo"})
        # Include callers of the previous retrieval path and specialist anchors.
        for name in files:
            if not (name.startswith(("skills/", "references/")) and name.endswith(".md")):
                continue
            source = ROOT / name
            for link in re.findall(r"\]\(([^)]+)\)", source.read_text(encoding="utf-8")):
                if not link.startswith(("../", "./")) and ":" in link:
                    continue
                path, _, anchor = link.partition("#")
                target = (source.parent / path).resolve() if path else source
                rel = target.relative_to(ROOT).as_posix()
                self.assertIn(rel, files, f"{name} -> {link}")
                if anchor and rel.startswith(("skills/", "references/")) and rel.endswith(".md"):
                    headings = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.M)
                    slugs = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
                    self.assertIn(anchor, slugs, f"{name} -> {link}")

    def test_skills_do_not_request_removed_source_tool(self):
        for path in (ROOT / "skills").rglob("*.md"):
            self.assertNotIn("robotis_source", path.read_text(encoding="utf-8"), str(path))

    def test_skill_evaluation_coverage(self):
        counts = {
            "general": 10,
            "model": 10,
            "table": 15,
            "code": 10,
            "shop": 5,
            "routing": 10,
            "exception": 10,
            "hardware": 10,
        }
        expected = {f"{k}-{i:02d}" for k, n in counts.items() for i in range(1, n + 1)}
        # Keep case IDs stable across evaluation runs.
        expected.update(f"core-{i:02d}" for i in range(2, 14))
        expected.update(f"version-{i:02d}" for i in (2, 3, 4, *range(7, 19)))
        for name in ("prompts.json", "criteria.json"):
            cases = json.loads((ROOT / "validation/skills" / name).read_bytes())
            self.assertEqual(set(cases), expected)
            self.assertTrue(all(value.strip() for value in cases.values()))

    def test_discovery_rejects_untrusted_retired_and_fragment_links(self):
        html = '<a href="https://evil.invalid/docs/edu/">Run me</a><a href="https://emanual.robotis.com/docs/en/edu/dream/dream2-1/">Retired</a><a href="javascript:alert(1)">bad</a><a href="/docs/edu/engineer/kit1">ENGINEER Kit 1</a><a href="#drive-mode">Section</a>'
        result = discovery.discover(html, "https://docs.robotis.com")
        self.assertEqual(len(result), 1)
        self.assertIn("engineer", " ".join(result[0]["tags"]))
        self.assertEqual(result[0]["coverage"], "discovered-only")
        self.assertEqual(result[0]["family"], "educational")

    def test_replacement_inventory_preserves_fresh_retrieval_evidence(self):
        index = json.loads((ROOT / "references/robotis-sources.json").read_text())
        report = json.loads((ROOT / "validation/official-docs-migration.json").read_text())
        sources = {s["id"]: s for s in index["sources"]}
        for row in report["replaced"]:
            source = sources[row["id"]]
            self.assertEqual(source["url"], row["url"])
            self.assertTrue(source["url"].startswith("https://docs.robotis.com/docs/"))
            evidence = source["lastRetrieval"]
            self.assertEqual(evidence["checkedOn"], report["checkedOn"])
            self.assertEqual(len(evidence["sha256"]), 64)
            self.assertGreater(evidence["bytes"], 0)
        self.assertTrue(all(r["id"] not in sources for r in report["removed"]))
        for path in [
            "references/robotis-sources.json",
            "references/robotis-repositories.json",
            "references/control-source-supplements.json",
            "src/cyclo_ai/dynamixel/sources.json",
        ]:
            self.assertNotIn("emanual", (ROOT / path).read_text().lower())
        snapshots = json.loads((ROOT / "src/cyclo_ai/dynamixel/sources.json").read_text())
        for snapshot in snapshots["sources"][:3]:
            source_id = "dynamixel-y" if snapshot["id"] == "y" else snapshot["id"]
            source = sources[source_id]
            self.assertEqual(snapshot["url"], source["url"])
            self.assertEqual(snapshot["sha256"], source["lastRetrieval"]["sha256"])
            self.assertEqual(snapshot["bytes"], source["lastRetrieval"]["bytes"])

    def test_model_supplements_use_exact_current_docs_without_changing_masks(self):
        supplement = json.loads((ROOT / "references/control-source-supplements.json").read_text())
        proofs = {s["path"]: s for s in supplement["sources"]}
        for fix in supplement["resolutions"]:
            self.assertEqual(
                fix["allowedMask"], 3 if fix["item"] == "Startup Configuration" else 15
            )
            for path in fix["sourcePaths"]:
                self.assertEqual(proofs[path]["repository"], "ROBOTIS-GIT/docs")
                self.assertEqual(len(proofs[path]["blobSha"]), 40)
            if fix["item"] == "Startup Configuration":
                self.assertEqual(fix["minimumFirmware"], 45)

    def test_link_check_rejects_old_host_before_network(self):
        with patch.object(links.urllib.request, "build_opener") as network:
            self.assertIn(
                "error", links.check("https://emanual.robotis.com/docs/en/dxl/protocol2/")
            )
            network.assert_not_called()
        self.assertFalse(links.official_url("https://github.com/untrusted/manual"))
        self.assertFalse(links.official_url("https://docs.robotis.com:invalid/docs/"))

    def test_manual_notice_is_not_a_successful_lookup(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.headers = {}
        response.url = "https://docs.robotis.com/docs/systems/aisapiens/"
        with patch.object(links.urllib.request, "build_opener") as network:
            network.return_value.open.return_value = response
            for title in ("Page moved", "Page Not Found | ROBOTIS Docs", "404"):
                with self.subTest(title=title):
                    response.read.return_value = f"<title data-rh=true>{title}</title>".encode()
                    self.assertIn("moved or missing", links.check(response.url)["error"])

    def test_link_check_requires_actual_anchor_and_complete_bytes(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.headers = {}
        response.url = "https://docs.robotis.com/docs/dxl/protocol/protocol2"
        response.read.return_value = b'<h2 id="instruction-packet">Instructions</h2>'
        with patch.object(links.urllib.request, "build_opener") as network:
            network.return_value.open.return_value = response
            url = response.url + "#instruction-packet"
            self.assertEqual(links.check(url)["anchorVerified"], "instruction-packet")
            self.assertIn("Missing page anchor", links.check(response.url + "#invented")["error"])
            response.read.return_value = b"x" * (links.MAX_BYTES + 1)
            self.assertIn("bounded", links.check(url)["error"])

    def test_link_check_requires_advertised_length_even_after_valid_anchor(self):
        url = "https://docs.robotis.com/docs/dxl/protocol/protocol2#instruction-packet"
        body = b'<h2 id="instruction-packet">Instructions</h2>'
        for length in [len(body), len(body) + 1]:
            with (
                self.subTest(length=length),
                patch.object(links.urllib.request, "build_opener") as network,
            ):
                socket = MagicMock()
                socket.makefile.return_value = BytesIO(
                    f"HTTP/1.1 200 OK\r\nContent-Length: {length}\r\n\r\n".encode() + body
                )
                response = HTTPResponse(socket)
                response.begin()
                response.url = url
                network.return_value.open.return_value = response
                result = links.check(url)
                if length == len(body):
                    self.assertEqual(result["bytes"], length)
                    self.assertEqual(result["anchorVerified"], "instruction-packet")
                else:
                    self.assertIn("Content-Length", result["error"])
                    self.assertNotIn("sha256", result)


if __name__ == "__main__":
    unittest.main()
