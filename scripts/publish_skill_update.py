"""Sign a tested skill update and open a draft pull request on GitHub."""

import json
import os
import re
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from skill_update import ARTIFACTS, INVENTORY, ROOT, asset_kind, changes, git, stage

PREFIX = "feature-skill-refresh-"


def github(*args):
    data = subprocess.check_output(["gh", "api", *args], cwd=ROOT)
    return json.loads(data)


def pending(repo, source):
    pages = github(f"repos/{repo}/pulls?state=open&base=main&per_page=100", "--paginate", "--slurp")
    return any(
        (
            pr["head"]["ref"].startswith(f"{PREFIX}{source}/")
            or re.fullmatch(rf"{PREFIX}\d+-\d+", pr["head"]["ref"])
        )
        and pr["head"]["repo"]
        and pr["head"]["repo"]["full_name"] == repo
        for page in pages
        for pr in page
    )


def sign(title):
    name = os.environ["SKILL_GIT_NAME"].strip()
    email = os.environ["SKILL_GIT_EMAIL"].strip()
    login = os.environ["SKILL_GITHUB_LOGIN"]
    private = os.environ.pop("SKILL_SSH_SIGNING_KEY", "")
    if (
        not name
        or not private
        or not re.fullmatch(r"[\w.+-]+@[\w.-]+", email)
        or not re.fullmatch(r"[a-zA-Z0-9-]+", login)
    ):
        raise ValueError("Configure the automation identity and registered SSH signing key")
    with TemporaryDirectory() as tmp:
        key = Path(tmp) / "signing"
        key.touch(mode=0o600)
        key.write_text(private.strip() + "\n", encoding="utf-8")
        public = subprocess.check_output(["ssh-keygen", "-y", "-P", "", "-f", str(key)], text=True)
        public = " ".join(public.split()[:2])
        pages = github(f"users/{login}/ssh_signing_keys", "--paginate", "--slurp")
        if not any(entry["key"].split()[:2] == public.split() for page in pages for entry in page):
            raise ValueError("The signing key is not registered on the configured account")
        allowed = Path(tmp) / "allowed_signers"
        allowed.write_text(f"{email} {public}\n", encoding="utf-8")
        git("config", "user.name", name)
        git("config", "user.email", email)
        git("config", "gpg.format", "ssh")
        git("config", "user.signingkey", str(key))
        git("config", "gpg.ssh.allowedSignersFile", str(allowed))
        git("commit", "-s", "-S", "-m", title)
        git("verify-commit", "HEAD")
        trailer = f"Signed-off-by: {name} <{email}>"
        if trailer not in git("show", "-s", "--format=%B").splitlines():
            raise ValueError("Missing DCO trailer")


def verify_remote(repo, commit):
    for attempt in range(6):
        result = github(f"repos/{repo}/commits/{commit}")
        if result["sha"] == commit and result["commit"]["verification"]["verified"] is True:
            return
        if attempt < 5:
            time.sleep(2)
    raise ValueError(f"GitHub did not verify the signature for {commit}")


def body(updates, repo, run):
    lines = [
        "The automated review and offline tests passed. Review the affected guides before merging.",
        "Check any hardware commands, version assumptions and safety conditions against the source.",
        "",
        f"[Check report and review](https://github.com/{repo}/actions/runs/{run})",
        "",
    ]
    for row in updates:
        slug = row["repository"]
        url = f"https://github.com/{slug}/compare/{row['baselineCommit']}...{row['headCommit']}"
        skills = ", ".join(row["affectedSkills"])
        lines.append(f"- [{slug} `{row['branch']}`]({url}) — {skills}")
        kinds = sorted({kind for path in row["files"] if (kind := asset_kind(path))})
        if kinds:
            lines.append(
                f"  - Inspect the changed assets ({', '.join(kinds)}) before merging. "
                "The automated review did not verify their binary contents. "
                "See the assetKind entries in `evidence.json` for paths and revisions."
            )
    return "\n".join(lines)


def publish():
    repo = os.environ["GITHUB_REPOSITORY"]
    base = os.environ["GITHUB_SHA"]
    run = os.environ["GITHUB_RUN_ID"]
    source = os.environ["SKILL_SOURCE"]
    branch = f"{PREFIX}{source}/{run}-{os.environ['GITHUB_RUN_ATTEMPT']}"
    if os.environ["GITHUB_REF"] != "refs/heads/main" or git("rev-parse", "HEAD") != base:
        raise ValueError("Only the checked main commit can publish")
    if pending(repo, source):
        print("An earlier skill update is still open for review.")
        return
    report = json.loads((ROOT / ARTIFACTS / "skill-sources.json").read_bytes())
    updates = changes(report, json.loads((ROOT / INVENTORY).read_bytes()), source)
    tree = stage(source)
    if tree != os.environ["REVIEWED_TREE"]:
        raise ValueError("Staged tree differs from the reviewed tree")
    title = f"Refresh skill guidance for {source}"
    if git("diff", "--cached", "--name-only") == INVENTORY:
        title = f"Record reviewed revisions of {source} for product skills"
    sign(title)
    if git("rev-parse", "HEAD^{tree}") != tree or git("rev-parse", "HEAD^") != base:
        raise ValueError("Unexpected commit contents or parent")
    if github(f"repos/{repo}/git/ref/heads/main")["object"]["sha"] != base:
        raise ValueError("Main changed during review. Run the workflow again.")
    commit = git("rev-parse", "HEAD")
    git("push", "origin", f"HEAD:refs/heads/{branch}")
    verify_remote(repo, commit)
    pr = github(
        f"repos/{repo}/pulls",
        "-f",
        f"title={title}",
        "-f",
        f"body={body(updates, repo, run)}",
        "-f",
        f"head={branch}",
        "-f",
        "base=main",
        "-F",
        "draft=true",
    )
    print(pr["html_url"])


if __name__ == "__main__":
    publish()
