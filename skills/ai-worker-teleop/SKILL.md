---
name: ai-worker-teleop
description: Use when setting up or troubleshooting AI Worker teleoperation with an A1, A2 or LG2 Leader, or a VR headset and ROBOTIS Vuer.
---

# AI Worker Teleoperation

Read [execution boundaries](../../references/execution.md) and [check the target revision](../../references/source-resolution.md) of `ai_worker`. For VR, check `robotis_applications` and `cyclo_control` separately. Retrieve the selected Leader or VR guide from [official sources](../ai-worker/references/sources.md#control-and-teleoperation). Load both only when comparing or switching workflows. Check the [VR source dependencies](../../references/product-repositories.md#ai-worker) for the Vuer revision selected by the container.

1. Identify the Follower model and revision separately from the A1, A2, LG2 or VR input device. Confirm the installed software, robot/user-PC placement and current stage. Route missing SSH/Zenoh to [setup](../ai-worker-setup/SKILL.md) and controller readiness to [control](../ai-worker-control/SKILL.md). Do not select a Follower from the Leader name.
2. For a physical Leader, check wiring and joint alignment marks. Never compensate for misalignment with guessed offsets. Inspect which Leader a combined launch includes. Use separate launches if the pairing differs. Check the actual Leader `style` setting before giving engagement, pause and release instructions. Pausing the arms does not stop a separate inference program or replace an emergency stop.
3. For VR, verify the headset, Vuer host, endpoint and transport requirements. Prepare the documented calibration and ready pose. Check the [publisher and controller model names](../ai-worker/references/sources.md#model-names-by-interface) in both installed launch files. For W1/W2, the publisher may share a model alias. The motion controller must match the actual Follower. Verify endpoint and certificate identity. Do not disable security checks globally or expose ports.
4. Inspect existing Zenoh, cameras, publishers and motion controllers before starting duplicates. Confirm input and feedback visibility before engagement. Treat physical initial-pose changes, follower bringup and teleoperation engagement as actuation, even if described as setup. Require an onsite operator, clear workspace, bounded initial movement and a known release/stop method before authorized operation.
5. Check release behavior, tracking loss and stale input in the installed implementation. Never assume a watchdog will stop the robot. Disengage and stop on unexpected motion. Report each process, host, selected model, calibration state and observed result separately.

For demonstrations, hand off to [learning](../ai-worker-learning/SKILL.md) after robot and camera readiness. Starting teleoperation alone does not establish that data is being recorded.

> "My W1 VR publisher rejects f2. Which model does this version accept?"
