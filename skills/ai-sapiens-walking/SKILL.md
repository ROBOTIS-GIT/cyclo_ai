---
name: ai-sapiens-walking
description: Prepare AI Sapiens K1 walking policy training with Cyclo Lab or Cyclo MJLab, including environment setup, simulation evaluation and export.
---

# Ai Sapiens Walking

Read [execution boundaries](../../references/execution.md) before commands or changes. Use the [source map](../../references/sources.md) for the relevant manual and [match the software version](../../references/source-resolution.md) before relying on an example. This skill supplies guidance without robot, GPU or credential access. Check the [training repositories](../../references/product-repositories.md#ai-sapiens-k1) for task registration and submodule pins.

Identify the requested or installed Cyclo Lab or Cyclo MJLab release, container image and pinned submodules. Check the selected K1 revision's registered IDs, physics options and checkpoint parser before choosing commands.

1. If no backend is selected, ask “Which environment would you like to use: Cyclo Lab or Cyclo MJLab?” Briefly explain Isaac Lab versus MuJoCo. Preserve a backend already selected. The Cyclo Lab 3.2.0 guide selects Newton by default for K1 and offers PhysX at runtime. Preserve the training physics for evaluation. Older releases can use separate branches.
2. Read [training](references/training.md) and the selected backend's live setup and locomotion manual. Establish the actual host/executor, OS, GPU/driver, Docker/Compose, toolkit, free space and isolated project path. Never infer hardware resources from the host name. Inspect existing files before changes.
3. Produce a scoped preparation plan and exact commands for that checkout. Once authorized, prepare only that environment; installation, downloads, container creation and GPU jobs each need scope appropriate to the current request.
4. Verify submodules, branch/version and available task IDs. Propose the documented example, requested environment count and resource budget. Do not silently start the documented 4096-environment job. For an authorized run, use a real executor and record command, cwd, process/job ID, timestamps, log and checkpoint paths and stopping method per execution boundaries.
5. Evaluate a specific checkpoint in simulation and export it. Pin the selected run instead of relying on “latest”. Inspect falls, stability, velocity tracking and logs; do not invent a reward threshold. Preserve matched policy/config provenance.
6. Deliver preparation results, pending prerequisites, run status, reproducible evaluation command and exported paths. Hand off to Sim2Real preparation only on request.

Examples: “Prepare AI Sapiens walking-policy training”; “Use MJLab to evaluate my walking checkpoint”; “Prepare Cyclo Lab on a new workstation.”

Read [coverage and evidence levels](../../references/coverage.md) when describing support. Recheck the current original source using [retrieval rules](../../references/sources.md); report source failures and never equate a prepared command with execution.
