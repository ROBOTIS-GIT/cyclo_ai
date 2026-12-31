# Contributing to Cyclo AI

Contributions to documentation, device contracts, transports, tests, and usability are welcome. First-party code is Apache-2.0. Contributions are accepted under the same license. Preserve dependency licenses and source notices. Use the language that best explains your issue; original source text and multilingual examples are welcome.

## Development setup

Use Python 3.10 or newer and uv. Run these commands from the checkout.

```sh
uv sync --locked
uv run --locked python scripts/run.py --doctor
uv run --offline --locked pytest -q
```

Use `UV_PROJECT_ENVIRONMENT` to select a separate environment if you already have a local virtual environment. The tests use synthetic devices, packet fixtures and loopback sockets. Never point tests at an attached robot.

## Find the right layer

Read [architecture](references/architecture.md). Keep device semantics in contracts, packet I/O in the SDK connection, session state in Session, and host instructions in skills. Do not add a model-specific shortcut to the MCP server when a reusable contract can describe it.

- **New custom device:** start with [custom tables](references/custom-control-tables.md), a manufacturer source, and a synthetic fixture. Add only the conditions the source requires. Controllers and sensors do not need actuator registers.
- **Bundled model or condition:** update the source index/compiler and fixtures, then regenerate using [catalog development](references/catalog-development.md). Test the supported case and a real boundary such as a firmware change, wrong encoding or failed prerequisite.
- **Transport:** implement the connection interface in the architecture guide. Test packet parsing, timeout, cancellation, close failure and alias ownership without a real robot.
- **MCP workflow:** test the complete user journey through `ClientSession` and an injected connection factory. Check that errors are actionable and permissions survive selection.
- **Documentation/skills:** include a concrete successful example. For changes to research or routing, run the [skill evaluation](validation/skills/README.md) for the affected cases. Reuse established task authorization and ask users only for missing information.

## Check upstream changes

The [source list](references/skill-sources.json) maps product skills to public repositories and branches. A path ending in a slash covers its subtree. A single slash covers the repository. Other paths match one file.

Use `watchPaths` to select files and `skills` to list all users of a branch, including skills that share instructions through another skill. To narrow a product-specific change, add a `pathSkills` entry with `paths` and a subset of `skills`. The most specific matching path wins for each file. The report combines the results for all files and both names of a rename. Shared files without a rule and incomplete comparisons keep the full branch list.

```sh
python -I scripts/check_skill_sources.py
python -I scripts/check_skill_sources.py --live --budget-seconds 720 --fail-on-change --output artifacts/skill-sources.json
```

The first command validates the list offline. The second queries GitHub once per branch and again for each changed head. Use a read-only `GITHUB_TOKEN` for a full check because the branch count exceeds the [anonymous hourly allowance](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api). When adding a ROBOTIS source, verify public visibility on GitHub and update the [repository index](references/robotis-repositories.json). Document the product and evidence in the [repository guide](references/product-repositories.md) and map the relevant skills and branches in the source list.

The [daily workflow](.github/workflows/skill-source-check.yml) checks the default branch at 22:27 UTC. It omits `--fail-on-change` so a change can start the PR workflow. To check sources without proposing edits, run **Check skill sources** manually and select `check_only`. Download `skill-source-report` from the workflow run, including failed runs.

With `--output`, the checker saves a report before the first request and after each branch. The default 720-second budget limits when it can start a request and caps the socket timeout. A slow response can still outlast the budget. The workflow stops the check step after 13 minutes to leave time for upload. Unfinished branches appear as `unknown`.

- For the commands above, exit 0 means validation passed or no watched files changed. If you omit `--fail-on-change`, a successful live lookup also exits 0 when it finds changes. In live reports, `unchanged` means the branch still points to the baseline. `unrelated` means the changed files fell outside the watched paths.
- Exit 1 with `--fail-on-change` means at least one watched path changed. Review the comparison links, including renamed files, and the affected skills.
- Exit 2 means a validation, lookup or report error. Check for `unknown` results even when other sources changed. Resolve access problems, incomplete comparisons or rewritten history before advancing the baseline.

### Configure draft PRs

Allow GitHub Actions to create pull requests in the repository's workflow permissions. Configure these values under **Settings → Secrets and variables → Actions**.

| Type | Name | Purpose |
| --- | --- | --- |
| Secret | `OPENAI_API_KEY` | Each changed repository can trigger two read-only Codex sessions. Both use the OpenAI API and can incur charges. |
| Secret | `SKILL_SSH_SIGNING_KEY` | Dedicated SSH private signing key in OpenSSH format, with no interactive passphrase. Register the public key as a signing key on the configured GitHub account. Keep personal and deployment keys separate. |
| Variables | `SKILL_GIT_NAME`, `SKILL_GIT_EMAIL`, `SKILL_GITHUB_LOGIN` | Authorized DCO signer's Git name, verified commit email and GitHub username. |

Only `main` can start an update. A failed lookup stops the run. After a complete check, the workflow [reviews each changed repository separately](.github/workflows/refresh-skill-source.yml), up to three at a time. It groups branches from the same upstream repository in one draft. An open `feature-skill-refresh-<owner>/<repository>/<run>-<attempt>` PR skips that repository until the PR closes. An older draft named `feature-skill-refresh-<run>-<attempt>` covers all repositories.

