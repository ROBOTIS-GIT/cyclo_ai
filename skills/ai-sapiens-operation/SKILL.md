---
name: ai-sapiens-operation
description: Explain AI Sapiens K1 power, battery, RadioMaster RC modes, telemetry and emergency-stop procedures from the official manuals.
---

# Ai Sapiens Operation

Read [execution boundaries](../../references/execution.md) before commands or changes. Use the [source map](../../references/sources.md) for the relevant manual and [match the software version](../../references/source-resolution.md) before relying on an example. This skill supplies guidance without robot, GPU or credential access. For telemetry or switch differences, check the [K1 radio sources](../../references/product-repositories.md#ai-sapiens-k1) against the installed transmitter and receiver.

Match the physical K1, battery, RadioMaster layout and controller firmware to the [Operation Guide](https://docs.robotis.com/docs/systems/aisapiens/quick_start_guide/operation_guide/). For custom mappings, compare the deployed `ai_sapiens` configuration with that release. Stop if the indicators or controls differ.

1. Establish explanation versus a requested onsite operation, robot/controller revision and current condition. Read [operation](references/operation.md) for power/battery, or [RC](references/rc.md) for controls and telemetry. Fetch the live matching section before physical steps.
2. For explanation provide the relevant documented flow without pretending to operate the robot. A powered robot, Ready Pose, Damping, E-STOP and power-off are distinct states. Do not infer safety from a switch name or recommend a mode to diagnose unknown hardware.
3. For any later physical operation, require the task's actual authorization, onsite operator, support/clear zone, current manual and emergency-stop access. Do not remotely release E-STOP, request motion, or bypass missing telemetry.
4. On weak/lost link or missing battery telemetry, stop operation guidance at the documented condition and identify what needs onsite inspection. Use diagnostics for logs after verified authorized access.
5. Return the relevant steps, normal indications, stopping conditions and what remains unverified. Source pictures/controller display are authoritative if layout differs. Use the guide’s LED patterns and mode table. During E-STOP, keep K1 and the controller on. Restarting the controller can request release when the link returns.

Examples: “What is the difference between the SC and SB switches?”; “Can the robot walk while NO BATT is displayed?”; “Explain the battery and power sequence.”
