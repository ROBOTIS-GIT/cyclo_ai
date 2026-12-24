---
name: ai-sapiens-connectivity
description: Prepare AI Sapiens K1 USB, Ethernet, Wi-Fi AP/STA and verified SSH connection plans without changing network settings implicitly.
---

# Ai Sapiens Connectivity

Read [execution boundaries](../../references/execution.md) before commands or changes. Use the [source map](../../references/sources.md) for the relevant manual and [match the software version](../../references/source-resolution.md) before relying on an example. This skill supplies guidance without robot, GPU or credential access. Check the [K1 image and Zenoh sources](../../references/product-repositories.md#ai-sapiens-k1) for host and client dependencies.

Match the SBC image and installed `cycloctl` version to the [networking guide](references/network.md) before proposing Wi-Fi flags. Check which interface carries the session and which configuration survives a reboot.

1. For actual connection/configuration planning, establish host OS, available physical link and intended topology only when needed for the next decision. For explanation-only or status-method requests, answer directly without collecting unrelated setup details. Read [network](references/network.md) and the current Networking/SSH manuals. Distinguish a plan from authorized connection/configuration.
2. Prefer the documented USB/Ethernet bootstrap for an unconfigured Wi-Fi robot. Identify the user-facing port from the manual image; never change or disconnect the HAT's internal Ethernet link.
3. Read-only inspection and a proposed endpoint do not prove identity. For SSH use the serial/host-key/physical-label checks in [deployment](../ai-sapiens-sim2real/references/deployment.md). Do not guess factory credentials or disable verification. No registry or actual robot connection is supplied by the plugin.
4. Before any later authorized Wi-Fi mode change, prepare the exact AP/STA choice, impact on current access, saved configuration/rollback and a verified alternate USB/Ethernet recovery path. Avoid printing credentials in chat/logs. Do not create an open AP, firewall rule or persistent global network change as a shortcut.
5. Report actual observed status only. If no robot/host access exists, provide an operator-run checklist marked unexecuted. Route application-layer ROS 2 setup to [control](../ai-sapiens-control/SKILL.md) and service errors to diagnostics.

Examples: “How do I connect over USB for the first time?”; “Should I use AP or STA mode?”; “The serial-based hostname does not resolve.”
