# Cyclo AI

![CYCLO logo](assets/CYCLO_Signature_Horiz.svg)

**Build software for DYNAMIXEL actuators and the robots powered by them.**

Cyclo AI helps your coding agent compare actuators, inspect and configure connected devices, and prepare robot control, teleoperation, and learning workflows using official ROBOTIS documentation. It includes a local MCP server and task-specific skills for Codex and Claude Code.

[Quickstart](#quickstart) · [Demo](#see-it-in-action) · [Skill catalog](references/skills.md) · [Documentation](#documentation)

## See it in action

A natural-language prompt reads connected DYNAMIXEL actuators and presents their status in a table, without changing settings or moving the motors.

![Cyclo AI inspecting connected DYNAMIXEL actuators and displaying their status](assets/cyclo-ai-prompt-test.gif)

## What you can do

- **Choose actuators:** compare models, specifications and compatibility using official manuals and implementation references.
- **Read motors:** use [`dynamixel_read`](references/tools.md#read-devices) to read several items across motors in one call. It can discover missing devices or reuse registered targets.
- **Inspect and configure devices:** use `dynamixel_device` to inspect adapters and register targets for configuration.
- **Develop robot software:** prepare ROS 2 integration, teleoperation, demonstration collection, and learning workflows for DYNAMIXEL-powered robots.

## Quickstart

Cyclo AI runs one Python MCP server on Windows, Linux or macOS. It uses the official MCP Python SDK and a pinned copy of the ROBOTIS DynamixelSDK. You can look up official sources without a robot, ROS 2, CYCLO Core or a background service.

For a manual lookup, ask your agent to explain Goal Position and Present Position on the XM430-W350 and cite the model page. Cyclo skills guide the agent through the official documents using the host's web and repository tools. If you need to work offline, ask for local files only. The bundled indexes can identify relevant sources, but some answers need the full manual.

Upgrading from 0.2.3 or a development build with `robotis_source`? See [how to migrate source lookups](references/tools.md#migrate-source-lookups).

### 1. Prepare the package

For a checkout or the portable `cyclo-ai-<version>-install.zip`, use [uv](https://docs.astral.sh/uv/) and Python 3.10 or newer. Run these commands from the plugin root.

```sh
uv sync --locked --no-dev
uv run --locked --no-dev python scripts/run.py --doctor
```

The first sync downloads the locked dependencies into a project environment. The host must be able to find `uv`. To run the stdio server directly, use `uv run --locked --no-dev cyclo-mcp`.

For an offline machine, use the ZIP for its OS, CPU and CPython version. For example, `cyclo-ai-<version>-install-linux-x86_64-cpython-312.zip` targets Linux x86-64 with CPython 3.12. Extract the entire directory. Run `python3 -I -S -B scripts/run.py --doctor` there, using `python` on Windows. These archives include the runtime libraries. The interpreter and device drivers remain separate. The check reads local metadata without scanning ports.

See [release assets](https://github.com/ROBOTIS-GIT/cyclo_ai/releases) for published packages and [release preparation](references/releasing.md) to build locally. Use the instructions for the version you downloaded.

### 2. Load it in your agent

Follow the [host installation guide](references/hosts.md) to register the prepared directory in Codex or load it in Claude Code. These are local installation instructions; a public marketplace installation link will be added after publication.

| Host | Start with |
| --- | --- |
| Codex | `$cyclo` |
| Claude Code | `/cyclo-ai:cyclo` |

### 3. Ask your first question

> Help me choose a DYNAMIXEL actuator for my robot. Ask about my requirements and compare suitable models using official specifications.

For connected devices, provide the port and baud rate, or ask Cyclo AI to help identify them. See [first connection](references/first-run.md) for the complete workflow. Set `CYCLO_OFFLINE=1` in the server environment to disable hardware access.

## Try these prompts

**Compare actuators**

> Compare DYNAMIXEL actuators for my robot based on voltage, torque, speed, and communication requirements. Cite the official specifications.

**Inspect connected motors**

> Inspect the DYNAMIXEL motors connected to `/dev/ttyUSB0` at 57600 baud. Show each responding motor's ID, model, position, voltage, temperature, and torque enable status in a table. Use model-specific units and mark unsupported or unreadable values. Do not change any settings or move the motors.

Replace the port and baud rate with your connection details. Motors sharing a bus need unique IDs for individual identification.

**Prepare robot software**

> Help me prepare a ROS 2 control configuration for my DYNAMIXEL-powered robot. Ask for the joint layout and actuator models you need.

For AI Sapiens, AI Worker, OMY and OMX, tell the agent which release or checkout you use. The skills [check version-specific instructions](references/source-resolution.md) against the selected build. Once configured, the [daily GitHub workflow](CONTRIBUTING.md#check-upstream-changes) opens a draft PR for reviewed upstream changes. Maintainers decide when to merge and release the update. Installed copies stay on their existing version.

## Supported workflows

| Hardware or product | Workflows |
| --- | --- |
| DYNAMIXEL actuators | Model selection, discovery, Control Table inspection, supported reads and writes |
| Custom DYNAMIXEL-powered robots | Joint-to-actuator mapping and ROS 2, DYNAMIXEL Hardware Interface, and Xacro configuration preparation |
| AI Worker / FFW | Setup, control, teleoperation, and learning preparation |
| OMY | Model-specific setup, control, teleoperation, and learning preparation |
| OMX | Setup and workflow selection for ROS 2 or native LeRobot development |
| AI Sapiens | Connectivity, operation, control, diagnostics, motion preparation, walking, and Sim2Real preparation |

See the [complete catalog of 28 skills](references/skills.md) for individual tasks. The bundled actuator catalog covers 89 documents; executable operations depend on model, firmware and field-specific conditions. This is documentation coverage, not a claim that every model has been physically tested.

Device access requires a compatible local connection and an explicit request for the operation. Robot and training workflows require their own runtime validation. CI covers offline tests on Linux/macOS and dependency setup plus offline MCP startup on Windows; physical adapter compatibility must be checked separately.

## Documentation

| Guide | Use it for |
| --- | --- |
| [Host installation](references/hosts.md) | Codex and Claude Code setup, invocation and environment configuration |
| [First connection](references/first-run.md) | Device discovery, automatic registration and configuration |
| [Skill catalog](references/skills.md) | All product and task skills |
| [Choosing skills](references/skill-routing.md) | How Cyclo combines tasks in one request |
| [Source checks](references/retrieval.md) | How to verify manuals, code and offline evidence |
| [Tool reference](references/tools.md) | MCP tools, scan behavior, batching and transport support |
| [Control Table support](references/control-table-runtime.md) | Model-aware operations, conditions and remaining gaps |
| [Custom Control Tables](references/custom-control-tables.md) | Importing and reviewing actuator, controller and sensor tables |
| [Runtime configuration](references/device-runtime.md) | Local server and hardware runtime settings |
| [Architecture](references/architecture.md) | How the plugin and runtime fit together |

## Contributing & license

See [CONTRIBUTING](CONTRIBUTING.md) for development setup, tests and packaging. For bugs or questions, open a [GitHub issue](https://github.com/ROBOTIS-GIT/cyclo_ai/issues); report security issues through the process in [SECURITY.md](SECURITY.md).

First-party source is [Apache-2.0](LICENSE). The runtime uses the public official DynamixelSDK and pyserial. See [third-party notices](THIRD_PARTY_NOTICES.md) for dependency licenses and [release preparation](references/releasing.md) for distribution requirements.
