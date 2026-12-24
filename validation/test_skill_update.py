"""Exercise the refresh workflow without credentials, network access or real commits."""

import json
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
    rows = update.changes(report, manifest)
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
        update.changes(report, manifest)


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
        update.candidate_files(update.changes(report, manifest), proposal, report, manifest)


def test_blocked_proposal(scenario):
    report, manifest, proposal = scenario
    proposal.update(decision="blocked", edits=[])
    with pytest.raises(ValueError):
        update.candidate_files(update.changes(report, manifest), proposal, report, manifest)


def test_evidence_filters_unwatched_files_and_fails_closed(scenario, monkeypatch):
    report, manifest, _ = scenario
    rows = update.changes(report, manifest)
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
        "GITHUB_SHA": BASE,
        "GITHUB_REF": "refs/heads/feature-skill-update-trial",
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
    monkeypatch.setattr(publish, "stage", lambda: TREE)
    monkeypatch.setattr(publish, "github", api)
    monkeypatch.setattr(publish, "git", git)
    monkeypatch.setattr(publish.time, "sleep", lambda _: None)
    return git, api, sign


def test_draft_after_signature_verification(runner):
    git, api, sign = runner
    publish.publish()
    sign.assert_called_once()
    git.assert_called_with("push", "origin", "HEAD:refs/heads/feature-skill-refresh-trial-7-1")
    assert api.call_args_list[-2].args == (f"repos/{REPO}/commits/{HEAD}",)
    args = api.call_args.args
    assert args[0] == f"repos/{REPO}/pulls"
    assert {
        "draft=true",
        "base=feature-skill-update-trial",
        "head=feature-skill-refresh-trial-7-1",
    } <= set(args)
    assert any("omx-setup" in arg and HEAD in arg for arg in args)


def test_existing_pr_skips_publish(runner):
    git, api, sign = runner
    api.side_effect = [[[{"head": {"repo": {"full_name": REPO}, "ref": publish.PREFIX + "4-1"}}]]]
    publish.publish()
    sign.assert_not_called()
    assert git.call_count == api.call_count == 1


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
    jobs = workflow["jobs"]
    assert workflow["permissions"] == {"contents": "read"}
    assert jobs["publish"]["needs"] == "review"
    assert jobs["publish"]["permissions"] == {"contents": "write", "pull-requests": "write"}
    for job in ("propose", "review"):
        steps = jobs[job]["steps"]
        assert "secrets.SKILL_SSH_SIGNING_KEY }}" not in str(steps)
        (action,) = [s for s in steps if s.get("uses", "").startswith("openai/codex-action@")]
        assert action["with"]["model"] == "gpt-6.2-sol"
        assert action["with"]["effort"] == "medium"
        assert action["with"]["permission-profile"] == ":read-only"
        json.loads(action["with"]["output-schema"])
    assert ".approved == true" in jobs["review"]["steps"][-1]["run"]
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


def test_stale_trial_blocks_push(runner):
    git, api, _ = runner
    api.side_effect = [[], {"object": {"sha": HEAD}}]
    with pytest.raises(ValueError, match="Trial branch changed"):
        publish.publish()
    assert all(call.args[0] != "push" for call in git.call_args_list)


def test_stage_checks_exact_tracked_paths(scenario, monkeypatch):
    git = Mock(side_effect=["", "", "", DOC + "\n" + update.INVENTORY, TREE])
    monkeypatch.setattr(update, "git", git)
    assert update.stage() == TREE
    git.assert_any_call("add", "--", DOC, update.INVENTORY)
    git.assert_any_call("diff", "--cached", "--check")


def test_trial_cannot_publish_to_main(runner, monkeypatch):
    _, api, sign = runner
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    with pytest.raises(ValueError, match="trial commit"):
        publish.publish()
    api.assert_not_called()
    sign.assert_not_called()


def test_firmware_trial_preserves_other_revisions(scenario, monkeypatch):
    report, manifest, _ = scenario
    monkeypatch.setenv("FIRMWARE_TRIAL", "1")
    with pytest.raises(ValueError, match="No watched changes"):
        update.changes(report, manifest)
    firmware = next(
        row for row in report["sources"] if row["repository"] == "ROBOTIS-GIT/cyclo_firmware"
    )
    firmware.update(
        status="changed",
        headCommit=HEAD,
        files=["libs/example.c"],
        affectedSkills=firmware["skills"],
    )
    rows = update.changes(report, manifest)
    assert rows == [firmware]
    revised = json.loads(update.update_inventory(rows, report["checkedAt"], manifest))
    for old, new in zip(manifest["sources"], revised["sources"], strict=True):
        if new["repository"] == firmware["repository"]:
            assert new["baselineCommit"] == HEAD
        else:
            assert new == old
