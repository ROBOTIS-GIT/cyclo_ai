"""Exercise the refresh workflow without credentials, network access or real commits."""

import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import publish_skill_update as publish
import skill_update as update

HEAD = "a" * 40
FILE = "docusaurus/omx-assembly/public/models/follower.json"
DOC = "skills/omx/SKILL.md"
REPO = "owner/project"
SOURCE = "ROBOTIS-GIT/docs"
FIRMWARE = "ROBOTIS-GIT/cyclo_firmware"
EEPROM = "libs/stm32_eeprom/src/stm32_eeprom.c"
BASE = "b" * 40
TREE = "c" * 40


@pytest.fixture
def scenario(tmp_path, monkeypatch):
    manifest = json.loads((ROOT / update.INVENTORY).read_bytes())
    docs = next(s for s in manifest["sources"] if s["repository"] == "ROBOTIS-GIT/docs")
    report = update.checker.build_report(manifest)
    report.update(live=True, checkedAt="2027-01-04T00:00:00+00:00")
    for row in report["sources"]:
        row.update(status="unchanged", headCommit=row["baselineCommit"])
        if row["repository"] == docs["repository"]:
            row.update(
                status="changed", headCommit=HEAD, files=[FILE], affectedSkills=["omx", "omx-setup"]
            )
    proposal = {
        "decision": "update",
        "reason": "The assembly instructions changed.",
        "edits": [{"path": DOC, "before": "# OMX\n", "after": "# OMX guide\n"}],
    }
    for path in (DOC, "release-files.json", update.INVENTORY):
        (tmp_path / path).parent.mkdir(exist_ok=True, parents=True)
        (tmp_path / path).write_bytes((ROOT / path).read_bytes())
    monkeypatch.setattr(update, "ROOT", tmp_path)
    monkeypatch.setattr(publish, "ROOT", tmp_path)
    directory = tmp_path / "artifacts"
    directory.mkdir()
    (directory / "skill-sources.json").write_text(json.dumps(report))
    (directory / "proposal.json").write_text(json.dumps(proposal))
    return report, manifest, proposal


@pytest.mark.parametrize("decision", ["update", "no_change"])
def test_scope_and_baseline_only(scenario, decision):
    report, manifest, proposal = scenario
    if decision == "no_change":
        proposal.update(decision=decision, edits=[])
    rows = update.changes(report, manifest, SOURCE)
    files = update.candidate_files(rows, proposal, report, manifest)
    assert set(files) == ({update.INVENTORY, DOC} if decision == "update" else {update.INVENTORY})
    if decision == "update":
        assert "# OMX guide\n" in files[DOC]
    expected = (ROOT / update.INVENTORY).read_text(encoding="utf-8")
    expected = expected.replace(manifest["checkedOn"], "2027-01-04").replace(
        rows[0]["baselineCommit"], HEAD, 1
    )
    assert files[update.INVENTORY] == expected


@pytest.mark.parametrize(
    "invalid", ["unknown", "offline", "stale", "missing", "scope", "unchanged"]
)
def test_reject_incomplete_reports(scenario, invalid):
    report, manifest, _ = scenario
    changed = next(r for r in report["sources"] if r["status"] == "changed")
    if invalid == "unknown":
        report["sources"][-1]["status"] = "unknown"
    elif invalid == "offline":
        report["live"] = False
    elif invalid == "stale":
        changed["baselineCommit"] = BASE
    elif invalid == "missing":
        report["sources"].pop()
    elif invalid == "scope":
        changed["affectedSkills"].append("omy")
    else:
        changed.update(
            status="unchanged", headCommit=changed["baselineCommit"], affectedSkills=[], files=[]
        )
    with pytest.raises(ValueError):
        update.changes(report, manifest, SOURCE)


@pytest.mark.parametrize(
    "patch",
    [
        {"path": "skills/omy/SKILL.md"},
        {"path": "skills/omx/../../scripts/run.py"},
        {"path": ".github/workflows/offline.yml"},
        {"path": "skills/omx/extra.md"},
        {"path": update.INVENTORY},
        {"before": "name: omx"},
        {"before": "OMX"},
        {"before": "not present"},
        {"after": "bad\x00"},
    ],
)
def test_reject_unauthorized_edits(scenario, patch):
    report, manifest, proposal = scenario
    proposal["edits"][0].update(patch)
    with pytest.raises(ValueError):
        update.candidate_files(update.changes(report, manifest, SOURCE), proposal, report, manifest)


