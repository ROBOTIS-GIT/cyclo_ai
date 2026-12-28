# OMX official sources

Use only `docs.robotis.com` for [ROBOTIS manuals](../../../references/retrieval.md#robotis-manuals). We checked the ROS and Cyclo Intelligence guides on 2026-12-24. [Match the target version](../../../references/source-resolution.md) before giving commands. If a page is unavailable, report the gap and use dated evidence or supplied files. A manual cannot verify USB identity, authorize execution or establish physical readiness.

## Product, assembly and setup

- The [introduction](https://docs.robotis.com/docs/systems/omx/introduction/) distinguishes OMX-L, OMX-F and the OMX-AI set. Check the workspace even when a product supports automatic homing.
- Follow the [assembly guide](https://docs.robotis.com/docs/systems/omx/quick_start_guide/assembly_guide/) for the correct arm's reference marks, wiring and camera mount. Keep each arm's actuator map separate.
- The [hardware guide](https://docs.robotis.com/docs/systems/omx/quick_start_guide/setup_hardware/) shows how to clamp the arms, power the Follower and connect the arms and camera to the PC over USB.
- The [ROS 2 software guide](https://docs.robotis.com/docs/systems/omx/quick_start_guide/setup_software/) uses the OpenMANIPULATOR container and separate OpenRB serial paths. Check each device's identity and how the installed launches pass `port_name`. Native LeRobot skips this ROS setup.

## ROS control and teleoperation

- The [bringup guide](https://docs.robotis.com/docs/systems/omx/quick_start_guide/bringup/) starts Zenoh from the CLI and lists the launches for each mode. Check for a running router before starting another. If a PC already uses Cyclo Manager, verify its installed profile, service state and ports.
- [Teleoperation](https://docs.robotis.com/docs/systems/omx/quick_start_guide/teleoperation/) uses `omx_ai.launch.py`. The Follower moves to its start pose and then follows the Leader. Confirm the Leader's folded pose before startup and support the Follower before shutdown.
- The [MoveIt 2 guide](https://docs.robotis.com/docs/systems/omx/quick_start_guide/operation_guide/robot_control/) uses standalone `omx_f.launch.py` for MoveIt, GUI and keyboard control. Distinguish planning, execution and pose commands.
- [Cyclo Control](https://docs.robotis.com/docs/systems/omx/advanced_features/cyclo_control/) uses Follower-only bringup. Check MoveL/MoveJ frames, joint and gripper ordering and duration in the selected release. Collision filtering cannot guarantee safety.

## Cyclo Intelligence learning

- [Setup](https://docs.robotis.com/docs/systems/omx/imitation_learning/setup/) covers the PC containers, Zenoh, USB camera and `omx_f` robot type. Inspect the installer and submodule revisions before changes.
- [Recording](https://docs.robotis.com/docs/systems/omx/imitation_learning/data_recording/) covers demonstrations and dataset creation. Verify configured topics, camera views and timestamps before collecting more episodes.
- [Data Tools](https://docs.robotis.com/docs/software/cyclo/intelligence/data_tools/) covers rosbag2 playback, deletion, merging, LeRobot conversion and transfers. Back up original episodes and check camera rates before conversion.
- [Training](https://docs.robotis.com/docs/systems/omx/imitation_learning/model_training/) uses ACT in the PC's `lerobot_server` container. Verify the NVIDIA runtime, mounted paths and policy settings for the actual dataset.
- [Inference](https://docs.robotis.com/docs/systems/omx/imitation_learning/model_inference/) uses `omx_f_follower_ai.launch.py` after teleoperation stops. Verify the checkpoint and preview predictions in 3D Sim Deploy. Real Robot Deploy sends commands to the motors and needs an operator to stop it.

## Native LeRobot

- The [OMX hardware guide](https://huggingface.co/docs/lerobot/omx) covers factory IDs and offsets, DYNAMIXEL support, device identity and native `omx_follower` and `omx_leader` types. Factory-configured OMX needs no routine calibration. Derive persistent names from actual device attributes.
- Match [installation](https://huggingface.co/docs/lerobot/installation) to the selected release, Python environment, platform and package extras.
- Use the [imitation-learning tutorial](https://huggingface.co/docs/lerobot/il_robots) for recording, visualization, training and evaluation. Adapt its generic examples to the installed OMX drivers. Preserve factory setup and check automatic upload settings before recording.

## Code and evidence

- Check [OpenMANIPULATOR](https://github.com/ROBOTIS-GIT/open_manipulator) for ROS launch files, controllers and Docker helpers. Use [ROBOTIS integration](../../robotis-integrate/SKILL.md) for DHI source traces.
- Check [Cyclo Intelligence](https://github.com/ROBOTIS-GIT/cyclo_intelligence) for robot configs, policy backends and the revision it pins at `cyclo_brain/policy/lerobot/lerobot`.
- Check [LeRobot](https://github.com/huggingface/lerobot) for the selected native release's OMX drivers and CLI. Keep a deliberately selected legacy Physical AI Tools workflow on its supported revision.
