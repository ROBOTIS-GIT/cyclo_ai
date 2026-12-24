# OMY official sources

Use only `docs.robotis.com` for [ROBOTIS manuals](../../../references/retrieval.md#robotis-manuals). We checked these guides on 2026-12-24. [Match the target version](../../../references/source-resolution.md) before giving commands. If a page is unavailable, report the gap and use dated evidence or supplied files. A manual cannot verify credentials, authorize execution or establish physical readiness.

## Product and installation

- The [introduction](https://docs.robotis.com/docs/systems/omy/introduction/) distinguishes OMY-L100, OMY-F3M, OMY-3M and the OMY-AI3M set.
- The [hardware guide](https://docs.robotis.com/docs/systems/omy/quick_start_guide/setup_hardware/) covers model-specific wiring, the emergency stop and the camera's USB 3.0 hub on the user PC.
- The [software guide](https://docs.robotis.com/docs/systems/omy/quick_start_guide/setup_software/) covers networking, SSH and OpenMANIPULATOR containers on both PCs. Verify the actual serial number, trusted host key and OS-specific access method. Preserve the robot's persistent workspace.
- [Cyclo Manager installation](https://docs.robotis.com/docs/systems/omy/quick_start_guide/setup_software/#4-install-cyclo-manager) runs on the robot PC. Check existing services and the container's s6 agent compatibility.
- The [bringup guide](https://docs.robotis.com/docs/systems/omy/quick_start_guide/bringup/) covers the robot's Zenoh daemon, Manager profiles, initialization, logs and packing. First-time unpacking moves the arm and applies only in the packed posture. Stop the unpack process before starting another controller.

## Control and operator input

- The [MoveIt 2 guide](https://docs.robotis.com/docs/systems/omy/quick_start_guide/operation_guide/robot_control/) covers standalone bringup, MoveIt, GUI and keyboard input. Its examples target F3M. Verify the matching launch for 3M. Planning, execution and GUI poses have different effects.
- [Teleoperation](https://docs.robotis.com/docs/systems/omy/quick_start_guide/operation_guide/teleoperation/) pairs L100 and F3M. The robot-side `omy_ai.launch.py` initializes and synchronizes the arms. Stop Manager's Robot bringup first and keep one robot-side Zenoh daemon running.
- [Cyclo Control](https://docs.robotis.com/docs/systems/omy/advanced_features/cyclo_control/) covers Follower-only bringup, MoveL/MoveJ frames and interpolation. Verify the installed `cyclo_motion_controller_ros` package and message types. Self-collision filtering cannot protect against all obstacles or people.

## Cyclo Intelligence learning

- [Setup](https://docs.robotis.com/docs/systems/omy/imitation_learning/setup/) uses `omy_f3m`. The camera and Cyclo Intelligence run on the user PC and connect to the robot's Zenoh router. The [PC daemon for LeRobot](https://docs.robotis.com/docs/systems/omy/imitation_learning/setup/#terminal-3-zenoh-daemon-for-lerobot_server) connects the local `lerobot_server` to that router. The OMY SBC Manager has no Cyclo Intelligence button.
- [Recording](https://docs.robotis.com/docs/systems/omy/imitation_learning/data_recording/) covers demonstrations and dataset creation. Verify configured topics, camera views and timestamps before collecting more episodes.
- [Data Tools](https://docs.robotis.com/docs/software/cyclo/intelligence/data_tools/) covers rosbag2 playback, deletion, merging, LeRobot conversion and transfers. Back up original episodes and check camera rates before conversion.
- [Training](https://docs.robotis.com/docs/systems/omy/imitation_learning/model_training/) uses ACT in the PC's `lerobot_server` container. Verify the NVIDIA runtime, mounted paths and policy settings for the actual dataset.
- [Inference](https://docs.robotis.com/docs/systems/omy/imitation_learning/model_inference/) uses `omy_f3m_follower_ai.launch.py` after teleoperation stops. Confirm the start pose, checkpoint and smooth controller setting. Preview predictions in the 3D viewer before Real Robot Deploy.

## Code and evidence

- Check [OpenMANIPULATOR](https://github.com/ROBOTIS-GIT/open_manipulator) for the selected revision's launch files, model descriptions, controllers and Docker helpers. Use [ROBOTIS integration](../../robotis-integrate/SKILL.md) for DHI source traces and OMY register layouts.
- Check [Cyclo Intelligence](https://github.com/ROBOTIS-GIT/cyclo_intelligence) for installed robot configs, policy backends and the revision it pins at `cyclo_brain/policy/lerobot/lerobot`. Keep a deliberately selected legacy Physical AI Tools workflow on its supported revision.