@pytest.mark.parametrize(
    "reason,edits,held",
    [("Needs review", [], True), (" ", [], False), ("Needs review", [{}], False)],
)
def test_blocked_proposal(scenario, capsys, reason, edits, held):
    report, manifest, proposal = scenario
    proposal.update(decision="blocked", reason=reason, edits=edits)
    with pytest.raises(ValueError):
        update.candidate_files(update.changes(report, manifest, SOURCE), proposal, report, manifest)
    assert ("CYCLO_SKILL_REFRESH=proposal_blocked" in capsys.readouterr().err.splitlines()) == held


def test_evidence_filters_unwatched_files_and_fails_closed(scenario, monkeypatch):
    report, manifest, _ = scenario
    rows = update.changes(report, manifest, SOURCE)
    files = [{"filename": FILE, "patch": "example", "changes": 1}, {"filename": "other.md"}]
    fetch = Mock(return_value={"status": "ahead", "files": files})
    monkeypatch.setattr(update.checker, "fetch_github", fetch)
    evidence = update.collect_evidence(rows)
    fetch.assert_called_once_with(
        f"/repos/ROBOTIS-GIT/docs/compare/{rows[0]['baselineCommit']}...{HEAD}"
    )
    assert evidence[0]["files"] == [{"filename": FILE, "patch": "example"}]
    del files[0]["patch"]
    with pytest.raises(ValueError, match="Missing patch"):
        update.collect_evidence(rows)
    files.pop(0)
    with pytest.raises(ValueError, match="no longer matches"):
        update.collect_evidence(rows)


@pytest.fixture
def runner(scenario, monkeypatch):
    for key, value in {
        "SKILL_SOURCE": SOURCE,
        "GITHUB_SHA": BASE,
        "GITHUB_REF": "refs/heads/main",
        "GITHUB_REPOSITORY": REPO,
        "GITHUB_RUN_ID": "7",
        "GITHUB_RUN_ATTEMPT": "1",
        "REVIEWED_TREE": TREE,
    }.items():
        monkeypatch.setenv(key, value)
    git = Mock(side_effect=[BASE, DOC, TREE, BASE, HEAD, ""])
    api = Mock(
        side_effect=[
            [],
            {"object": {"sha": BASE}},
            {"sha": HEAD, "commit": {"verification": {"verified": True}}},
            {"html_url": "draft"},
        ]
    )
    sign = Mock()
    monkeypatch.setattr(publish, "sign", sign)
    monkeypatch.setattr(publish, "stage", Mock(return_value=TREE))
    monkeypatch.setattr(publish, "github", api)
    monkeypatch.setattr(publish, "git", git)
    monkeypatch.setattr(publish.time, "sleep", lambda _: None)
    return git, api, sign


def test_draft_after_signature_verification(runner):
    git, api, sign = runner
    publish.publish()
    sign.assert_called_once()
    publish.stage.assert_called_once_with(SOURCE)
    git.assert_called_with(
        "push", "origin", "HEAD:refs/heads/feature-skill-refresh-ROBOTIS-GIT/docs/7-1"
    )
    assert api.call_args_list[-2].args == (f"repos/{REPO}/commits/{HEAD}",)
    args = api.call_args.args
    assert args[0] == f"repos/{REPO}/pulls"
    assert {"draft=true", "base=main", "head=feature-skill-refresh-ROBOTIS-GIT/docs/7-1"} <= set(
        args
    )
    assert any("omx-setup" in arg and HEAD in arg for arg in args)


@pytest.mark.parametrize("suffix", ["4-1", SOURCE + "/4-1"])
def test_existing_pr_skips_publish(runner, suffix):
    git, api, sign = runner
    api.side_effect = [[[{"head": {"repo": {"full_name": REPO}, "ref": publish.PREFIX + suffix}}]]]
    publish.publish()
    sign.assert_not_called()
    assert git.call_count == api.call_count == 1


