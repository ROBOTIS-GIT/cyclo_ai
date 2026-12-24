# AI Sapiens coverage and evidence

The [index](manual-index.json) starts with the sidebar reviewed on 2026-10-23. We checked the operation guide, remote controller, UMR and SuperMimic guides on 2026-12-24. Check the live sidebar and [match the software version](source-resolution.md) before using these instructions.

- **Guidance** links a topic to its sources and explains what to check.
- **Procedure** includes prerequisites, steps and checks. Individual options may still need verification.
- **Unsupported** means the manual had no K1 procedure at review time.
- **Runtime** describes tests on a robot or in simulation. Offline tests cover the plugin separately.

| Manual page | Coverage | Manual status at review | Read when needed | Robotics runtime |
|---|---|---|---|---|
| [Introduction](https://docs.robotis.com/docs/systems/aisapiens/introduction/) | guidance | documented | [ai-sapiens-docs](../references/sources.md) | untested |
| [Video Gallery](https://docs.robotis.com/docs/systems/aisapiens/video_gallery/) | guidance | documented | [ai-sapiens-docs](../references/sources.md) | untested |
| [Hardware](https://docs.robotis.com/docs/systems/aisapiens/specifications/hardware/) | guidance | partial-coming-soon | [ai-sapiens-docs](../skills/ai-sapiens-docs/references/platform.md) | untested |
| [Electrical System](https://docs.robotis.com/docs/systems/aisapiens/specifications/electrical_system/) | guidance | partial-coming-soon | [ai-sapiens-docs](../skills/ai-sapiens-docs/references/platform.md) | untested |
| [Software Architecture](https://docs.robotis.com/docs/systems/aisapiens/specifications/software/) | guidance | documented | [ai-sapiens-docs](../skills/ai-sapiens-docs/references/platform.md) | untested |
| [Operation Guide](https://docs.robotis.com/docs/systems/aisapiens/quick_start_guide/operation_guide/) | procedure | documented | [ai-sapiens-operation](../skills/ai-sapiens-operation/references/operation.md) | untested |
| [Using the Remote Controller](https://docs.robotis.com/docs/systems/aisapiens/quick_start_guide/operation_guide/#controller-layout) | procedure | documented | [ai-sapiens-operation](../skills/ai-sapiens-operation/references/rc.md) | untested |
| [Networking](https://docs.robotis.com/docs/systems/aisapiens/development_guide/networking/) | procedure | documented | [ai-sapiens-connectivity](../skills/ai-sapiens-connectivity/references/network.md) | untested |
| [How to SSH into the Robot](https://docs.robotis.com/docs/systems/aisapiens/development_guide/ssh/) | procedure | documented | [ai-sapiens-connectivity](../skills/ai-sapiens-sim2real/references/deployment.md) | untested |
| [Bringup with cycloctl](https://docs.robotis.com/docs/systems/aisapiens/development_guide/cycloctl/) | procedure | documented | [ai-sapiens-diagnostics](../skills/ai-sapiens-diagnostics/references/diagnostics.md) | untested |
| [DYNAMIXEL-Q and Impedance Control](https://docs.robotis.com/docs/systems/aisapiens/development_guide/dynamixel_q_impedance_control/) | guidance | documented | [ai-sapiens-control](../skills/ai-sapiens-control/references/impedance.md) | untested |
| [ROS 2 Communication](https://docs.robotis.com/docs/systems/aisapiens/development_guide/ros2_communication/) | procedure | documented | [ai-sapiens-control](../skills/ai-sapiens-control/references/ros2.md) | untested |
| [ROS 2 Package Structure and Topic Description](https://docs.robotis.com/docs/systems/aisapiens/development_guide/ros2_package_structure/) | guidance | documented | [ai-sapiens-control](../skills/ai-sapiens-control/references/impedance.md) | untested |
| [Control with Python SDK](https://docs.robotis.com/docs/systems/aisapiens/development_guide/zenoh_ros2_sdk/) | procedure | documented | [ai-sapiens-control](../skills/ai-sapiens-control/references/sdk.md) | untested |
| [Sim2Real](https://docs.robotis.com/docs/systems/aisapiens/development_guide/sim2real/) | procedure | documented | [ai-sapiens-sim2real](../skills/ai-sapiens-sim2real/references/deployment.md) | untested |
| [MuJoCo Sim2Sim](https://docs.robotis.com/docs/systems/aisapiens/development_guide/sim2sim/) | procedure | documented | [ai-sapiens-sim2real](../skills/ai-sapiens-sim2real/references/deployment.md) | untested |
| [Cyclo Lab](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_lab/) | procedure | documented | [ai-sapiens-walking](../skills/ai-sapiens-walking/references/training.md) | untested |
| [Lab Locomotion](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_lab/locomotion/) | procedure | documented | [ai-sapiens-walking](../skills/ai-sapiens-walking/references/training.md) | untested |
| [Lab Mimic](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_lab/mimic/) | procedure | documented | [ai-sapiens-video-mimic](../skills/ai-sapiens-video-mimic/references/motion.md) | untested |
| [Lab SuperMimic and BlinkMimic](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_lab/supermimic/) | guidance | documented | [ai-sapiens-video-mimic](../skills/ai-sapiens-walking/references/training.md) | untested |
| [Cyclo MJLab](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_mjlab/) | procedure | documented | [ai-sapiens-walking](../skills/ai-sapiens-walking/references/training.md) | untested |
| [MJLab Locomotion](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_mjlab/locomotion/) | procedure | documented | [ai-sapiens-walking](../skills/ai-sapiens-walking/references/training.md) | untested |
| [MJLab Mimic](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_mjlab/mimic/) | procedure | documented | [ai-sapiens-video-mimic](../skills/ai-sapiens-video-mimic/references/motion.md) | untested |
| [MJLab SuperMimic and BlinkMimic](https://docs.robotis.com/docs/systems/aisapiens/reinforcement_learning/cyclo_mjlab/supermimic/) | guidance | documented | [ai-sapiens-video-mimic](../skills/ai-sapiens-walking/references/training.md) | untested |
| [GEM-X](https://docs.robotis.com/docs/systems/aisapiens/motion_generation/gem-x/) | procedure | documented | [ai-sapiens-video-mimic](../skills/ai-sapiens-video-mimic/references/motion.md) | untested |
| [Kimodo](https://docs.robotis.com/docs/systems/aisapiens/motion_generation_retargeting/kimodo/) | procedure | documented | [ai-sapiens-motion-sources](../skills/ai-sapiens-motion-sources/references/kimodo.md) | untested |
| [SOMA-X](https://docs.robotis.com/docs/systems/aisapiens/motion_generation_retargeting/soma_x/) | procedure | documented | [ai-sapiens-motion-sources](../skills/ai-sapiens-motion-sources/references/soma.md) | untested |
| [Soma-retargeter](https://docs.robotis.com/docs/systems/aisapiens/motion_generation_retargeting/soma_retargeter/) | procedure | documented | [ai-sapiens-video-mimic](../skills/ai-sapiens-video-mimic/references/motion.md) | untested |
| [UMR](https://docs.robotis.com/docs/systems/aisapiens/motion_generation_retargeting/umr/) | guidance | documented | [ai-sapiens-motion-sources](../skills/ai-sapiens-motion-sources/SKILL.md) | untested |
| [Imitation Learning Overview](https://docs.robotis.com/docs/systems/aisapiens/imitation_learning/overview/) | guidance | overview-only | [ai-sapiens-docs](../references/sources.md) | untested |
| [LeRobot](https://docs.robotis.com/docs/systems/aisapiens/imitation_learning/lerobot/) | unsupported | coming-soon | [ai-sapiens-docs](../references/sources.md) | untested |
| [Cyclo Intelligence](https://docs.robotis.com/docs/systems/aisapiens/imitation_learning/cyclo_intelligence/) | unsupported | coming-soon | [ai-sapiens-docs](../references/sources.md) | untested |
| [Open Source](https://docs.robotis.com/docs/systems/aisapiens/resources/open_source/) | guidance | partial-coming-soon | [ai-sapiens-docs](../references/sources.md) | untested |
| [Release Notes](https://docs.robotis.com/docs/systems/aisapiens/resources/release_notes/) | guidance | external-channel | [ai-sapiens-docs](../references/sources.md) | untested |
| [Building Humanoid Skills](https://docs.robotis.com/docs/systems/aisapiens/resources/technical_story/building_humanoid_skills/) | guidance | documented | [ai-sapiens-docs](../references/sources.md) | untested |
| [Support](https://docs.robotis.com/docs/systems/aisapiens/resources/support/) | guidance | documented | [ai-sapiens-docs](../references/sources.md) | untested |

Check hardware and electrical resources individually. The operation guide now covers modes and controller indicators. The former GMR page was unavailable on 2026-12-24. UMR has its own guide and does not establish GMR support. Keep AI Worker examples in the technical story separate from K1 capabilities.
