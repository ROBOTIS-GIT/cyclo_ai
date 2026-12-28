---
name: omy-learning
description: Use when collecting OMY demonstrations, reviewing or converting datasets, training imitation policies, evaluating checkpoints, or preparing Cyclo Intelligence model inference for OMY.
---

# OMY Learning

Read [execution boundaries](../../references/execution.md). [Check the target version](../../references/source-resolution.md) against the [OMY learning guide](../omy/references/sources.md). Match the robot's OpenMANIPULATOR launch files to the user PC's Cyclo Intelligence checkout, pinned LeRobot submodule and container image. Preserve a selected supported legacy workflow. AI Worker and K1 examples do not establish OMY support. For [OMY simulation tasks](../../references/product-repositories.md#omy), inspect the selected Lab registry before adapting an imitation learning example.

1. Identify OMY model/revision, current stage and the robot, recording/camera and training hosts. The documented OMY SBC Manager environment does not include Cyclo Intelligence; prepare it on the appropriate user/external PC instead of treating a missing robot-side button as a failure. Recording/data tools can run without a GPU; check GPU requirements separately for training and inference.
2. The F3M tutorial selects `omy_f3m`. Verify the installed config against the joint, action and camera schema. If missing, check release support before proposing changes. Never substitute F1/F2 or assume the 3M has the same gripper. Confirm robot and camera topics through [teleoperation](../omy-teleop/SKILL.md) within the authorized scope.
3. Check configured topics, camera keys, measured rates and timestamps. Record a short episode, then inspect playback, images, joints and task/subtask labels before larger collection. Record dataset identity and host/container output paths; only configured topics are collected.
4. Review and preserve originals before deletion, renumbering or merging. Convert compatible episodes into the format supported by the selected training version, using measured camera rates for FPS. Keep source-to-output provenance and joint/image/action ordering. Dataset/model upload or transfer requires an explicitly requested destination; keep credentials out of logs.
5. The ACT tutorial trains in Cyclo Intelligence's `lerobot_server` container on the user PC. Check `docker/container.sh` for `start-lerobot` and `enter-lerobot`, then verify the installed `lerobot-train` options and mounted dataset and output paths. Pin dataset, framework and policy versions. Confirm inference support, GPU resources, budget, checkpoints, logs and stop procedure before an authorized job. A checkpoint alone cannot prove completion or quality.
6. Match the checkpoint to the robot, camera and action schema, normalization and backend. Verify the local Zenoh daemon for `lerobot_server` connects to OMY. Check the recorded start pose and stop teleoperation before Follower-only bringup. The guide uses `omy_f3m_follower_ai.launch.py` with `ros2_control_type:=omy_f3m_smooth`. Verify this option and exclusive control on the robot. Inspect predictions in the 3D viewer before Real Robot Deploy. Repositioning, physical bringup and deployment each need concrete motion authorization and [control](../omy-control/SKILL.md) readiness.

Deliver reproducible dataset/checkpoint paths, preparation results and observed run status; mark unavailable execution pending.
