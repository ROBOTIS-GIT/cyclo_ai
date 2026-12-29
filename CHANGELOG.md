0.3.1 (2026-12-29)
------------------
* Restored the missing skill refresh workflow in the source ZIP. Pull
  requests now run the test suite from an extracted copy of the archive.
* Updated the AI Sapiens walking guide to distinguish Cyclo Lab 3.4.0
  from earlier versions in the documentation and source code.
* Added LeRobot troubleshooting guidance for AI Worker, OMY and OMX.
  The guides cover missing training configurations, joint ordering for
  relative actions and Hub rate limits when reading Lance datasets.
* Contributors: Taehun Lim

0.3.0 (2026-12-28)
------------------
* Moved the MCP server to Python and added a locked uv installation and
  platform-specific offline packages for Linux, macOS and Windows.
* Retired the five lookup tools from 0.2.3 and the development build's
  `robotis_source` tool and HTTP cache. Refresh `tools/list` and use the
  host's web or repository tools for searches.
  The [migration guide](references/tools.md#migrate-source-lookups) maps
  each former action to a skill and explains offline limits.
* The Python validation helpers `dynamixel_manual` and `robotis_code`
  now require an explicit reader for file contents. Local index queries
  still work without one.
* Combined adapter discovery, ping, scans and target registration in
  `dynamixel_device`. The server calls the ROBOTIS SDK directly.
* Combined single, group and raw reads in `dynamixel_read`. Use arrays for
  `targets` and `items`, or supply `address` and `length` for raw bytes.
  Update callers of the two retired read tools.
* Combined single writes, group writes and ID swaps in `dynamixel_write`.
  Use `items` with `targets`, `ids` or `all:true`, or supply `swapIds`.
  Group requests now send one write packet per profile setting and
  verify every motor before sending position goals.
  Position goals now wait for movement and profile status transitions.
  Present values provide telemetry only.
* Kept bus reservations active while interrupted device operations finish.
* Updated AI Sapiens, AI Worker, OMY and OMX guides to account for the
  requested or installed software version. Daily upstream checks now open
  separate draft PRs for reviewed changes and flag binary assets for inspection.
* Contributors: Taehun Lim

0.2.3 (2026-12-11)
------------------
* Added reviewed support cases for DYNAMIXEL and OMY troubleshooting, with
  links to the relevant ROBOTIS Docs sections.
* Updated official documentation routes and improved exact-title matching
  and handling of incomplete source pages.
* Clarified when a DYNAMIXEL scan invalidates previous device selections.
* Added verified package assets to the GitHub release workflow.
* Contributors: Taehun Lim, Woojin Wie

0.2.2 (2026-11-19)
------------------
* Unified named DYNAMIXEL I/O under `dynamixel_read`, `dynamixel_read_many`,
  `dynamixel_write`, and `dynamixel_write_many`. Use `dynamixel_read_raw` for
  raw byte reads and update callers of the previous tool names.
* Added protocol-aware group I/O and coordinated writes for supported shared
  RAM items, with checks before writing and readback verification.
* Added a shared icon for the OpenAI and Claude directories and OpenAI review
  scenarios that run without connected hardware.
* Switched Claude distribution signing to the `CLAUDE_*` Actions settings.
* Contributors: Taehun Lim

0.2.1 (2026-11-12)
------------------
* Added self-contained OpenAI and Claude plugin packages with cross-platform
  installation verification and signed Claude distribution publishing.
* Added release-only package builds and automated GitHub Release and Discord
  notifications.
* Fixed Windows Python tool launching and streamlined CI and tests.
* Contributors: Taehun Lim

0.2.0 (2026-11-11)
------------------
* Added shared Codex and Claude Code plugins with 28 task-specific skills for
  DYNAMIXEL actuators, AI Worker, OMY, OMX, and AI Sapiens.
* Added the local cyclo-mcp server for official-source model selection, device
  discovery, Control Table inspection, and supported configuration changes.
* Added source-bound Control Table contracts covering 89 actuator documents,
  with model, firmware, operating mode, and write prerequisite checks.
* Added single and batch target selection, read-only access, automatic read
  batching, and verified ID and baud rate transitions on multi-device buses.
* Added custom Control Table import and review for actuators, controllers, and
  sensors, with serial, TCP, and UDP transport support.
* Added ROS 2 integration and configuration inspection, teleoperation and
  learning guidance, and AI Sapiens motion, walking, and Sim2Real preparation.
* Added local environment setup and diagnostics, reproducible source archives,
  Apache-2.0 licensing, and offline validation across supported platforms.
* Contributors: Woojin-Crive, Taehun Lim
