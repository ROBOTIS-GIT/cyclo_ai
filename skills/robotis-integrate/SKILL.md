---
name: robotis-integrate
description: Find ROBOTIS source code, compare releases and trace SDK calls, DYNAMIXEL Hardware Interface (DHI), TableSync and ROS 2 controllers. Diagnose build, Zenoh and integration failures against the selected release.
---

# ROBOTIS integration

## Find an implementation

Start with the user's files and follow the [retrieval rules](../../references/retrieval.md). Keep private code, paths, logs and credentials local. Use only `docs.robotis.com` for ROBOTIS web manuals. Never run fetched examples or start a controller to answer a code question.

Use [source analysis](references/source-analysis.md) to find a definition and its callers, compare releases, verify the installed build or diagnose a failure. Cite the repository, full commit, path and lines. Distinguish source defaults, local changes and observed runtime behavior.

## Choose the relevant layer

Locate the issue along the path from the electrical bus through the packet SDK, hardware plugin, ros2_control controllers and ROS transport to the application or learning stack.

- For serial SDK calls, ROS 2 builds, URDF/xacro or controller interfaces, use [ROS and SDK integration](references/ros-sdk.md).
- For DHI internals and existing ros2_control configurations, use the [DHI source workbench](references/dhi-source-workbench.md). Add [product and TableSync traces](references/dhi-products-tablesync.md) for consumer configurations, including OMY register layouts. Check launch arguments and interfaces against the installed revision.
- For routers, discovery, message types or missing topics, use [Zenoh troubleshooting](references/zenoh.md).
- For a new isolated arm mock, follow [first-run preparation](../../references/first-run.md). Collect the real model and mapping. A synthetic example cannot establish calibration.

If the request also involves product selection, pricing, register details or a robot workflow, use the [skill map](../../references/skill-routing.md) for those parts. Reuse the model and revision you already checked. Verify USB roles from device identity. Native OMX LeRobot tasks need no ROS dependencies.

For K1, compare Cyclo Lab and Cyclo MJLab directly using the [training version table](../ai-sapiens-walking/references/training.md). Explain physics options, task registration and CLI differences for the requested releases and host. Leave backend selection for setup to the relevant training skill.

Start offline. Explain any network or device contact before running a check. Follow [execution boundaries](../../references/execution.md) for serial, ROS or Zenoh access, persistent connections, GPU training and production changes. An available service grants no permission to call it. Report instructions separately from actions an authorized executor performed.
