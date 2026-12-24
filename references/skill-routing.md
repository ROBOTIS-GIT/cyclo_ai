# Choose a Cyclo AI skill

Start at the user's current step. If the task is clear, open its skill directly. For a request with several parts, use each relevant skill once and combine the results. Carry the exact model, revision, stack, evidence and authorized scope across steps. Skip completed work and ignore links that send the same task back to another skill. Ask only when a missing detail changes the next decision.

## Product research and source code

| Request | Skill |
| --- | --- |
| Compare platforms, check accessory compatibility, regional prices or stock, or find manuals and support for current or legacy products | [ROBOTIS product expert](../skills/robotis-expert/SKILL.md) |
| Select an actuator, interpret a Control Table, compare modes or units, or work with an authorized motor | [DYNAMIXEL expert](../skills/dynamixel-expert/SKILL.md), including [custom devices and supplied tables](custom-control-tables.md) |
| Find source, trace SDK calls, DHI, TableSync or ros2_control, or diagnose a build, ROS 2 or Zenoh integration failure | [ROBOTIS integration](../skills/robotis-integrate/SKILL.md) |

For a specific robot's setup or controller readiness, use its task skill below. Add integration when the question depends on code or release dependencies. For customer support, check [previous answers](support-answers.md) against the applicable official source.

## Robot workflows

Use the product link for model details, manuals and workflow choices. Keep each variant's procedures separate. Before giving version-sensitive commands for any robot, [check the target version](source-resolution.md). For recording demonstrations, datasets, training or inference, choose learning. For operator input, choose teleoperation.

| Product | Setup | Control | Teleoperation | Learning |
| --- | --- | --- | --- | --- |
| [OMX](../skills/omx/SKILL.md) | [Assembly, USB and installation](../skills/omx-setup/SKILL.md) | [ROS 2 and MoveIt](../skills/omx-control/SKILL.md) | [Leader-Follower or keyboard](../skills/omx-teleop/SKILL.md) | [Native LeRobot or Cyclo Intelligence](../skills/omx-learning/SKILL.md) |
| [OMY](../skills/omy/SKILL.md) | [Installation and connections](../skills/omy-setup/SKILL.md) | [ROS 2, packing and unpacking](../skills/omy-control/SKILL.md) | [Leader-Follower or keyboard](../skills/omy-teleop/SKILL.md) | [Demonstration learning](../skills/omy-learning/SKILL.md) |
| [AI Worker / FFW](../skills/ai-worker/SKILL.md) | [Installation and connections](../skills/ai-worker-setup/SKILL.md) | [ROS 2 and Cyclo Control](../skills/ai-worker-control/SKILL.md) | [Leader or VR](../skills/ai-worker-teleop/SKILL.md) | [Demonstration learning](../skills/ai-worker-learning/SKILL.md) |

Keep native OMX LeRobot workflows free of ROS dependencies. Preserve factory settings. Use the exact OMY model and distinguish the AI Worker Follower from its Leader.

## AI Sapiens K1

Use [K1 documentation](../skills/ai-sapiens-docs/SKILL.md) for specifications, architecture and feature availability. Check the current K1 manual for the requested feature. If an older reference mentions GMR and the current guide is silent, report its status as unverified.

- For USB, networking or SSH, use [connectivity](../skills/ai-sapiens-connectivity/SKILL.md). For power, RC modes, walking with the remote or emergency stops, use [operation](../skills/ai-sapiens-operation/SKILL.md).
- For impedance, ROS 2, Zenoh or Python joint states, use [control](../skills/ai-sapiens-control/SKILL.md). For prerequisites, service status and logs, use [diagnostics](../skills/ai-sapiens-diagnostics/SKILL.md).
- For Kimodo, SOMA-X conversion or UMR, use [motion sources](../skills/ai-sapiens-motion-sources/SKILL.md). For GEM-X, Soma-retargeter or imitation training, use [video/Mimic](../skills/ai-sapiens-video-mimic/SKILL.md).
- Use [walking](../skills/ai-sapiens-walking/SKILL.md) for locomotion training, evaluation and export. When preparing walking training, ask "Cyclo Lab or Cyclo MJLab?" if the backend is still unknown. For Mimic training, follow the video skill’s backend selection step. Answer comparisons, routing questions and deployment reviews directly.
- For policy assets, deployment preparation or MuJoCo Sim2Sim, use [Sim2Real](../skills/ai-sapiens-sim2real/SKILL.md).

## Device access

For research, comparisons, code review and explanations, use [source retrieval](retrieval.md) without device calls. A request to interpret a register or supplied table grants no access to a bus.

Follow [execution boundaries](execution.md) before commands or changes. For DYNAMIXEL hardware, read the [device runtime](device-runtime.md) and use Cyclo MCP. Port listing, scanning, reading and writing each require authorization for the requested scope. Preserve a concrete user command and ask only for missing scope or an ambiguous target, port or bus. Never bypass a denial or failed precondition. A register request never implies reset, reboot or flashing.

Keep robot connections, training jobs, deployment and robot motion within their separately authorized scopes. The device MCP supports authorized DYNAMIXEL goal writes. It cannot run training jobs or deploy policies.
