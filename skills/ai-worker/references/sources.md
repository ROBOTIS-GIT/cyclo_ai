# AI Worker official sources

Use only `docs.robotis.com` for [ROBOTIS web manuals](../../../references/retrieval.md#robotis-manuals). Follow [source resolution](../../../references/source-resolution.md) to match software to the target host or requested release. Open the relevant manual section before giving commands. If it moved, use the official navigation. If blocked, name the missing evidence and limit advice to dated observations or supplied files. Source examples grant no execution authority.

## Model names by interface

The manuals and source files checked on 2026-12-24 use different names for W1 and W2. Read each pair in W1, W2 order. These commits show how to check a version. They do not identify the installed build.

| Interface | Manual | Source at the linked revision |
| --- | --- | --- |
| Cyclo Manager | [Bringup](https://docs.robotis.com/docs/systems/aiworker/quick_start_guide/bringup/) shows F1 and F2. | [Manager profiles](https://github.com/ROBOTIS-GIT/cyclo_manager/blob/0868fa247ae41c03cfbe32f3be2037c85abc1629/cyclo_manager_ui/config/systemProfiles.ts#L80-L81) show W1 and W2 and send `w1` and `w2`. |
| ROS 2 Follower | [CLI bringup](https://docs.robotis.com/docs/systems/aiworker/quick_start_guide/in_depth_guide/cli_bringup_teleoperation/) uses `w1_follower_ai.launch.py` and `w2_follower_ai.launch.py`. | The [AI Worker service](https://github.com/ROBOTIS-GIT/ai_worker/blob/f284dac5275dc8dc24afa5f3eb25a8cf7e872a90/docker/s6-services/ai_worker_bringup/run#L18-L33) selects those files for `w1` and `w2`. |
| Cyclo Intelligence | [Recording](https://docs.robotis.com/docs/systems/aiworker/imitation_learning/data_recording/) and [inference](https://docs.robotis.com/docs/systems/aiworker/imitation_learning/model_inference/) list `f1` and `f2`. | The [W1](https://github.com/ROBOTIS-GIT/cyclo_intelligence/blob/2e4e9f75ac0c2efcbb41104f07bd630423df986b/shared/shared/robot_configs/w1_config.yaml#L1-L5) and [W2](https://github.com/ROBOTIS-GIT/cyclo_intelligence/blob/2e4e9f75ac0c2efcbb41104f07bd630423df986b/shared/shared/robot_configs/w2_config.yaml#L1-L5) YAML keys are `w1` and `w2`. Check which config the UI loads. |
| VR publisher | [VR teleoperation](https://docs.robotis.com/docs/systems/aiworker/advanced_features/vr_teleoperation/) uses `model:=f2` for both. | The [robotis_vuer launch file](https://github.com/ROBOTIS-GIT/robotis_applications/blob/f235032530144e1a65a6268463b9283496b0446c/robotis_vuer/launch/vr.launch.py#L27-L56) on `jazzy` accepts `w2` and excludes `f2`. Verify the publisher supports the actual Follower before using a shared alias. |
| Cyclo Motion Controller | The VR guide uses `model:=w1` and `model:=w2` for motion calculations. The [Cyclo Control guide](https://docs.robotis.com/docs/systems/aiworker/advanced_features/cyclo_control/) uses `f1` and `f2` for both launch filenames and controller models. Check these two inputs independently. | The [controller launch file](https://github.com/ROBOTIS-GIT/cyclo_control/blob/c01e432239ba67471939970570835afa977dece4/cyclo_motion_controller_ros/launch/ai_worker_controller.launch.py#L37-L46) uses the Follower model to select the robot description. Never copy a shared publisher alias into this setting. |

If the names disagree, trace the selected profile to its installed launch file or robot configuration. Verify the robot description and joint mapping before any motion. Stop if the match remains uncertain. Never try different model names on live hardware to see which works.

## Product and setup

- The [introduction](https://docs.robotis.com/docs/systems/aiworker/overview/introduction/) links to models, specifications, simulation and resources.
- [Hardware setup](https://docs.robotis.com/docs/systems/aiworker/quick_start_guide/setup_hardware/) covers model-specific connections, power and the Remote E-STOP. Read the matching illustrations.
- [Robot PC access](https://docs.robotis.com/docs/systems/aiworker/quick_start_guide/in_depth_guide/robot_pc_access/) explains SSH with the serial-derived hostname or verified IP.
- [Software updates](https://docs.robotis.com/docs/systems/aiworker/quick_start_guide/in_depth_guide/software_update/) can replace containers. Preserve local edits and persistent data. Never run `apt upgrade` on the robot Orin.
- [External ROS 2 communication](https://docs.robotis.com/docs/systems/aiworker/quick_start_guide/in_depth_guide/external_ros2_communication/) connects a Zenoh client to the robot router on TCP 7447. Use the robot's actual address and ROS domain.
- [Cyclo Manager installation](https://docs.robotis.com/docs/software/cyclo/manager/install/) covers the robot PC, persistent host agent, container agents and UI on port 3000.

## Control and teleoperation

- [Diagnostics](https://docs.robotis.com/docs/systems/aiworker/quick_start_guide/diagnostics/) requires stopped Robot and Leader bringup and exclusive device access. The robot check involves the safety lock. Treat it as a separate hardware operation.
- The Manager and CLI guides above cover Zenoh, Follower launch and controller readiness. The [W1](https://github.com/ROBOTIS-GIT/ai_worker/blob/f284dac5275dc8dc24afa5f3eb25a8cf7e872a90/ffw_bringup/launch/w1_follower_ai.launch.py#L41-L67) and [W2](https://github.com/ROBOTIS-GIT/ai_worker/blob/f284dac5275dc8dc24afa5f3eb25a8cf7e872a90/ffw_bringup/launch/w2_follower_ai.launch.py#L45-L73) launch files default to real hardware with initial motion enabled. Confirm overrides before startup.
- [Cyclo Control](https://docs.robotis.com/docs/systems/aiworker/advanced_features/cyclo_control/) covers Cartesian, joint and bimanual commands. Its limited self-collision checks cannot protect people or detect external obstacles.
- [Leader teleoperation](https://docs.robotis.com/docs/systems/aiworker/quick_start_guide/teleoperation/) covers A1, A2 and LG2 alignment, engagement, pause and stop controls. The [A2 launch file](https://github.com/ROBOTIS-GIT/ai_worker/blob/f284dac5275dc8dc24afa5f3eb25a8cf7e872a90/ffw_bringup/launch/ffw_a2_leader_ai.launch.py#L46-L48) distinguishes default and advanced controls.
- For VR, use the guide above for headset support, Vuer setup, calibration and tracking. Check the publisher and controller separately.

## Demonstration learning

- [Cyclo Intelligence setup](https://docs.robotis.com/docs/systems/aiworker/imitation_learning/setup/) says W1 and W2 ship with it installed. Check the existing Docker setup, storage, UI port 7080 and Zenoh first. Recording and Data Tools work without a GPU. Inference requires one.
- Use the recording guide above to check camera assignments and the topic monitor. Only configured topics go into rosbag2 episodes.
- [Data Tools](https://docs.robotis.com/docs/systems/aiworker/imitation_learning/data_tools/) covers review, deletion, merging and LeRobot conversion. Retain originals and choose FPS from measured camera rates. Uploads require a separate request.
- The [training guide](https://docs.robotis.com/docs/systems/aiworker/imitation_learning/model_training/) uses an external training environment. Verify the framework version and matching inference backend before selecting a policy or GPU budget.
- Use the inference guide above to check robot, cameras, checkpoint and deployment target. Verify the selected backend image supports the host architecture and GPU. Stop competing teleoperation before physical deployment.

Use [ROBOTIS integration](../../robotis-integrate/SKILL.md) for implementation questions. The pinned DHI index cannot establish installed behavior. Use [Physical AI Tools](https://github.com/ROBOTIS-GIT/physical_ai_tools) only for a documented or existing supported workflow.
