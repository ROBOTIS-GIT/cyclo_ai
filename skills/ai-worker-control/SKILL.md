---
name: ai-worker-control
description: Use when inspecting AI Worker ROS 2 controllers or joint state, preparing bringup, diagnosing control readiness, or using Cyclo Control joint and Cartesian commands.
---

# AI Worker Control

Read [execution boundaries](../../references/execution.md) and [identify the installed or requested version](../../references/source-resolution.md) of `ai_worker` and any Manager or Cyclo Control component in use. Read the [bringup or control guide](../ai-worker/references/sources.md#control-and-teleoperation) and check the [model names for the selected interface](../ai-worker/references/sources.md#model-names-by-interface). Local configuration analysis does not require robot access. Trace [FFW planning, hand and sensor packages](../../references/product-repositories.md#ai-worker) separately from the motion controller.

1. Identify the actual Follower model, revision and execution host. Distinguish status checks, simulation, mock hardware and physical control. For missing network discovery use [setup](../ai-worker-setup/SKILL.md).
2. For diagnosis, inspect supplied launch arguments, logs, robot description and controller configuration first. On an authorized running ROS graph, inspect RMW, domain, Zenoh reachability, controller-manager namespace, lifecycle states, hardware interfaces, joint names and bounded joint feedback. Derive names from the actual graph or configuration. Do not start services or enable torque to obtain status.
3. For bringup, trace the Manager profile or CLI command to the installed `ffw_bringup/launch` file and its controller and initial-position YAML files. Check existing services, Zenoh, ports, sensors, simulation and mock hardware separately. Check how the launch handles `init_position` and any overrides. On AI Worker 2.5.3, BH5 and SH5 Follower launches support mixed HX5-D20 Rev.2 and Rev.3 hands through `hand_left` and `hand_right`. Each inherits `hand` unless overridden. Verify that each resolved revision matches the physical hand, its robot description, and its side-specific controller YAML before startup. In these Follower launches, `auto` detects hands on hardware and resolves to Rev.2 in simulation or mock mode. The dedicated Gazebo and description launches accept explicit revisions. Physical bringup can move the robot. Confirm the intended pose, actuation scope, clear workspace and emergency stop before startup. A green service indicator alone cannot establish motion readiness.
4. For Cyclo Control, match the actual Follower model and installed interfaces. Read the relevant Cartesian, joint or bimanual section and source definitions for units, frames, joint order, timing and command semantics. Validate feedback and controller claims before preparing a bounded command. Do not bypass the active control layer with raw actuator writes. Collision filtering is not a guarantee of safe motion around people or obstacles.
5. Live actuation needs the concrete robot, bounded target, onsite operator and verified stopping method. After authorized execution, inspect actual feedback and logs. Stop on stale state or unexpected movement. Never describe a prepared command as a successful motion.

Use [ROBOTIS integration](../robotis-integrate/SKILL.md) for DHI lifecycle/TableSync or source-level faults. Hand operator input to [teleoperation](../ai-worker-teleop/SKILL.md) and policy execution to [learning](../ai-worker-learning/SKILL.md).

> "Check my W1 controller status before any movement."
