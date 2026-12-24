"""Check the source inventory and simulate GitHub responses offline."""

import importlib.util
import json
import re
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("checker", ROOT / "scripts/check_skill_sources.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)

BASE = "a" * 40
HEAD = "b" * 40
SOURCE = {
    "repository": "ROBOTIS-GIT/ai_worker",
    "branch": "feature/bringup",
    "baselineCommit": BASE,
    "watchPaths": ["README.md", "ffw_bringup/"],
    "skills": ["ai-worker", "ai-worker-control"],
}


@pytest.fixture
def manifest():
    return json.loads((ROOT / "references/skill-sources.json").read_bytes())


def test_inventory_covers_product_skills(manifest):
    checker.validate(manifest)
    skills = {
        path.parent.name
        for path in (ROOT / "skills").glob("*/SKILL.md")
        if path.parent.name.startswith(("ai-sapiens-", "ai-worker", "omx", "omy"))
    }
    assert len(skills) == 24
    sources = manifest["sources"]
    assert {s for row in sources for s in row["skills"]} == skills
    by_ref = {(row["repository"], row["branch"]): set(row["skills"]) for row in sources}
    assert by_ref["ROBOTIS-GIT/docs", "main"] == skills
    assert "ai-sapiens-control" in by_ref["ROBOTIS-GIT/ai_sapiens", "main"]
    for branch in ("main", "jazzy"):
        assert "ai-worker-control" in by_ref["ROBOTIS-GIT/ai_worker", branch]
        assert {"omx-control", "omy-control"} <= by_ref["ROBOTIS-GIT/open_manipulator", branch]


@pytest.mark.parametrize(
    "invalid",
    [
        {"repository": "https://example.org/repo"},
        {"branch": ""},
        {"baselineCommit": "abc123"},
        {"watchPaths": []},
        {"watchPaths": ["../outside"]},
        {"skills": ["missing-skill"]},
    ],
)
def test_invalid_source(manifest, invalid):
    manifest["sources"][0].update(invalid)
    with pytest.raises(ValueError):
        checker.validate(manifest)


def test_duplicate_source(manifest):
    manifest["sources"].append(manifest["sources"][0])
    with pytest.raises(ValueError):
        checker.validate(manifest)


@pytest.mark.parametrize(
    "rules",
    [
        [],
        {},
        [{"paths": ["README.md"], "skills": ["omx"]}],
        [{"paths": ["docusaurus/src/../"], "skills": ["omx"]}],
        [{"paths": ["docusaurus/src/"], "skills": []}],
        [{"paths": ["docusaurus/src/"], "skills": ["missing"]}],
        [{"paths": ["docusaurus/src/"], "skills": ["omx"], "typo": True}],
        [
            {"paths": ["docusaurus/src/"], "skills": ["omx"]},
            {"paths": ["docusaurus/src/"], "skills": ["omy"]},
        ],
    ],
)
def test_invalid_path_skills(manifest, rules):
    manifest["sources"][0]["pathSkills"] = rules
    with pytest.raises(ValueError):
        checker.validate(manifest)


def test_missing_skill_stops_live_check_before_fetch(manifest, tmp_path):
    for source in manifest["sources"]:
        if "omx-control" in source["skills"]:
            source["skills"].remove("omx-control")
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with patch.object(checker, "MANIFEST", path), patch.object(checker, "fetch_github") as fetch:
        assert checker.main(["--live"]) == 2
        fetch.assert_not_called()


def test_offline_cli_validates_without_fetching(tmp_path, manifest):
    output = tmp_path / "report.json"
    with patch.object(checker, "fetch_github") as fetch:
        assert checker.main(["--output", str(output)]) == 0
        fetch.assert_not_called()
    report = json.loads(output.read_bytes())
    assert report["live"] is False
    assert report["counts"] == {"validated": len(manifest["sources"])}
    assert report["affectedSkills"] == []


def test_unchanged_head_skips_compare():
    fetch = Mock(return_value={"commit": {"sha": BASE}})
    result = checker.check_source(SOURCE, fetch)
    fetch.assert_called_once_with("/repos/ROBOTIS-GIT/ai_worker/branches/feature%2Fbringup")
    assert result["status"] == "unchanged"
    assert result["headCommit"] == BASE


@pytest.mark.parametrize(
    "file, expected",
    [
        ({"filename": "README.md"}, "changed"),
        ({"filename": "ffw_bringup/launch/test.py"}, "changed"),
        (
            {"filename": "guide.md", "previous_filename": "README.md", "status": "renamed"},
            "changed",
        ),
        ({"filename": "README.md.bak"}, "unrelated"),
        ({"filename": "ffw_bringup_old/test.py"}, "unrelated"),
    ],
)
def test_compare_uses_pinned_commits_and_watched_paths(file, expected):
    fetch = Mock(side_effect=[{"commit": {"sha": HEAD}}, {"status": "ahead", "files": [file]}])
    result = checker.check_source(SOURCE, fetch)
    fetch.assert_called_with(f"/repos/ROBOTIS-GIT/ai_worker/compare/{BASE}...{HEAD}")
    assert result["status"] == expected
    matched = file.get("previous_filename", file["filename"])
    assert result["files"] == ([matched] if expected == "changed" else [])
    assert result["affectedSkills"] == (SOURCE["skills"] if expected == "changed" else [])


def changed_files(manifest, repo, *files, branch="main"):
    source = next(
        row
        for row in manifest["sources"]
        if row["repository"] == f"ROBOTIS-GIT/{repo}" and row["branch"] == branch
    )
    fetch = Mock(side_effect=[{"commit": {"sha": HEAD}}, {"status": "ahead", "files": list(files)}])
    result = checker.check_source(source, fetch)
    assert fetch.call_count == 2
    return result


@pytest.mark.parametrize(
    "path, product",
    [
        ("docs/systems/aisapiens/development_guide/ssh.mdx", "ai-sapiens"),
        ("docs/systems/aiworker/quick_start_guide/bringup.mdx", "ai-worker"),
        ("docs/systems/omy/quick_start_guide/setup_software.mdx", "omy"),
        ("docs/systems/omx/introduction.mdx", "omx"),
        ("sidebars/omx.ts", "omx"),
        ("src/components/OmyNetworkDiagram/index.tsx", "omy"),
    ],
)
def test_product_manual_changes_stay_with_the_product(manifest, path, product):
    result = changed_files(manifest, "docs", {"filename": f"docusaurus/{path}"})
    assert result["affectedSkills"] == [s for s in result["skills"] if s.startswith(product)]


@pytest.mark.parametrize(
    "path",
    [
        "omx-assembly/src/screw-caution.mjs",
        "omx-assembly/public/models/leader.json",
        "src/components/OmxAssemblyGuide/index.tsx",
        "docs/systems/omx/quick_start_guide/assembly_guide.mdx",
    ],
)
def test_omx_assembly_changes(manifest, path):
    result = changed_files(manifest, "docs", {"filename": f"docusaurus/{path}"})
    assert result["affectedSkills"] == ["omx", "omx-setup"]


def test_rename_and_shared_changes(manifest):
    old = "docusaurus/docs/systems/omy/introduction.mdx"
    new = "docusaurus/docs/systems/omx/introduction.mdx"
    rename = {"filename": new, "previous_filename": old, "status": "renamed"}
    result = changed_files(manifest, "docs", rename, {"filename": new})
    assert result["files"] == sorted([old, new])
    assert result["affectedSkills"] == [s for s in result["skills"] if s.startswith("om")]
    common = {"filename": "docusaurus/docusaurus.config.ts"}
    result = changed_files(manifest, "docs", rename, common)
    assert result["affectedSkills"] == result["skills"]
    result = changed_files(manifest, "docs", rename, {})
    assert result["status"] == "unknown"
    assert result["affectedSkills"] == result["skills"]


@pytest.mark.parametrize("repo", ["cyclo_lab", "cyclo_mjlab"])
@pytest.mark.parametrize("converter", ["csv_to_npz.py", "soma_retargeter_csv_converter.py"])
def test_motion_converters_include_indirect_consumers(manifest, repo, converter):
    result = changed_files(manifest, repo, {"filename": f"scripts/tools/motion/{converter}"})
    assert "ai-sapiens-motion-sources" in result["affectedSkills"]
    assert "ai-sapiens-video-mimic" in result["affectedSkills"]
    assert all(skill.startswith("ai-sapiens-") for skill in result["affectedSkills"])


@pytest.mark.parametrize(
    "repo, path",
    [
        ("cyclo_lab", "scripts/reinforcement_learning/rsl_rl/play.py"),
        ("cyclo_lab", "source/cyclo_lab/cyclo_lab/manager_based/mimic/__init__.py"),
        ("cyclo_mjlab", "scripts/reinforcement_learning/play.py"),
    ],
)
def test_task_and_runner_changes_reach_diagnostics(manifest, repo, path):
    result = changed_files(manifest, repo, {"filename": path})
    assert {"ai-sapiens-diagnostics", "ai-sapiens-walking"} <= set(result["affectedSkills"])


@pytest.mark.parametrize(
    "path, prefix",
    [
        ("kas/omy.yml", "omy"),
        ("meta-cyclo-omy/conf/layer.conf", "omy"),
        ("kas/aisapiens-k1.yml", "ai-sapiens-"),
    ],
)
def test_image_changes_stay_with_the_product(manifest, path, prefix):
    result = changed_files(manifest, "cyclo_os", {"filename": path})
    assert result["affectedSkills"] == [s for s in result["skills"] if s.startswith(prefix)]
    common = changed_files(manifest, "cyclo_os", {"filename": "kas/include/base.yml"})
    assert common["affectedSkills"] == common["skills"]


@pytest.mark.parametrize(
    "repo, branch, path, prefix",
    [
        ("open_manipulator", "main", "open_manipulator_bringup/launch/omx_ai.launch.py", "omx"),
        ("open_manipulator", "jazzy", "open_manipulator_bringup/launch/omy_ai.launch.py", "omy"),
        ("robotis_mujoco_menagerie", "main", "robotis_ffw/scene.xml", "ai-worker"),
        ("mujoco_menagerie", "feature-add-robotis-robots", "robotis_omy/scene.xml", "omy"),
    ],
)
def test_product_launches_and_models(manifest, repo, branch, path, prefix):
    result = changed_files(manifest, repo, {"filename": path}, branch=branch)
    assert result["affectedSkills"] == [s for s in result["skills"] if s.startswith(prefix)]


@pytest.mark.parametrize(
    "comparison",
    [
        {"status": "ahead", "files": []},
        {"status": "ahead", "files": [{}]},
        {"status": "ahead", "files": [{"filename": "a", "status": "renamed"}]},
        {"status": "ahead", "files": [{"filename": "a"}], "truncated": True},
        {"status": "ahead", "files": [{"filename": f"a/{i}"} for i in range(300)]},
        {"status": "diverged", "files": [{"filename": "a"}]},
        {"message": "Not Found"},
        TimeoutError(),
    ],
)
def test_incomplete_comparison_is_unknown(comparison):
    fetch = Mock(side_effect=[{"commit": {"sha": HEAD}}, comparison])
    result = checker.check_source(SOURCE, fetch)
    assert result["status"] == "unknown"
    assert result["error"]
    assert result["affectedSkills"] == SOURCE["skills"]


@pytest.mark.parametrize("flags, code", [([], 0), (["--fail-on-change"], 1)])
def test_live_cli_reports_whole_repository_changes(tmp_path, flags, code):
    def fetch(path, *, timeout):
        assert 0 < timeout <= 12
        if "/branches/" in path:
            return {"commit": {"sha": HEAD}}
        return {"status": "ahead", "files": [{"filename": "new/file"}]}

    output = tmp_path / "report.json"
    with patch.object(checker, "fetch_github", fetch):
        assert checker.main(["--live", "--output", str(output), *flags]) == code
    report = json.loads(output.read_bytes())
    assert report["counts"]["changed"] > 0
    assert report["counts"]["unrelated"] > 0
    assert "ai-worker-control" in report["affectedSkills"]
    assert len(report["affectedSkills"]) == len(set(report["affectedSkills"]))


def test_live_cli_reports_api_failure_without_secrets(tmp_path, capsys, monkeypatch):
    secret = "private-test-token"
    monkeypatch.setenv("GITHUB_TOKEN", secret)
    output = tmp_path / "report.json"
    with patch.object(checker, "build_opener") as opener:
        opener.return_value.open.side_effect = HTTPError(
            "https://api.github.com", 403, secret, {}, None
        )
        assert checker.main(["--live", "--output", str(output)]) == 2
    stdout, stderr = capsys.readouterr()
    data = output.read_text(encoding="utf-8")
    assert secret not in data + stdout + stderr
    report = json.loads(data)
    assert report["counts"]["unknown"] == len(report["sources"]) > 0
    assert "403" in report["sources"][0]["error"]


def test_deadline_stops_before_compare_and_preserves_changes(tmp_path, manifest):
    output = tmp_path / "report.json"
    watched = manifest["sources"][0]["watchPaths"][0]
    filename = watched.lstrip("/") + "guide.md" if watched.endswith("/") else watched
    elapsed = 0
    timeouts = []

    def fetch(path, *, timeout):
        nonlocal elapsed
        timeouts.append(timeout)
        elapsed += 7
        if "/branches/" in path:
            return {"commit": {"sha": HEAD}}
        return {"status": "ahead", "files": [{"filename": filename}]}

    with (
        patch.object(checker, "monotonic", lambda: elapsed),
        patch.object(checker, "fetch_github", fetch),
    ):
        assert (
            checker.main(
                ["--live", "--fail-on-change", "--budget-seconds", "21", "--output", str(output)]
            )
            == 2
        )
    assert timeouts == [12, 12, 7]
    report = json.loads(output.read_bytes())
    assert report["counts"] == {"changed": 1, "unknown": len(manifest["sources"]) - 1}
    assert report["sources"][0]["files"] == [filename]
    assert report["sources"][1]["headCommit"] == HEAD
    for item in report["sources"][1:]:
        assert "budget" in item["error"]
        assert item["affectedSkills"] == item["skills"]


def test_interrupted_check_leaves_complete_snapshot(tmp_path, manifest):
    output = tmp_path / "report.json"
    first = manifest["sources"][0]
    with (
        patch.object(
            checker,
            "fetch_github",
            side_effect=[{"commit": {"sha": first["baselineCommit"]}}, KeyboardInterrupt()],
        ),
        pytest.raises(KeyboardInterrupt),
    ):
        checker.main(["--live", "--output", str(output)])
    report = json.loads(output.read_bytes())
    assert report["counts"] == {"unchanged": 1, "unknown": len(manifest["sources"]) - 1}
    assert report["sources"][0]["headCommit"] == first["baselineCommit"]
    assert all(item["error"] for item in report["sources"][1:])
    assert list(tmp_path.iterdir()) == [output]


def test_failed_report_replacement_preserves_previous_result(tmp_path):
    output = tmp_path / "report.json"
    checker.save_report(output, {"completed": 1})
    with patch.object(Path, "replace", side_effect=OSError()), pytest.raises(OSError):
        checker.save_report(output, {"completed": 2})
    assert json.loads(output.read_bytes()) == {"completed": 1}
    assert list(tmp_path.iterdir()) == [output]


def test_live_output_cannot_replace_manifest(tmp_path):
    path = tmp_path / "manifest.json"
    original = checker.MANIFEST.read_bytes()
    path.write_bytes(original)
    with patch.object(checker, "MANIFEST", path), patch.object(checker, "fetch_github") as fetch:
        assert checker.main(["--live", "--output", str(path)]) == 2
        fetch.assert_not_called()
    assert path.read_bytes() == original


def test_product_skills_link_to_version_and_repository_guides(manifest):
    names = {name for source in manifest["sources"] for name in source["skills"]}
    for name in names:
        skill = ROOT / "skills" / name / "SKILL.md"
        text = skill.read_text(encoding="utf-8")
        assert "](../../references/source-resolution.md)" in text, name
        product = next(p for p in ("ai-sapiens", "ai-worker", "omy", "omx") if name.startswith(p))
        section = "ai-sapiens-k1" if product == "ai-sapiens" else product
        assert f"](../../references/product-repositories.md#{section})" in text, name


def test_k1_training_versions_share_one_guide():
    records = json.loads((ROOT / "references/compatibility.json").read_bytes())
    guide = ROOT / "skills/ai-sapiens-walking/references/training.md"
    assert guide.is_file()
    for skill in (
        ROOT / "skills/robotis-integrate/SKILL.md",
        ROOT / "skills/robotis-integrate/references/source-analysis.md",
        ROOT / "skills/ai-sapiens-walking/SKILL.md",
    ):
        text = skill.read_text(encoding="utf-8")
        links = re.findall(r"\]\(([^)]+training\.md)\)", text)
        assert guide in {(skill.parent / link).resolve() for link in links}
        assert "Treat Isaac Sim 6/Newton branches as experimental" not in text
    older = [r for r in records["records"] if r["package"].startswith("Cyclo ")]
    assert older and all(r.get("historical") is True for r in older)


def test_walking_comparisons_do_not_require_a_backend_choice():
    skill = ROOT / "skills/ai-sapiens-walking/SKILL.md"
    text = skill.read_text(encoding="utf-8")
    assert "Answer comparisons and routing questions directly" in text
    assert "only when preparing training and the choice is still open" in text


def test_robotis_repository_guide_matches_public_inventory(manifest):
    refs = ROOT / "references"
    inventory = json.loads((refs / "robotis-repositories.json").read_bytes())
    public = {repo["html_url"] for repo in inventory["repositories"]}
    guide = (refs / "product-repositories.md").read_text(encoding="utf-8")
    linked = set(re.findall(r"https://github\.com/ROBOTIS-GIT/[\w.-]+", guide))
    tracked = {
        "https://github.com/" + row["repository"]
        for row in manifest["sources"]
        if row["repository"].startswith("ROBOTIS-GIT/")
    }
    assert linked == tracked
    assert tracked <= public


@pytest.mark.parametrize(
    "repository,branch,skill",
    [
        ("cyclo_firmware", "main", "ai-sapiens-diagnostics"),
        ("edgetx", "feature-k1-edgetx", "ai-sapiens-operation"),
        ("blinkmimic", "feature-cyclo-native", "ai-sapiens-video-mimic"),
        ("robotis_hand", "jazzy", "ai-worker-teleop"),
        ("Lakibeam_ROS2_Driver", "jazzy", "ai-worker-setup"),
        ("Isaac-GR00T-n1.7", "main", "ai-worker-learning"),
        ("cyclo_os", "main", "omy-setup"),
        ("cyclo_lab", "main", "omy-learning"),
        ("robotis_interfaces", "jazzy", "omy-control"),
        ("OpenRB-150", "master", "omx-setup"),
        ("lerobot", "feature-omx-native", "omx-teleop"),
        ("robotis_mujoco_menagerie", "main", "omx-control"),
    ],
)
def test_product_dependency_routes(manifest, repository, branch, skill):
    assert any(
        row["repository"] == f"ROBOTIS-GIT/{repository}"
        and row["branch"] == branch
        and skill in row["skills"]
        for row in manifest["sources"]
    )


def test_product_repository_links_are_tracked(manifest):
    sources = manifest["sources"]
    for name in {skill for source in sources for skill in source["skills"]}:
        tracked = {row["repository"] for row in sources if name in row["skills"]}
        for path in (ROOT / "skills" / name).rglob("*.md"):
            links = re.findall(
                r"https://github\.com/([\w-]+/[\w.-]+)", path.read_text(encoding="utf-8")
            )
            for link in links:
                assert link.removesuffix(".git") in tracked, (path, link)