def test_other_repositories_and_forks_do_not_block_a_refresh(monkeypatch):
    def pr(repo, source):
        return {"head": {"repo": {"full_name": repo}, "ref": f"{publish.PREFIX}{source}/4-1"}}

    pages = [[pr(REPO, SOURCE + "-extra"), pr("fork/project", SOURCE)], [pr(REPO, FIRMWARE)]]
    monkeypatch.setattr(publish, "github", Mock(return_value=pages))
    assert not publish.pending(REPO, SOURCE)
    assert publish.pending(REPO, FIRMWARE)


def test_changed_tree_stops_before_signing(runner, monkeypatch):
    _, _, sign = runner
    monkeypatch.setenv("REVIEWED_TREE", BASE)
    with pytest.raises(ValueError, match="reviewed tree"):
        publish.publish()
    sign.assert_not_called()


def test_verification_failure_never_opens_pr(runner):
    _, api, _ = runner
    bad = {"sha": HEAD, "commit": {"verification": {"verified": False}}}
    api.side_effect = [[], {"object": {"sha": BASE}}, *([bad] * 6)]
    with pytest.raises(ValueError, match="did not verify"):
        publish.publish()
    assert all(call.args[0] != f"repos/{REPO}/pulls" for call in api.call_args_list)


def test_workflow_isolates_review_and_publication():
    workflow = yaml.safe_load((ROOT / ".github/workflows/skill-source-check.yml").read_bytes())
    refresh = workflow["jobs"]["refresh"]
    assert refresh["strategy"]["fail-fast"] is False
    assert "main" in refresh["if"] and "!inputs.check_only" in refresh["if"]
    assert refresh["with"] == {"source": "${{ matrix.source }}"}
    child = yaml.safe_load((ROOT / refresh["uses"]).read_bytes())
    assert child["env"]["SKILL_SOURCE"] == "${{ inputs.source }}"
    assert child["permissions"] == {"contents": "read"}
    jobs = child["jobs"]
    for job in ("propose", "review", "publish"):
        names = [s["with"]["name"] for s in jobs[job]["steps"] if "artifact@" in s.get("uses", "")]
        assert any(name.startswith("skill-proposal-") and "outputs.key" in name for name in names)
    assert any(
        name.startswith("skill-review-")
        for name in (
            s["with"]["name"]
            for s in jobs["review"]["steps"]
            if "upload-artifact@" in s.get("uses", "")
        )
    )
    assert workflow["permissions"] == {"contents": "read"}
    assert jobs["publish"]["needs"] == ["propose", "review"]
    assert jobs["publish"]["permissions"] == {"contents": "write", "pull-requests": "write"}
    for job in ("propose", "review"):
        steps = jobs[job]["steps"]
        assert "secrets.SKILL_SSH_SIGNING_KEY }}" not in str(steps)
        (action,) = [s for s in steps if s.get("uses", "").startswith("openai/codex-action@")]
        assert action["with"]["model"] == "gpt-6.2-sol"
        assert action["with"]["effort"] == "medium"
        assert action["with"]["permission-profile"] == ":read-only"
        prompt = action["with"]["prompt"]
        assert "assetKind" in prompt and "Git LFS" in prompt
        assert "unverified asset" in prompt and "safety" in prompt
        json.loads(action["with"]["output-schema"])
    assert jobs["review"]["steps"][-1]["name"] == "Require explicit approval"
    assert "OPENAI_API_KEY" not in str(jobs["publish"])


