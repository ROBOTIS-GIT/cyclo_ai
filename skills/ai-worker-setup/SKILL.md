---
name: ai-worker-setup
description: Use when installing ROBOTIS AI Worker software, connecting by network or SSH, setting up Docker or Cyclo Manager, or configuring external-PC Zenoh communication.
---

# AI Worker Setup

Read [execution boundaries](../../references/execution.md) and [check the target version](../../references/source-resolution.md) on each host. Compare the `ai_worker` checkout with the image and mounts in use. Read the matching [setup guide](../ai-worker/references/sources.md#product-and-setup) before proposing changes. This skill does not provision a robot connection or credentials. Compare the [AI Worker image dependencies](../../references/product-repositories.md#ai-worker) for the robot and user PC before suggesting driver changes.

1. Identify the Follower model, revision and current setup stage. Distinguish tasks on the robot PC from those on the user PC. Inspect existing checkout, containers and services before proposing installation. Keep the documented ROS 2 Jazzy container distinct from the host OS. Check requirements before proposing driver changes.
2. Retrieve the matching hardware/software setup sections. Prepare the documented Ethernet/Wi-Fi topology and serial-derived hostname. Confirm the physical serial, actual endpoint and SSH host key through a trusted channel before connecting. Stop on an unexplained mismatch. Do not guess a sample hostname or credentials. Preserve the current access path when changing networking.
3. Inspect `docker/docker-compose.yml`, `docker/container.sh` and any installer before authorized execution. Record device mounts, persistent data paths, GPU runtime, service effects and ports. The update procedure pulls code and recreates containers. Check local changes, backups and rollback before an authorized update. Never switch a dirty checkout or run `apt upgrade` on the robot Orin.
4. For Cyclo Manager, follow its robot-side installation guide. Explain that setup creates persistent services and containers. Check the existing installation and agent compatibility first. Prepare UI access using the verified robot endpoint. Do not start bringup as an installation test.
5. For external-PC ROS 2, check which RMW the robot uses. The bringup guide dates Zenoh adoption to AI Worker 2.0.0. For Zenoh, check for an existing robot router, match the ROS domain and configure the external client with the verified endpoint. Prefer session-local environment changes. Verify discovery only within the authorized network scope.
6. Report exact host/cwd, revision, commands, observed connectivity and pending steps. Hand off robot/controller readiness to [control](../ai-worker-control/SKILL.md), or Cyclo Intelligence installation to [learning](../ai-worker-learning/SKILL.md).

> "Prepare Cyclo Manager installation on my W2 without starting the robot."
