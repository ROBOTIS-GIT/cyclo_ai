---
name: ai-sapiens-motion-sources
description: Prepare AI Sapiens source motions with Kimodo or SOMA-X and retarget them to K1 with UMR or Soma-retargeter for Mimic training.
---

# Ai Sapiens Motion Sources

Read [execution boundaries](../../references/execution.md) before commands or changes. Use the [source map](../../references/sources.md) for the relevant manual and [match the software version](../../references/source-resolution.md) before relying on an example. This skill supplies guidance without robot, GPU or credential access. Check the [motion repositories](../../references/product-repositories.md#ai-sapiens-k1) for format support and pinned model assets.

Identify the motion format and target K1 revision first. Check the chosen fork, commit, submodule pins, parser and model profile. Kimodo's BVH export and UMR's K1 support depend on the selected branch.

1. Classify input and purpose: text prompt/constraints, raw SMPL-family or AMASS/MHR motion, existing SOMA BVH/NPZ, or video. Ask only the missing choice. For video reconstruction or existing SOMA BVH/NPZ with Soma-retargeter, see [video/Mimic](../ai-sapiens-video-mimic/SKILL.md). For UMR, check the input-specific requirements below.
2. For text read [Kimodo](references/kimodo.md); for human-model conversion read [SOMA](references/soma.md). Fetch the matching official section and read the selected checkout’s parser. Preserve source format, units, frame rate, clip and licensed model identity.
3. Check task-local environment, real executor, model access/license and download budget before installation/generation. Do not create credentials, accept licenses or start a text-encoder/demo service implicitly. Model auto-download and localhost servers are real effects.
4. Prepare reproducible commands and output checks. Generated human/kinematic motion is not a K1 policy or contact-feasibility proof. Inspect motion and retarget to K1, then use the selected Lab/MJLab converter and custom Mimic task. Preserve artifacts instead of deleting source data.
5. On inaccessible/gated models, mismatched identity family, missing tools modules, malformed input or unsupported K1 guide, stop the affected stage and give the exact prerequisite. Do not guess formats from extensions alone or turn a G1 motion CSV into K1 by renaming it.

## UMR for K1 Rev. 3

The [UMR guide](https://docs.robotis.com/docs/systems/aisapiens/motion_generation_retargeting/umr/) uses `ROBOTIS-GIT/UMR` branch `feature-k1-smplh-support` and `ai_sapiens` tag `0.7.1`. Resolve both before setup. Use a separate Python 3.12 environment with a compatible CUDA build.

- Select the matching defaults and licensed assets for FlowHMR SMPL-H NPZ, converted SMPL-X NPZ or SOMA BVH. For Kimodo and GEM-X, use the human BVH with `SOMA_neutral.npz`. Check the rest pose. A robot CSV or generic NPZ cannot stand in for the BVH.
- Copy `robot_configs/humanoid_retarget_robotis_ai_sapiens_k1_example.json` for ROBOTIS K1. The Booster K1 profile targets a different robot. The [example profile](https://github.com/ROBOTIS-GIT/UMR/blob/7b12a01f8cb35989b96173cad945e5f3d4601cdc/robot_configs/humanoid_retarget_robotis_ai_sapiens_k1_example.json#L1-L8) points to an older model. Set `robot.xml` to the verified absolute path to `ai_sapiens_description/mujoco/k1_rev3/k1.xml` and keep `add_freejoint_root=false`.
- Review `scripts/humanoid_retarget_pipeline.py` and the resolved motion settings before proposing a run. Use a fresh output path for each clip or model change. Even with `--skip-view`, the pipeline can train or reuse a correspondence model.
- Review `_umr_qpos.npz` in UMR playback. Send the matching `_umr.csv` to the [backend converter](../ai-sapiens-video-mimic/references/motion.md) for a training NPZ and deployment CSV. Keep both original exports.

Examples: “I want to generate K1 motion from a text prompt”; “Convert an AMASS file to SOMA”; “The tools module is missing after installing py-soma-x.”
