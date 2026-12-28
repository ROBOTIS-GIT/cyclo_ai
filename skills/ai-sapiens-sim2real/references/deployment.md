# Deployable assets and target verification

Read [Sim2Real](https://docs.robotis.com/docs/systems/aisapiens/development_guide/sim2real/), [SSH](https://docs.robotis.com/docs/systems/aisapiens/development_guide/ssh/), [Sim2Sim](https://docs.robotis.com/docs/systems/aisapiens/development_guide/sim2sim/) and the current operation/RC guide before target actions. These examples are plans, not executed transfers or launches.

The SSH manual documents serial on the back label or controller LCD (SE button) and hostname k1-<SERIAL>.local on a shared reachable network. Example syntax after independent identity and host-key verification: `ssh root@k1-SERIAL.local`. Treat SERIAL as a placeholder and validate its literal value before constructing a command; do not interpolate untrusted strings into a shell. Use actual configured authentication. A documented factory account is not evidence of current credentials. DNS/mDNS resolution and a familiar hostname alone do not prove robot identity. Never disable StrictHostKeyChecking or auto-accept a changed key. Stop on mismatch; ask for physical label/authorized inventory and trusted fingerprint. There is no serial lookup service bundled here.

## Check the export locally

Use the directory containing the loaded [SKILL.md](../SKILL.md) as `<absolute-skill-dir>`. Verify that [scripts/asset_audit.py](../scripts/asset_audit.py) resolves inside that installation. Never search the training workspace for a copy. If you cannot locate the installed helper, inspect the files manually and report that the audit did not run.

Use Python 3.10 or later. On Windows use a verified launcher such as `py -3` and Windows paths. Substitute the actual absolute paths and keep each path quoted. Choose the command for the exported policy.

```bash
python3 -I -B "<absolute-skill-dir>/scripts/asset_audit.py" --run "<absolute-run-dir>" --kind velocity
python3 -I -B "<absolute-skill-dir>/scripts/asset_audit.py" --run "<absolute-run-dir>" --kind mimic --motion "<absolute-motion-csv>"
```

The read-only helper checks that the files are nonempty regular files and that the policy and config reside in one run. It rejects symlinks and returns a SHA-256 inventory. A converted motion file can reside outside the run. The operator must verify that it matches the training motion. Layout checks cannot detect files copied from another run or verify ONNX inference, YAML semantics, FPS or hardware safety.

## Stage the assets

Identify the loaded `ai_sapiens_sim2real/config/k1_config.yaml` and read its `policy_asset_roots` in order. The [0.8.0 configuration](https://github.com/ROBOTIS-GIT/ai_sapiens/blob/dbccbbbb2041fbb01bb61e3d45b1ce06b01a32db/ai_sapiens_sim2real/config/k1_config.yaml#L30-L33) lists the package root before an external mount. The first matching directory wins. Check for collisions and stale installed copies. Under the selected root, stage `locomotion/velocity/NAME/` for velocity or `mimic/NAME/` for Mimic. Preserve exported/policy.onnx, params/sim2real.yaml and for Mimic params/<motion_reference>.csv. Keep raw Soma-retargeter and UMR CSV files separate from the converted deployment reference. Record original paths, hashes and task/run/commit in a task-local release record.

For velocity, add a state_behaviors entry with kind: policy and the new asset path, then change only existing Velocity.run. Preserve transitions. For Mimic, add kind: mimic, asset and motion, a new state with parent: Mimic and matching run, and an unused RC selector. Mimic is an abstract parent, not a directly selectable mode. Inspect actual config before choosing selector codes; do not replace existing mappings. Preserve backup and prepare a minimal diff plus explicit restore steps before transfer.

Review policy_joints versus robot_joint_order names/order, observation/action definitions and order, scales/offsets/clips and ONNX dimensions. For SuperMimic and BlinkMimic, verify that the installed controller implements the observations required by the selected method before deployment. Startup size checks can miss semantic errors. Review motion reference, FPS and playback range against training. Require operator review of these facts rather than asserting compatibility from layout.

Prepare an isolated checkout and container matching the target runtime. Check the [launch wrapper](https://github.com/ROBOTIS-GIT/ai_sapiens/blob/dbccbbbb2041fbb01bb61e3d45b1ce06b01a32db/run_k1_tmux.sh#L28-L89) and [MuJoCo launch](https://github.com/ROBOTIS-GIT/ai_sapiens/blob/dbccbbbb2041fbb01bb61e3d45b1ce06b01a32db/ai_sapiens_bringup/launch/k1_mujoco.launch.py#L32-L97). This version accepts `--model=k1_rev1`, `--model=k1_rev2` or `--model=k1_rev3`. The default is Rev. 3. Confirm the description, controller order and safety profile match the export. Check hardware isolation before launch. Without `--sim`, this wrapper selects hardware bringup.

For an authorized Rev. 3 simulation, use the same assets and configuration from `~/ros2_ws/src/ai_sapiens`. The [wrapper replaces an existing tmux session](https://github.com/ROBOTIS-GIT/ai_sapiens/blob/dbccbbbb2041fbb01bb61e3d45b1ce06b01a32db/run_k1_tmux.sh#L127-L133) even with `--sim`. It defaults to `ai_sapiens`. In the isolated environment, verify that `tmux has-session -t NAME` finds no matching session and the server is accessible. Set `SIM_SESSION` to that unused name. Stop on any ambiguity. Choose one input.

```bash
./run_k1_tmux.sh "${SIM_SESSION:?verify an unused session name first}" --sim --model=k1_rev3 --keyboard
# For a different input, replace --keyboard with --radiomaster-usb or --dualsense.
```

Confirm mujoco_hardware_interface and an isolated ROS/network context, with no real hardware services reachable. Inspect simulation gantry, Damping/ReadyPose and policy behavior. Container/network preparation is still an actual operation needing a real host, not an offline test provided by this package.

Before an authorized robot file transfer: resolve target identity, validate destination and free space, back up the exact config/assets, record remote original hashes and new hashes, stage a new version folder, inspect the config diff and verify bytes after transfer. Rollback restores prior config/assets from the recorded backup and verifies hashes. Restart/mode changes belong to a separately authorized live-operation plan with onsite operator.

A ROS launch normally publishes commands. Even a documented publisher-disabled diagnostic launch is a robot runtime action requiring authorization and does not prove actuator safety. Never launch it during asset inspection. Keep operator RC input and failsafes. API authority needs RC toggle plus heartbeat; heartbeat loss must not be presented as an emergency-stop guarantee. Use the current manual for actual Damping and shutdown behavior.

For an existing trusted export record, use optional [manifest consistency](provenance.md). It detects changed bytes and run/kind metadata conflicts against the supplied record, not original provenance or semantic compatibility.
