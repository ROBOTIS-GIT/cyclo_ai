# Trace source and compare releases

## Identify the revision

Use the [retrieval rules](../../../references/retrieval.md) to locate the official repository. Match the language binding, product variant, ROS distribution and release to the question. Use [compatibility records](../../../references/compatibility.json) as dated leads. For K1 training, check the [version table](../../ai-sapiens-walking/references/training.md) before applying an older branch or dependency pin. If the user asks about the default branch, resolve its current head and record the commit you read.

For a local checkout, use `git rev-parse HEAD` and inspect the relevant working files, including staged, unstaged and untracked changes. Attribute local changes separately. For offline work or an inaccessible revision, use the selected snapshot or supplied files and identify missing paths or revisions.

## Trace a call

Open a requested file directly at the chosen commit. For a symbol, find the definition, check its callers and follow the relevant calls across files. Check overloads, plugin registration, build flags and configuration branches that select the implementation. Follow errors and return values back to the caller. Check for truncated files or incomplete search results before reporting that a symbol is absent.

- For Python `GroupSyncWrite`, look in `python/src/dynamixel_sdk/group_sync_write.py` in `ROBOTIS-GIT/DynamixelSDK`. Verify the class and its callers at the same commit. For a group read, follow `GroupSyncRead` through the selected packet handler and distinguish transmission from response handling.
- For a named Cyclo read, start at `Tools.call` in `src/cyclo_ai/tools.py`. Follow `read_selection.read` through target selection and the preview or collection branch. Trace the actual read plan in `reading.py` through the SDK connection in `sdk.py` without opening a port.
- For a ROS plugin, match the plugin XML to the exported class and trace the selected callback. Use the [DHI workbench](dhi-source-workbench.md) for lifecycle and interface details. If only host code and a device manual are available, leave firmware internals unverified.

Give the repository, full commit, file path and relevant lines for each step, with permanent links for public code. State which condition selects the path and what the caller can observe.

## Compare releases and check the installed build

1. Resolve each version independently. Compare the same binding, symbol, callers and tests at both commits. Check changes in signatures, defaults, units, error handling and configuration. Follow renamed files or moved implementations before concluding that an API disappeared.
2. Check package manifests, build files, lockfiles and `.repos` entries. Trace each dependency to the revision the build used. A floating branch or minimum version leaves the exact dependency unresolved. Keep each ROS distribution's dependency set together.
3. For an installed system, inspect local package versions, installation prefixes, overlay order and build records. Match the selected headers, plugin XML and library path or Python module path to that installation. Check for local patches, stale artifacts and a different package earlier in the search path.
4. For example, to check a default-branch API against Jazzy, find the Jazzy package and overlay the user selected. Compare its installed declaration and implementation with the default-branch commit. If the build cannot be tied to source, limit the conclusion to the files inspected. A running controller requires separate runtime evidence.

## Diagnose a failure

Read the supplied command and logs locally. Find the first actionable error and the stage that produced it. Ask only for missing details that affect the diagnosis, such as the exact command, OS, architecture, distribution, environment, overlay order or package revisions. Keep secrets out of excerpts.

| Symptom | First check |
| --- | --- |
| Missing dependency or version conflict | Compare the required package and version with what the build resolved. |
| Wrong overlay or missing plugin | Match the selected prefix and exports to the built library. |
| API or schema mismatch | Compare the caller with the installed signature, message definition or controller configuration. |
| Transport failure | Check the configured endpoint, namespace and discovery settings against existing logs. |
| Suspected hardware fault | Check the recorded device identity, bus configuration and error codes before attributing a fault to hardware. |

Suggest the smallest reversible check, its expected result and how that result changes the diagnosis. Avoid generic fixes such as reinstalling the OS, overwriting global settings or starting a controller.
