---
name: cyclo
description: Choose a ROBOTIS product, find official manuals and code, or start a DYNAMIXEL, OMY, OMX, AI Worker or AI Sapiens workflow.
---

# Cyclo

For [ROBOTIS web manuals](../robotis-expert/references/retrieval.md#robotis-manuals), search and cite only `docs.robotis.com`. Skip retired e-Manual results.

Choose the skill by what the user wants to do. Use the [host's available tools](../../references/hosts.md) for local files, public documentation and source code. For explanations, comparisons, prices and code review, leave the device MCP idle. Never send private logs, configuration or credentials to public searches.

| Request | Skill |
| --- | --- |
| Find a product, compare platforms, check accessory compatibility or regional prices | [ROBOTIS product expert](../robotis-expert/SKILL.md) |
| Find code, trace an SDK call, debug a ROS 2, DHI or Zenoh integration | [ROBOTIS integration](../robotis-integrate/SKILL.md) |
| Choose actuators, interpret a Control Table, inspect or configure motors | [DYNAMIXEL expert](../dynamixel-expert/SKILL.md), including [custom devices and supplied tables](../../references/custom-control-tables.md) |

For example, use the product expert for an XM430 price, the DYNAMIXEL expert for its Goal Position units and integration for how a ROS controller sends that goal. For customer support, check [previous support answers](../../references/support-answers.md) against the applicable official source.

## Robot workflows

- [OMX](../omx/SKILL.md) covers [assembly, USB and installation](../omx-setup/SKILL.md), [ROS 2 control](../omx-control/SKILL.md), [teleoperation](../omx-teleop/SKILL.md) and [learning](../omx-learning/SKILL.md). Preserve a native LeRobot setup without adding ROS.
- [OMY](../omy/SKILL.md) covers [installation and connections](../omy-setup/SKILL.md), [ROS 2 control](../omy-control/SKILL.md), [Leader-Follower or keyboard operation](../omy-teleop/SKILL.md) and [demonstration learning](../omy-learning/SKILL.md). Use the exact OMY model's procedures.
- [AI Worker/FFW](../ai-worker/SKILL.md) covers [installation and connections](../ai-worker-setup/SKILL.md), [ROS 2 control](../ai-worker-control/SKILL.md), [Leader or VR operation](../ai-worker-teleop/SKILL.md) and [demonstration learning](../ai-worker-learning/SKILL.md).
- [AI Sapiens K1](../ai-sapiens-docs/SKILL.md) covers [connectivity](../ai-sapiens-connectivity/SKILL.md), [operation](../ai-sapiens-operation/SKILL.md), [control](../ai-sapiens-control/SKILL.md), [diagnostics](../ai-sapiens-diagnostics/SKILL.md), [motion sources](../ai-sapiens-motion-sources/SKILL.md), [video/Mimic](../ai-sapiens-video-mimic/SKILL.md), [walking](../ai-sapiens-walking/SKILL.md) and [Sim2Real](../ai-sapiens-sim2real/SKILL.md). For walking, ask which of Cyclo Lab and Cyclo MJLab to use if unspecified. Verify GMR, LeRobot and Cyclo Intelligence support against the K1 manual.

## Device access

For [first use](../../references/first-run.md), establish the goal and perform only the relevant local check. Avoid enabling hardware or installing unrelated dependencies. Read [execution boundaries](../../references/execution.md) and the [device runtime](../../references/device-runtime.md) before device work. Obtain any missing authorization for the specific operation and port or bus. Even listing ports, scanning or reading requires permission.

Use Cyclo MCP for device discovery, reads and authorized writes. Respect policy denials and failed preconditions. A register request never implies reset, reboot or flashing. Report documentation, mock execution, host invocation and physical results separately.