@pytest.mark.parametrize("failure", ["unregistered", "signature", "trailer", None])
def test_signing_and_dco_are_mandatory(monkeypatch, failure):
    for name, value in {
        "SKILL_GIT_NAME": "Test User",
        "SKILL_GIT_EMAIL": "ci@example.org",
        "SKILL_GITHUB_LOGIN": "test-user",
        "SKILL_SSH_SIGNING_KEY": "offline fixture",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(
        publish.subprocess, "check_output", Mock(return_value="ssh-ed25519 fixture ci")
    )
    keys = [] if failure == "unregistered" else [{"key": "ssh-ed25519 fixture"}]
    monkeypatch.setattr(publish, "github", Mock(return_value=[keys]))

    def local(*args):
        if args[0] == "verify-commit" and failure == "signature":
            raise ValueError("Invalid signature")
        if args[0] == "show" and failure != "trailer":
            return "Signed-off-by: Test User <ci@example.org>"
        return ""

    git = Mock(side_effect=local)
    monkeypatch.setattr(publish, "git", git)
    if failure:
        with pytest.raises(ValueError):
            publish.sign("Test update")
    else:
        publish.sign("Test update")
    if failure == "unregistered":
        git.assert_not_called()
    else:
        git.assert_any_call("commit", "-s", "-S", "-m", "Test update")
        git.assert_any_call("verify-commit", "HEAD")
        assert all(call.args[0] != "push" for call in git.call_args_list)


def test_stale_main_blocks_push(runner):
    git, api, _ = runner
    api.side_effect = [[], {"object": {"sha": HEAD}}]
    with pytest.raises(ValueError, match="Main changed"):
        publish.publish()
    assert all(call.args[0] != "push" for call in git.call_args_list)


def test_stage_checks_exact_tracked_paths(scenario, monkeypatch):
    git = Mock(side_effect=["", "", "", DOC + "\n" + update.INVENTORY, TREE])
    monkeypatch.setattr(update, "git", git)
    assert update.stage(SOURCE) == TREE
    git.assert_any_call("add", "--", DOC, update.INVENTORY)
    git.assert_any_call("diff", "--cached", "--check")


def test_only_selected_repository_can_change(scenario):
    report, manifest, proposal = scenario
    firmware = next(r for r in report["sources"] if r["repository"] == FIRMWARE)
    firmware.update(
        status="changed", files=[EEPROM], headCommit=BASE, affectedSkills=firmware["skills"]
    )
    rows = update.changes(report, manifest, FIRMWARE)
    assert rows == [firmware]
    with pytest.raises(ValueError, match="Invalid Markdown edit"):
        update.candidate_files(rows, proposal, report, manifest)
    with pytest.raises(ValueError, match="No watched changes"):
        update.changes(report, manifest, "ROBOTIS-GIT/unknown")
    rows = update.changes(report, manifest, SOURCE)
    result = update.candidate_files(rows, proposal, report, manifest)
    pins = json.loads(result[update.INVENTORY])["sources"]
    for pin, original in zip(pins, manifest["sources"], strict=True):
        if pin["repository"] == SOURCE:
            assert pin["baselineCommit"] == HEAD
        else:
            assert pin == original


def asset_evidence(monkeypatch, *, with_text=True, **fields):
    asset = {
        "filename": "robot.usd",
        "status": "modified",
        "sha": TREE,
        "changes": 0,
        "additions": 0,
        "deletions": 0,
        **fields,
    }
    files = [asset]
    if with_text:
        files.append({"filename": FILE, "patch": "@@ -1 +1 @@\n-old\n+new"})
    row = {
        "repository": SOURCE,
        "baselineCommit": BASE,
        "headCommit": HEAD,
        "watchPaths": ["/"],
        "files": update.checker.matched_files({"files": files}, ["/"]),
        "affectedSkills": ["omx"],
    }
    fetch = Mock(return_value={"status": "ahead", "files": files})
    monkeypatch.setattr(update.checker, "fetch_github", fetch)
    (evidence,) = update.collect_evidence([row])
    fetch.assert_called_once_with(f"/repos/{SOURCE}/compare/{BASE}...{HEAD}")
    assert evidence["files"][1:] == files[1:]
    return evidence["files"][0]


@pytest.mark.parametrize(
    "kind,extensions",
    [
        ("image", "png jpg jpeg WebP"),
        ("model", "ONNX pt pth"),
        ("geometry", "usd usdc usdz STL mesh glb"),
    ],
)
def test_assets_preserve_metadata_without_downloading_payloads(monkeypatch, kind, extensions):
    for suffix in extensions.split():
        name = f"assets/robot.{suffix}"
        asset = asset_evidence(monkeypatch, filename=name)
        assert asset["filename"] == name and asset["assetKind"] == kind
        assert asset["sha"] == TREE and asset["status"] == "modified"
        assert "patch" not in asset


LFS_PATCH = (
    "@@ -0,0 +1,3 @@\n+version https://git-lfs.github.com/spec/v1\n"
    f"+oid sha256:{'a' * 64}\n+size 12345"
)


def test_renamed_asset_keeps_both_paths_and_pointer_patch(monkeypatch):
    asset = asset_evidence(
        monkeypatch,
        status="renamed",
        previous_filename="old.usd",
        changes=3,
        additions=3,
        patch=LFS_PATCH,
    )
    assert asset["filename"] == "robot.usd" and asset["previous_filename"] == "old.usd"
    assert asset["assetKind"] == "geometry" and asset["patch"] == LFS_PATCH


@pytest.mark.parametrize(
    "fields",
    [
        {"filename": "unknown.bin"},
        {"filename": "unknown.bin", "changes": 3, "additions": 3, "patch": LFS_PATCH},
        {"filename": "settings.json"},
        {"changes": 1, "additions": 1},
        {"status": "unknown"},
        {"status": "renamed", "previous_filename": "guide.md"},
        {"status": "renamed", "previous_filename": "policy.pt"},
        {"sha": "invalid"},
        {"with_text": False},
        {"with_text": False, "changes": 3, "additions": 3, "patch": LFS_PATCH},
    ],
)
def test_incomplete_or_asset_only_comparisons_require_manual_review(monkeypatch, fields):
    with pytest.raises(ValueError):
        asset_evidence(monkeypatch, **fields)


@pytest.mark.parametrize("issue", [None, "blob", "size", "path", "budget"])
def test_firmware_snapshots_cover_both_commits(monkeypatch, issue):
    row = {
        "repository": FIRMWARE,
        "baselineCommit": BASE,
        "headCommit": HEAD,
        "files": [EEPROM],
        "watchPaths": ["/"],
        "affectedSkills": ["ai-sapiens-control"],
    }

    def fetch(url):
        if "/compare/" in url:
            return {"status": "ahead", "files": [{"filename": EEPROM, "patch": "change"}]}
        path, commit = url.split("/contents/")[1].split("?ref=")
        raw = (path + commit).encode()
        sha = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        return {
            "path": "other" if issue == "path" else path,
            "type": "file",
            "encoding": "base64",
            "size": 0 if issue == "size" else len(raw),
            "sha": BASE if issue == "blob" else sha,
            "content": base64.encodebytes(raw).decode(),
        }

    monkeypatch.setattr(update.checker, "fetch_github", fetch)
    if issue == "budget":
        monkeypatch.setattr(update, "MAX_EVIDENCE_BYTES", 500)
    if issue:
        with pytest.raises(ValueError):
            update.collect_evidence([row])
        return
    (evidence,) = update.collect_evidence([row])
    assert [(e["commit"], e["path"], e["text"]) for e in evidence["sourceContext"]] == [
        (commit, path, path + commit)
        for commit in (BASE, HEAD)
        for path in ("docs/radio-sources.md", EEPROM)
    ]


def test_draft_flags_asset_types_without_interpolating_upstream_paths(scenario):
    report, manifest, _ = scenario
    rows = update.changes(report, manifest, SOURCE)
    assert "binary contents" not in publish.body(rows, REPO, "1")
    rows[0]["files"] += ["@user.webp", "policy.onnx", "object.usd", "robot.png"]
    text = publish.body(rows, REPO, "1")
    assert "geometry, image, model" in text and "did not verify their binary contents" in text
    assert "@user" not in text and "evidence.json" in text


def test_csv_recovery_uses_pinned_paths_and_shares_only_identical_diffs(monkeypatch):
    item = {
        "filename": "motion/face up.csv",
        "previous_filename": "motion/supine.csv",
        "status": "renamed",
        "additions": 1,
        "deletions": 1,
        "changes": 2,
        "sha": TREE,
    }
    row = {
        "repository": "ROBOTIS-GIT/ai_sapiens",
        "baselineCommit": BASE,
        "headCommit": HEAD,
        "watchPaths": ["/"],
        "files": [item["filename"], item["previous_filename"]],
        "affectedSkills": ["ai-sapiens-control"],
    }
    fetch = Mock(return_value={"status": "ahead", "files": [item]})
    monkeypatch.setattr(update.checker, "fetch_github", fetch)
    old = {"text": "1,2\n", "blob": BASE}
    new = {"text": "1,3\n", "blob": TREE}
    read = Mock(side_effect=[old, new, old, new, {**old, "text": "0,2\n"}, new])
    monkeypatch.setattr(update, "pinned_text", read)
    results = update.collect_evidence(
        [row, {**row, "baselineCommit": "d" * 40}, {**row, "baselineCommit": "e" * 40}]
    )
    assert read.call_args_list[0].args[:3] == (row["repository"], BASE, item["previous_filename"])
    assert read.call_args_list[1].args[:3] == (row["repository"], HEAD, item["filename"])
    first, second, third = [result["files"][0] for result in results]
    assert "-1,2\n+1,3" in first["patch"]
    assert second["patchRef"] == "#/0/files/0/patch" and "patch" not in second
    assert "-0,2\n+1,3" in third["patch"]


@pytest.mark.parametrize("status", ["added", "removed"])
def test_suppressed_csv_checks_the_available_revision_and_counts(status, monkeypatch):
    added = status == "added"
    item = {
        "filename": "move #1.csv",
        "status": status,
        "sha": TREE,
        "changes": 1,
        "additions": int(added),
        "deletions": int(not added),
    }
    row = {"repository": SOURCE, "baselineCommit": BASE, "headCommit": HEAD}
    read = Mock(return_value={"text": "1,2\n", "blob": TREE})
    monkeypatch.setattr(update, "pinned_text", read)
    patch = update.file_evidence(row, item)["patch"]
    assert patch.endswith("+1,2\n" if added else "-1,2\n")
    read.assert_called_once_with(SOURCE, HEAD if added else BASE, item["filename"], 512_000)
    for invalid in ({"sha": BASE}, {"changes": 0}, {"additions": 2, "changes": 2 + int(not added)}):
        with pytest.raises(ValueError):
            update.file_evidence(row, {**item, **invalid})


def test_csv_source_url_encodes_the_path_and_rejects_binary_data(monkeypatch):
    name = "move #1?.csv"
    data = {"path": name, "type": "file", "encoding": "base64", "size": 1, "content": "AA=="}
    fetch = Mock(return_value=data)
    monkeypatch.setattr(update.checker, "fetch_github", fetch)
    with pytest.raises(ValueError, match="binary"):
        update.pinned_text(SOURCE, HEAD, name, 512_000)
    fetch.assert_called_once_with(f"/repos/{SOURCE}/contents/move%20%231%3F.csv?ref={HEAD}")


def test_partial_text_patch_cannot_justify_an_asset_update():
    item = {
        "filename": "policy.csv",
        "additions": 3,
        "deletions": 1,
        "changes": 4,
        "patch": "@@ -1 +1 @@\n-a\n+b",
    }
    with pytest.raises(ValueError, match="Incomplete text patch"):
        update.file_evidence({}, item)


def test_lfs_pointer_detection_checks_whole_lines():
    item = {
        "filename": "notes.md",
        "patch": "+See version https://git-lfs.github.com/spec/v1 for details.",
    }
    assert update.file_evidence({}, item) == item
    with pytest.raises(ValueError, match="Git LFS"):
        update.file_evidence({}, {"filename": "unknown.bin", "patch": "+oid sha256:" + "1" * 64})


def test_lerobot_lock_uses_verified_blobs_and_git_counts(monkeypatch):
    row = {"repository": "huggingface/lerobot", "baselineCommit": BASE, "headCommit": HEAD}
    responses = {}
    for commit, raw in [(BASE, b"version = 1\n"), (HEAD, b"version = 2\n")]:
        sha = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
        responses[f"/repos/huggingface/lerobot/contents/uv.lock?ref={commit}"] = {
            "type": "file",
            "path": "uv.lock",
            "sha": sha,
            "size": len(raw),
            "encoding": "none",
        }
        responses[f"/repos/huggingface/lerobot/git/blobs/{sha}"] = {
            "sha": sha,
            "size": len(raw),
            "encoding": "base64",
            "content": base64.b64encode(raw).decode(),
        }
    monkeypatch.setattr(update.checker, "fetch_github", responses.__getitem__)
    item = {
        "filename": "uv.lock",
        "status": "modified",
        "sha": sha,
        "additions": 1,
        "deletions": 1,
        "changes": 2,
    }
    entry = update.file_evidence(row, item)
    assert entry["patch"] == "@@ -1 +1 @@\n-version = 1\n+version = 2\n"
    for invalid in (
        {"changes": 3},
        {"sha": BASE},
        {"status": "renamed"},
        {"filename": "other.lock"},
    ):
        with pytest.raises(ValueError):
            update.file_evidence(row, {**item, **invalid})
    with pytest.raises(ValueError, match="Missing patch"):
        update.file_evidence({**row, "repository": SOURCE}, item)
    responses[f"/repos/huggingface/lerobot/git/blobs/{sha}"]["content"] = base64.b64encode(
        b"version = 3\n"
    ).decode()
    with pytest.raises(ValueError, match="Git blob"):
        update.file_evidence(row, item)


def test_radio_evidence_uses_reported_dependencies_without_advancing_them(scenario, monkeypatch):
    report, manifest, _ = scenario
    radio = "ROBOTIS-GIT/radiomaster_sdcard"
    mode = "sdcard/RADIO/k1-modes.txt"
    config = "ai_sapiens_sim2real/config/k1_config.yaml"
    guide = "docusaurus/docs/systems/aisapiens/quick_start_guide/operation_guide/"
    docs = [guide + "_PlayMimic.mdx", guide + "_SelectMotion.mdx"]
    expected = set()
    responses = {}
    for i, row in enumerate(report["sources"]):
        repo = row["repository"]
        if repo not in (radio, SOURCE, "ROBOTIS-GIT/ai_sapiens"):
            continue
        paths = [mode] if repo == radio else docs if repo == SOURCE else [config]
        commit = f"{i + 1:040x}"
        row.update(
            status="changed",
            files=sorted(paths),
            headCommit=commit,
            affectedSkills=update.checker.affected_skills(row, paths),
        )
        files = [
            {
                "filename": path,
                "patch": "@@ -0,0 +1 @@\n+new",
                "sha": TREE,
                "additions": 1,
                "deletions": 0,
                "changes": 1,
                "status": "added",
            }
            for path in paths
        ]
        responses[f"/repos/{repo}/compare/{row['baselineCommit']}...{commit}"] = {
            "status": "ahead",
            "files": files,
        }
        if repo != radio:
            expected.update((repo, row["branch"], path, commit) for path in paths)
    monkeypatch.setattr(update.checker, "fetch_github", responses.__getitem__)

    def read(repo, commit, path, limit):
        return {"path": path, "text": "new\n", "commit": commit, "blob": TREE}

    monkeypatch.setattr(update, "pinned_text", read)
    rows = update.changes(report, manifest, radio)
    (record,) = update.collect_evidence(rows, report["sources"])
    context = record["sourceContext"]
    assert len(context) == 4
    assert {(c["repository"], c["branch"], c["path"], c["commit"]) for c in context} == expected
    assert all(c["patch"].endswith("+new") for c in context)
    assert [entry["filename"] for entry in record["files"]] == [mode]
    assert [r["repository"] for r in rows] == [radio]
    with pytest.raises(ValueError):
        update.collect_evidence(rows, [])
    doc = next(c["files"][0] for url, c in responses.items() if "/docs/" in url)
    doc["sha"] = BASE
    with pytest.raises(ValueError, match="differs from the comparison"):
        update.collect_evidence(rows, report["sources"])
    doc["sha"] = TREE
    del doc["patch"]
    with pytest.raises(ValueError, match="Missing patch"):
        update.collect_evidence(rows, report["sources"])


@pytest.mark.parametrize(
    "review,approved,held",
    [
        ('{"approved":true,"reason":"Verified"}', True, False),
        ('{"approved":false,"reason":"Missing context"}', False, True),
        ('{"approved":false,"reason":" "}', False, False),
        ('{"approved":true,"reason":""}', False, False),
        ('{"approved":"false","reason":"Missing context"}', False, False),
        ('{"approved":1,"reason":"Verified"}', False, False),
        ('{"approved":0,"reason":"Missing context"}', False, False),
        ('{"approved":false,"reason":"No"}\n{"approved":true,"reason":"Yes"}', False, False),
        ("{}", False, False),
        ("not JSON", False, False),
    ],
)
def test_review_step_only_signals_explicit_rejection(tmp_path, review, approved, held):
    workflow = yaml.safe_load((ROOT / ".github/workflows/refresh-skill-source.yml").read_bytes())
    gate = workflow["jobs"]["review"]["steps"][-1]
    assert gate["shell"] == "python"
    (tmp_path / "artifacts").mkdir()
    (tmp_path / "artifacts/review.json").write_text(review)
    result = subprocess.run(
        [sys.executable, "-c", gate["run"]],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode == 0) == approved, result.stderr
    assert ("CYCLO_SKILL_REFRESH=review_rejected" in result.stdout.splitlines()) == held