1. The proposal job collects watched patches at the reported commits. For `cyclo_firmware`, it also checks the radio dependency list at both commits and includes both versions of the EEPROM implementation when that file changes. Each comparison needs at least one text patch outside the asset types listed below. If the workflow cannot obtain a complete text patch, it stops that repository before Codex runs. Other repositories continue even if the workflow reports a failure.
2. Codex reads the evidence and repository files. Enable it only where this use of repository content is authorized. It proposes exact text edits in existing Markdown files for the affected skills. A separate runner stages those edits, the selected repository's baseline commits and the full check date. It preserves skill metadata, runs the offline suite and package checks, then asks a fresh read-only Codex session to review the staged diff. A baseline-only PR requires an explicit finding that the guides need no changes. Inspect the `skill-proposal-<owner>--<repository>` and `skill-review-<owner>--<repository>` artifacts for the reasoning. Review blocked proposals and rejected updates manually.
3. Only the publishing job receives write access and the signing key. It reconstructs the reviewed Git tree, checks that `main` still matches, signs the commit with DCO and SSH, and verifies the signature locally and on GitHub. It opens a draft against `main` with the comparison links. The workflow never merges. If GitHub asks for approval to run PR checks, approve those checks before merging.

Review changes against the [version selection rules](references/source-resolution.md). Check the current manual and the relevant launch files, parsers, task registrations or dependency pins. Run the affected [evaluation cases](validation/skills/README.md). For a manual update, edit the relevant `baselineCommit` values after review and set `checkedOn` to the date of the full check. A branch comparison alone cannot detect a new tag on an existing commit, a changed deployment or a manually updated container.

When RadioMaster mode files change, `sourceContext` includes the K1 configuration from both `ai_sapiens` branches and the motion selection and playback guides from `docs`. The workflow reads these files at the commits in the report and includes their patches if they changed. Only the SD card repository's baseline can advance in that draft.

DevPulse uses `CYCLO_SKILL_REFRESH=proposal_blocked` and `CYCLO_SKILL_REFRESH=review_rejected` to identify decisions that need manual review. Both stop publication. The evidence step reports `CYCLO_SKILL_REFRESH=evidence_error` if collection fails. Malformed decisions fail without a review marker.

### Review changed assets

If GitHub omits the patch for a modified `uv.lock` in LeRobot, the workflow verifies both pinned Git blobs (up to 2,000,000 bytes each) and runs `git diff --no-index`. The added and deleted line counts must match GitHub's comparison. The usual 2,000,000-byte review limit still applies.

GitHub sometimes omits large CSV patches, including motion data. The workflow can reconstruct the diff from the pinned files (up to 512,000 bytes each). It verifies the Git blob IDs and checks the added and deleted line counts against the comparison. When two branches share an identical reconstructed patch, `patchRef` points to the first copy in `evidence.json`.

The workflow records an `assetKind` in `evidence.json` for these files. It keeps any patch GitHub supplies, including Git LFS pointer changes. When GitHub omits the patch, reviewers see only file metadata.

| `assetKind` | Extensions | Check against the affected guides |
| --- | --- | --- |
| `image` | PNG, JPG, JPEG, WebP | Instructions and captions in the accompanying documentation |
| `model` | ONNX, PT, PTH | Loading code, input and output settings, and control configuration |
| `geometry` | USD, USDC, USDZ, STL, MESH, GLB | Robot descriptions, scene references and simulation settings |

Both Codex sessions must explain each asset's impact using text from the same comparison, even when the guides need no edits. They leave the update for manual review if instructions, compatibility or safety depend on unverified binary contents. For example, a screenshot filename alone cannot establish how to stop a robot. Inspect the assets flagged in the draft PR before merging.

## Before submitting

```sh
uv run ruff format src tests scripts validation
uv run ruff format --check src tests scripts validation
uv run --offline --locked pytest -q
```

Stage intentional additions and deletions before refreshing the explicit release inventory. Review the diff for private files.

```sh
uv run python validation/package_release.py --refresh-manifest
uv run python validation/validate_package.py
uv run python validation/package_release.py
uv run python validation/verify_archive.py artifacts/cyclo-ai-0.3.1.zip
uv run python validation/package_runtime.py
uv run python validation/verify_runtime.py artifacts/cyclo-ai-0.3.1-install.zip
uv run python validation/package_runtime.py --offline-bundle
```

Run the same verifier on the platform ZIP printed by the last command. See [release preparation](references/releasing.md) for platform requirements.

Generated test output is ignored. Customer profiles, virtual environments, credentials and local source tables do not belong in the release manifest. Do not edit the vendored SDK; update its pinned revision and source hashes as a separate reviewed dependency change.

Keep PRs focused. Describe the user-visible problem, the behavior after the change, and what was tested. Distinguish mocked coverage from physical hardware results. Bug reports should include versions, OS, adapter, model/firmware and a minimal reproduction, without credentials or private customer tables.

Be respectful in review, explain technical disagreements, and help newcomers reproduce failures. Maintainers can request changes or remove abusive content.
