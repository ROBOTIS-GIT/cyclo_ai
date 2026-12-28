---
name: omx-setup
description: Use when assembling OMX, identifying Leader and Follower USB ports, installing native LeRobot or OpenMANIPULATOR ROS 2, or configuring OMX Docker, Cyclo Manager or Zenoh.
---

# OMX Setup

Read [execution boundaries](../../references/execution.md). [Check the target version](../../references/source-resolution.md) against the [setup guide](../omx/references/sources.md). The ROS guide clones OpenMANIPULATOR without a branch pin. Resolve that checkout to a commit before relying on its Docker helper or launch defaults. For board identification, consult the [OMX bridge sources](../../references/product-repositories.md#omx) before suggesting firmware changes.

1. Identify OMX-L/F roles, software revision, host OS and chosen stack. Preserve native LeRobot or ROS 2/Cyclo Intelligence already selected. If the next installation depends on an unknown stack, resolve that choice first. Inspect existing environments, checkouts and containers before changes; do not import OMY's onboard-PC/SSH topology.
2. Use the arm-specific assembly guide for mounting, reference marks and power/cables. Disconnect power before cable assembly. The ROS hardware guide connects both arms and a USB camera to the PC. Verify the actual camera and whether the task needs it. Preserve factory IDs and offsets. Skip generic motor setup and calibration. Modified or repaired hardware needs its own verified recovery procedure.
3. For authorized port identification, physically distinguish Leader and Follower and record their actual USB serial identities. Do not infer roles from tty numbering. Follow the selected guide's one-device-at-a-time identification only when disconnecting is safe and no process commands the arm. Match stable by-id paths or verified udev aliases. Persistent rules require actual vendor/serial attributes and scoped host changes, not copied sample values.
4. For ROS 2, inspect USB mounts and volumes. Trace each `port_name` from `omx_ai.launch.py` into `omx_l_leader_ai.launch.py` and `omx_f_follower_ai.launch.py`. Prefer supported per-run overrides. If the checkout requires file edits, preserve originals and record the change. The guide uses the CLI and a Zenoh daemon on the user PC. Check existing routers, RMW and domain. If the user selected Cyclo Manager, verify its installed profiles and persistent services before changes.
5. For native LeRobot, check the selected Python environment, package extras and OMX drivers for DYNAMIXEL support. Do not install ROS, Cyclo Manager or Zenoh as a native-only prerequisite. Keep native and ROS processes from owning the same device simultaneously.

Report host, stack/revision, verified role-to-port mapping and observed setup results. Installation or USB identification does not authorize homing, torque or teleoperation. Hand off readiness to [control](../omx-control/SKILL.md) or [teleoperation](../omx-teleop/SKILL.md).
