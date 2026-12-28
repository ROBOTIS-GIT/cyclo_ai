# Video to Mimic

Authoritative pages: [GEM-X](https://docs.robotis.com/docs/systems/aisapiens/motion_generation/gem-x/), [Soma-retargeter](https://docs.robotis.com/docs/systems/aisapiens/motion_generation_retargeting/soma_retargeter/), [Lab Mimic](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_lab/mimic/) and [MJLab Mimic](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_mjlab/mimic/). Review current instructions before running.

Use the ROBOTIS forks, git submodules and LFS assets, Python 3.12+ and a compatible CUDA/PyTorch stack for GEM-X. Follow its live setup guide in a separate venv. Scope model and dependency downloads explicitly. The [GEM-X demo](https://github.com/ROBOTIS-GIT/GEM-X/blob/db9443389c48b247b7939dea72c9ec60fbb219a2/scripts/demo/demo_soma.py#L431-L468) can download a checkpoint even when an explicit `--ckpt` path points to a missing file. Verify all local model and auxiliary files before offline use. Keep the training container separate. Check GEM-X's `third_party/soma-retargeter` pin and the retargeter's nested robot description before applying instructions from a standalone checkout.

```bash
# New authorized checkout only:
git clone --branch VERIFIED_BRANCH_OR_TAG https://github.com/ROBOTIS-GIT/GEM-X.git
cd GEM-X
# Confirm HEAD and review submodule sources before initializing them
git rev-parse HEAD
# git submodule update --init --recursive
# After following its documented environment/assets install, from GEM-X root:
python third_party/soma-retargeter/tools/generate_ai_sapiens_retarget_mjcf.py --check
python scripts/demo/demo_soma.py --video /data/clip.mp4 --output_root NEW_OUTPUT_DIRECTORY --ckpt inputs/pretrained/gem_soma.ckpt --retarget --robot ai_sapiens_k1
```

Use a fresh `NEW_OUTPUT_DIRECTORY` for each input or checkpoint. The [video preparation step](https://github.com/ROBOTIS-GIT/GEM-X/blob/db9443389c48b247b7939dea72c9ec60fbb219a2/scripts/demo/demo_soma.py#L131-L143) can reuse a same-name clip with the same frame count or write a 30 FPS copy. Cached predictions can also survive an input change. Compare timing against the original video and confirm the selected person and clip boundaries. Review overlay/global renders, K1 retarget preview, the matching BVH and clip_retarget_ai_sapiens_k1.csv under `NEW_OUTPUT_DIRECTORY/clip/`. Reconstruction can fail with occlusion, camera motion or poor scale. Never claim visual similarity establishes safe contact dynamics.

For existing SOMA BVH/NPZ, use the standalone ROBOTIS soma-retargeter fork from its repo root. Requires venv 3.12+, LFS/submodules; headless CPU is supported. Missing STL files require checking the AI Sapiens submodule/LFS, not overwriting MJCF with --force. Validate MJCF dimensions using its documented helper. `--check` does not generate or overwrite.

```bash
python tools/generate_ai_sapiens_retarget_mjcf.py --check
python ./app/bvh_to_csv_converter.py --config ./assets/default_ai_sapiens_bvh_to_csv_converter_config.json --viewer null --input /data/motion.bvh --output-dir /data/k1-output
```

The AI Sapiens config uses target `ai_sapiens` and exports 23 joint columns. The Soma-retargeter guide uses a `k1_rev1` URDF. Before converting for Rev. 3, compare the source and target model, joint order, units, limits and contact poses. Stop if the mapping remains unclear. Raw SMPL/SMPL-H/SMPL-X NPZ requires the optional SOMA-X installation and matching licensed human model; inspect the relevant section for --human-model use. A mismatch is a stopping condition, not permission to coerce or rename the schema. SOMA BVH does not need that model. Inspect units/FPS/header against the current converter; fallback FPS is not a measured FPS.

## Convert the motion for the selected backend

Keep the original files. Use `soma_retargeter_csv_converter.py` for a headered `*_soma.csv`. For [UMR](../../ai-sapiens-motion-sources/SKILL.md), use `csv_to_npz.py` with `*_umr.csv`. The UMR `*_umr_qpos.npz` is for playback. Check the CSV schema and quaternion order first. Both converters produce a new training NPZ and a separate deployment CSV.

The examples use Rev. 3, a 30 FPS source and 50 FPS output. Verify the actual input rate and training rate. Place a copy of the reviewed CSV under the selected motion directory. Use just one conversion per output path, and choose a fresh name for each variant. Confirm the installed Lab converter's launcher accepts `--viz none` before using that manual example. Its options can differ from the training script's.

```bash
# Cyclo Lab, from /workspace/cyclo_lab
motion=source/cyclo_lab/data/motions/K1_rev3/my_motion
python3 scripts/tools/motion/soma_retargeter_csv_converter.py -f "$motion/my_motion_soma.csv" --input_fps 30 --output_fps 50 --robot k1_rev3 --output_name "$motion/my_motion.npz" --viz none
# For UMR, replace the preceding conversion with this command
# python3 scripts/tools/motion/csv_to_npz.py -f "$motion/my_motion_umr.csv" --input_fps 30 --output_fps 50 --robot k1_rev3 --output_name "$motion/my_motion.npz" --viz none
```

```bash
# Cyclo MJLab, from /workspace/cyclo_mjlab
motion=source/assets/motions/K1_rev3/my_motion
model=third_party/ai_sapiens/ai_sapiens_description/mujoco/k1_rev3/k1.xml
python scripts/tools/motion/soma_retargeter_csv_converter.py -f "$motion/my_motion_soma.csv" --input_fps 30 --output_fps 50 --model "$model" --output_name "$motion/my_motion.npz"
# For UMR, replace the preceding conversion with this command
# python scripts/tools/motion/csv_to_npz.py -f "$motion/my_motion_umr.csv" --input_fps 30 --output_fps 50 --model "$model" --output_name "$motion/my_motion.npz"
# Validate and preview the chosen conversion
python scripts/tools/motion/replay_npz.py --model "$model" -f "$motion/my_motion.npz" --validate-only
python scripts/tools/motion/replay_npz.py --model "$model" -f "$motion/my_motion.npz" --loop
```

Inspect both outputs. Review the converted motion for timing, joint limits, foot contacts and loop transitions before training. Record which input, converter, model and settings produced each file.

## Register a custom BeyondMimic task

Copy `dance1_env_cfg.py` to `my_motion_env_cfg.py`, point `TRAJECTORY_FILE` at the new NPZ and inspect the neighboring `__init__.py`. The Rev. 3 examples use one unique ID such as `Cyclo-BeyondMimic-K1-Rev3-MyMotion` for train and play.

- Lab uses `source/cyclo_lab/cyclo_lab/manager_based/mimic/beyondmimic/config/k1_rev3/`. Follow the Gym registration and runner in that directory.
- MJLab uses `source/tasks/beyondmimic/config/k1_rev3/`. Rename and import the new factory. Supply both train and play configurations to `register_mjlab_task` with the matching runner.

Show the diff and verify the registration. With execution authorized, use `python3 scripts/tools/list_envs.py` in Lab or `python scripts/list_envs.py --keyword MyMotion` in MJLab. Evaluate an exact checkpoint against its reference. MJLab's guide uses `--reference-ghost-offset 1.4,0,0` for side-by-side review. Keep the converted deployment CSV with the same-run ONNX/config for Sim2Real review. For SuperMimic or BlinkMimic, use the separate [world-model workflow](../../ai-sapiens-walking/references/training.md#motion-tracking).
