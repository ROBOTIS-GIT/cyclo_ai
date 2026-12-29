# Backend preparation and training

Use the [version check](../../../references/source-resolution.md) first. The Rev. 3 examples below follow the manuals checked on 2026-12-24. The development column describes the linked commits. Verify the target release, registered task, checkpoint parser and image before adapting the examples.

| Guide | Documented environment | Development snapshot |
|---|---|---|
| [Cyclo Lab](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_lab/) | Cyclo Lab 3.2.0, Isaac Sim 6.2.0, Isaac Lab 3.0.0. Select Newton (K1 default) or PhysX at runtime. | [extension.toml](https://github.com/ROBOTIS-GIT/cyclo_lab/blob/b625dffa0b1ba7969c1b2f15dabb1541abe9bc03/source/cyclo_lab/config/extension.toml#L1-L5) identifies Cyclo Lab 3.3.0. At the later commit, the [extension version](https://github.com/ROBOTIS-GIT/cyclo_lab/blob/fa320afe4ff289077d6baaa8ef97024aff0c98d0/source/cyclo_lab/config/extension.toml#L1-L5) and [Dockerfile label](https://github.com/ROBOTIS-GIT/cyclo_lab/blob/fa320afe4ff289077d6baaa8ef97024aff0c98d0/docker/Dockerfile.base#L18) read 3.4.0. Check the Isaac Lab submodule and base image. |
| [Cyclo MJLab](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_mjlab/) | Cyclo MJLab 1.1.x, Python 3.12 and MJLab 1.6.1. | [pyproject.toml](https://github.com/ROBOTIS-GIT/cyclo_mjlab/blob/6b4767a1dfe4e1bd48a4b453b2efdb8403f5aaac/pyproject.toml#L6-L16) identifies Cyclo MJLab 1.2.0 and pins MJLab 1.6.1, MuJoCo and mujoco-warp 3.11.0, and warp-lang 1.14.0. |

The [October 2026 records](../../../references/compatibility.json) describe older environments, including the separate `k1/isaacsim-6-newton` branch. Use them only when tracing those versions. Check each release's task IDs and flags. For example, a Rev. 1 Lab checkout may register `Cyclo-Velocity-Flat-K1-Rev1-Play-v0` separately. Never derive an ID by changing the revision or inserting `-Play`.

## Host setup

Check OS, GPU and driver (`nvidia-smi` if installed), Docker and Compose versions, NVIDIA Container Toolkit, storage, mounts and Git LFS. Review the GPU requirements for the selected image. Missing tools do not authorize system changes.

For a new authorized checkout, resolve the selected branch or tag to a full commit. Replace VERIFIED_REF with that branch or tag and NEW_DIRECTORY with an unused path. Check Git LFS and the download budget first. Choose one repository.

```bash
git clone --branch VERIFIED_REF https://github.com/ROBOTIS-GIT/cyclo_lab.git NEW_DIRECTORY
# Or use this command instead
# git clone --branch VERIFIED_REF https://github.com/ROBOTIS-GIT/cyclo_mjlab.git NEW_DIRECTORY
cd NEW_DIRECTORY
git rev-parse HEAD
```

Stop if HEAD differs from the resolved commit. Review submodule URLs and pins before fetching dependencies. The [Lab setup](https://github.com/ROBOTIS-GIT/cyclo_lab/blob/b625dffa0b1ba7969c1b2f15dabb1541abe9bc03/README.md#L30-L37) initializes only direct submodules with `git submodule update --init`. The MJLab guide uses `git submodule update --init --recursive`.

Review the Dockerfile, Compose mounts, container script and existing container names. Resolve collisions first. Lab can reuse a container from another checkout and MJLab can replace one with the same name. For authorized setup, the Lab guide calls `./docker/container.sh build` first. Both guides then use `./docker/container.sh start` and `./docker/container.sh enter`.

Start can build or download dependencies and initialize submodules. Verify the active image and mounts. Read task registrations as text first. The task-listing scripts run project code, so use them only in an authorized environment. The examples use 4096 environments. Agree on the actual resource budget before starting.

## Velocity training and evaluation

Before playback, record the exact checkpoint and preserve any earlier exports. Both players can overwrite `exported/policy.onnx` and `exported/policy.pt` when evaluating another checkpoint from the same run. Keep a separate copy and hashes for each checkpoint.

[Lab locomotion](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_lab/locomotion/) uses the same task ID and physics for training and playback. For PhysX, replace both `physics=newton_mjwarp` arguments with `physics=isaacsim_physx`. The visualizer controls rendering.

```bash
cd /workspace/cyclo_lab
python3 scripts/tools/list_envs.py
python scripts/reinforcement_learning/rsl_rl/train.py --task Cyclo-Velocity-Flat-K1-Rev3-v0 --num_envs 4096 --headless --visualizer none physics=newton_mjwarp
python scripts/reinforcement_learning/rsl_rl/play.py --task Cyclo-Velocity-Flat-K1-Rev3-v0 --checkpoint logs/rsl_rl/k1_rev3_velocity/RUN/model_ITERATION.pt --num_envs 16 --headless --visualizer none physics=newton_mjwarp
```

[MJLab locomotion](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_mjlab/locomotion/) uses a positional ID. Select a native viewer for desktop playback. For export without playback, the manual shows `--export-only`. The [Cyclo MJLab 1.2.0 player](https://github.com/ROBOTIS-GIT/cyclo_mjlab/blob/6b4767a1dfe4e1bd48a4b453b2efdb8403f5aaac/scripts/reinforcement_learning/play.py#L499-L505) uses [MJLab 1.6.1 parser settings](https://github.com/mujocolab/mjlab/blob/11ffee9816e1d0644e538854bfb8dd8acb82ebba/src/mjlab/__init__.py#L22-L33) that require an explicit Boolean value. For that combination, replace `--viewer native` with `--export-only True`. Automatic viewer selection can start a Viser server. Confirm network scope first.

```bash
cd /workspace/cyclo_mjlab
python scripts/list_envs.py
python scripts/reinforcement_learning/train.py Cyclo-Velocity-Flat-K1-Rev3-v0 --env.scene.num-envs 4096
python scripts/reinforcement_learning/play.py Cyclo-Velocity-Flat-K1-Rev3-v0 --checkpoint-file logs/rsl_rl/k1_rev3_velocity/RUN/model_ITERATION.pt --num-envs 1 --viewer native
```

## Motion tracking

- Both [Lab](https://github.com/ROBOTIS-GIT/cyclo_lab/blob/b625dffa0b1ba7969c1b2f15dabb1541abe9bc03/source/cyclo_lab/cyclo_lab/manager_based/mimic/beyondmimic/config/k1_rev3/__init__.py#L21-L39) and [MJLab](https://github.com/ROBOTIS-GIT/cyclo_mjlab/blob/6b4767a1dfe4e1bd48a4b453b2efdb8403f5aaac/source/tasks/beyondmimic/config/k1_rev3/__init__.py#L30-L43) register `Cyclo-BeyondMimic-K1-Rev3-Dance1` and `Cyclo-BeyondMimic-K1-Rev3-Dance2`. Use the same ID for train and play. The guides place Dance1 runs under `logs/rsl_rl/cyclo_beyondmimic_k1_rev3_dance1/`. Check the actual experiment name for each custom task.
- For world-model training, use the [Lab](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_lab/supermimic/) or [MJLab](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_mjlab/supermimic/) guide. Look up `Cyclo-SuperMimic-GenCoord-K1-Rev3-001`, `Cyclo-SuperMimic-MaxCoord-K1-Rev3-001` or `Cyclo-BlinkMimic-K1-Rev3-001` in the selected checkout. Inspect its runner, motion library and checkpoint selector. The guides use positional IDs and `scripts/reinforcement_learning/train.py` for these tasks on both backends.

Replace RUN and ITERATION with a specific checkpoint. Record the command, logs and evaluation results. For velocity and BeyondMimic, verify `params/agent.yaml`, `params/env.yaml`, `params/sim2real.yaml`, `exported/policy.onnx` and `exported/policy.pt`. Keep policy and config from one run, plus matching converted motion references for Mimic. Export alone cannot establish stability.

On failure, preserve outputs and isolate registration, version, memory or checkpoint errors. Correct conversion or export errors at that stage. Do not restart full training to fix them.
