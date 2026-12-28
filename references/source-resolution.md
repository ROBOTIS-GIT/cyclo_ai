# Match instructions to the software version

Use this check when a feature, command or compatibility claim depends on the version. Reuse the model, robot revision, host, stack and evidence from earlier steps. Ask only for missing details that change the next decision.

## Choose the target

- If the user names a release, tag, branch or commit, answer for that revision. Resolve each tag or branch to a full commit. For a comparison, check each side separately. Flag any mismatch with the installed version before applying instructions.
- For an existing setup, identify what the target host or container loads. Check installed package metadata, ROS overlay order and build records. In a checkout, use `git rev-parse HEAD` and `git status --short`. Read relevant staged, unstaged and untracked files. Report local edits separately from the base commit. A nearby checkout may differ from the installed build.
- For a new setup, use the release the official guide supports for that model, OS, ROS distribution and backend. Use the tip of `main` or another branch only when requested or when the guide specifies it for this setup. Distinguish the latest published release from current development.

## Check the relevant files

Use only `docs.robotis.com` for ROBOTIS web manuals. Follow [retrieval rules](retrieval.md) and search with public terms only. Use the [product repository guide](product-repositories.md) to identify the package that owns the feature. Filter [skill sources](skill-sources.json) by skill, repository and branch. Inspect the parent revision’s dependency files for pins before consulting a dependency’s default branch. Maintainers use `branch`, `watchPaths` and `baselineCommit` to check for changes since `checkedOn`. These records establish neither compatibility nor the installed version. A failed or incomplete lookup, including HTTP 403, leaves that source unknown. Keep its baseline until you can check the branch and review the changes.

Before giving a command, inspect the selected revision as text. Check only what the step needs.

| Step | Evidence to check |
| --- | --- |
| Installation or container setup | Package manifests, lockfiles, submodule pins, Dockerfile and Compose image. Check which image ID or digest the container uses and whether mounts override its files. |
| CLI or ROS 2 launch | Entry point, argument parser, installed launch file, included files, model defaults and hardware or simulation mode. |
| Training or evaluation | Backend task registration, exact train and play IDs, configuration files and checkpoint arguments. |

For a local training run, inspect the selected version’s defaults for Hub uploads, checkpoints and external experiment logging. Disable publishing and remote logging unless the user requested them for a specific destination. Verify the effective configuration before launch.

Never run fetched code to verify a claim. Even `--help` or a task listing can execute initialization code. Use existing output or inspect the parser first. Follow [execution boundaries](execution.md) for any further action. A version check grants no permission to update software, switch branches, start containers, contact a robot or run a job.

## Handle gaps and conflicts

Give the version and evidence behind the instruction. Cite public code by full commit, path and lines. Keep private details local. If the manual and installed interface differ, explain which command applies to each version. Check hardware limits against the exact robot revision and firmware in the matching manual. Withhold affected operations if compatibility or safety remains unclear.

When offline or blocked, use dated local records or supplied files. Name the missing evidence and give the smallest read-only check that would resolve it. Avoid guessing flags, feature availability or current release status.
