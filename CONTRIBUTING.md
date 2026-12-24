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

```sh
python -I scripts/check_skill_sources.py
python -I scripts/check_skill_sources.py --live --fail-on-change --output artifacts/skill-sources.json
```

The first command validates the list offline. The second queries GitHub once per branch and again for each changed head. Use a read-only `GITHUB_TOKEN` for a full check because the branch count exceeds the [anonymous hourly allowance](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api). When adding a ROBOTIS source, verify public visibility on GitHub and update the [repository index](references/robotis-repositories.json). Document the product and evidence in the [repository guide](references/product-repositories.md) and map the relevant skills and branches in the source list.

The [daily workflow](.github/workflows/skill-source-check.yml) runs the second command on the default branch. You can also run it manually. Download `skill-source-report` from the workflow run, including failed runs.

- For the commands above, exit 0 means validation passed or no watched files changed. If you omit `--fail-on-change`, a successful live lookup also exits 0 when it finds changes. In live reports, `unchanged` means the branch still points to the baseline. `unrelated` means the changed files fell outside the watched paths.
- Exit 1 with `--fail-on-change` means at least one watched path changed. Review the comparison links, including renamed files, and the affected skills.
- Exit 2 means a validation, lookup or report error. Check for `unknown` results even when other sources changed. Resolve access problems, incomplete comparisons or rewritten history before advancing the baseline.

Review changes against the [version selection rules](references/source-resolution.md). Check the current manual and the relevant launch files, parsers, task registrations or dependency pins. Run the affected [evaluation cases](validation/skills/README.md). Update the relevant `baselineCommit` values by hand after review and set `checkedOn` to the date of the full check. A branch comparison alone cannot detect a new tag on an existing commit, a changed deployment or a manually updated container.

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
uv run python validation/verify_archive.py artifacts/cyclo-ai-0.3.0.zip
uv run python validation/package_runtime.py
uv run python validation/verify_runtime.py artifacts/cyclo-ai-0.3.0-install.zip
uv run python validation/package_runtime.py --offline-bundle
```

Run the same verifier on the platform ZIP printed by the last command. See [release preparation](references/releasing.md) for platform requirements.

Generated test output is ignored. Customer profiles, virtual environments, credentials and local source tables do not belong in the release manifest. Do not edit the vendored SDK; update its pinned revision and source hashes as a separate reviewed dependency change.

Keep PRs focused. Describe the user-visible problem, the behavior after the change, and what was tested. Distinguish mocked coverage from physical hardware results. Bug reports should include versions, OS, adapter, model/firmware and a minimal reproduction, without credentials or private customer tables.

Be respectful in review, explain technical disagreements, and help newcomers reproduce failures. Maintainers can request changes or remove abusive content.
