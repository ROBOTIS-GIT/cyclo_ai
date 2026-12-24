---
name: cyclo
description: Use when starting a ROBOTIS project, choosing a Cyclo AI skill, or combining product research, DYNAMIXEL settings, source code and robot workflows.
---

# Cyclo

If the task is clear, open the relevant skill directly. For a mixed or ambiguous request, use the [skill routing guide](../../references/skill-routing.md) to choose the skills you need. Reuse the model, software stack, evidence and permissions already supplied. Ask only for missing details that change the answer or the next action.

For research, use the [host's tools](../../references/hosts.md) and [source rules](../../references/retrieval.md). Search and cite ROBOTIS web manuals only on `docs.robotis.com`. Keep private data local and device tools idle. For [first use](../../references/first-run.md), check only what the goal requires.

## Requests that span skills

- "What does an XM430-W350-T cost in Korea, and how does ROS 2 send Goal Position?" Check the regional listing with the product expert, confirm units in the DYNAMIXEL Control Table and trace the controller call with the integration skill. Do not contact the motor.
- "I can already teleoperate my OMX with native LeRobot. How do I record demonstrations?" Start with OMX learning. Reuse the working teleoperation setup and skip ROS installation.

Follow the [execution boundaries](../../references/execution.md) before commands or changes. For live hardware, check [device access](../../references/skill-routing.md#device-access) and the [device runtime](../../references/device-runtime.md).

Answer in the user's language. Separate documented behavior, prepared steps, mock results, host calls and observed hardware results.
