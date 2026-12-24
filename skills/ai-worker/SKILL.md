---
name: ai-worker
description: Use when asking about ROBOTIS AI Worker or FFW models, official manuals, specifications, supported workflows, or which AI Worker task skill to use.
---

# AI Worker

For software questions, [identify the requested or installed version](../../references/source-resolution.md) before choosing a workflow. Match the physical Follower and revision to the [official sources](references/sources.md). Retrieve the relevant manual sections and answer in the user's language with exact citations and version limits. Do not contact a robot for an explanation. Use the [AI Worker repositories](../../references/product-repositories.md#ai-worker) to identify the package that owns a sensor, hand, controller or policy.

Keep BG2, SG2, BH5, SH5, W1 and W2 procedures distinct. Some guides use F1 and F2 for W1 and W2. Check the [model names for each interface](references/sources.md#model-names-by-interface) before translating a label into a launch argument. The Leader is a separate input device. Ask only for missing details needed for the next decision.

## Choose a workflow

- [Setup](../ai-worker-setup/SKILL.md) covers installation, SSH, networking, Docker, Cyclo Manager and external-PC Zenoh.
- [Control](../ai-worker-control/SKILL.md) covers ROS 2 bringup, controller status, joint interfaces, Cyclo Control and motion commands.
- Use [teleoperation](../ai-worker-teleop/SKILL.md) for A1, A2, LG2 or VR input.
- Use [learning](../ai-worker-learning/SKILL.md) for recording, dataset conversion, training, evaluation and inference.
- Consult [ROBOTIS integration](../robotis-integrate/SKILL.md) for DHI implementation, ros2_control lifecycle or TableSync.
- Consult [DYNAMIXEL expert](../dynamixel-expert/SKILL.md) for individual actuator Control Tables.

For a full workflow, follow setup, control readiness, teleoperation, then learning. Resume at the user's current stage. Fetch the platform's own simulation/navigation manual when requested. K1 walking, GEM-X/Mimic and K1 Sim2Real procedures do not establish AI Worker support.

Read [execution boundaries](../../references/execution.md) before commands or changes. AI Worker execution, training services and credentials require separate access. Report prepared commands, observed execution and remaining prerequisites separately.

> "My W2 manual says F2. Which robot type should I use for recording?"
