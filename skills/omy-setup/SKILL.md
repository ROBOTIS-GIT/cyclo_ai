---
name: omy-setup
description: Use when installing OMY software, identifying hardware and camera connections, preparing SSH or Docker access, setting up Cyclo Manager, or connecting an external PC through Zenoh.
---

# OMY Setup

Read [execution boundaries](../../references/execution.md). [Check the target version](../../references/source-resolution.md) on each host. The [software guide](../omy/references/sources.md) uses OpenMANIPULATOR's `jazzy` branch on both PCs. Compare their installed revisions and check Manager compatibility with the container's s6 agent before suggesting updates. Check [OMY host and container sources](../../references/product-repositories.md#omy) separately on each PC.

1. Establish model/revision, installed OMY OS/software and current setup stage. Separate robot PC from user PC and identify the host for each proposed command. Inspect existing checkout, containers and persistent volumes; do not replace a working installation to match a manual example.
2. Use the exact model's wiring illustrations. Confirm arm mounting, emergency stop, power and camera routing. In the AI3M set, the L100 connects to the F3M base. A standalone L100 connects to the user PC. The camera connects to the user PC through the included USB 3.0 hub. Verify the actual host before configuring a camera node. Do not probe devices merely to explain wiring.
3. For network/SSH, match the actual serial-labelled robot, reachable endpoint and trusted host-key fingerprint. Retrieve the setup/OS-specific access method; mixed username examples do not justify guessing credentials or disabling verification. Preserve a recovery path before network changes.
4. Inspect the documented OpenMANIPULATOR checkout, container helper and workspace mounts before authorized installation/update. Review device access, networking, ports and data persistence. Preserve dirty files and container data rather than blindly switching branches, pulling or recreating containers. Cyclo Manager belongs on the robot PC and creates persistent services; inspect existing setup first. Hand off user-PC Cyclo Intelligence to [learning](../omy-learning/SKILL.md).
5. Check the robot's Zenoh daemon, verified router endpoint and RMW/domain. For an external PC, check the learning setup guide's client settings for the camera and Cyclo Intelligence. Its `lerobot_server` uses a separate PC daemon connected to the robot router. Check for existing services first and prefer session-local settings.
6. Establish physical packing state before any startup proposal. The unpack procedure immediately moves the arm and applies only to its documented packed posture. Unknown or already-unpacked state must not trigger it. Preparing software or verifying SSH does not authorize unpacking or initialization; route that physical operation to [control](../omy-control/SKILL.md).

Report host/cwd, revision, connection/configuration evidence and pending steps. Without an authorized endpoint, provide commands/checks as unexecuted preparation.

Example: "Prepare OMY-F3M access from my user PC without moving the arm."

For wrist-camera connectivity questions, consult the [OMY support case](../../references/support-answers.md) alongside the current hardware guide.
