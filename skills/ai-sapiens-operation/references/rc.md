# RC modes and telemetry

The [Operation Guide](https://docs.robotis.com/docs/systems/aisapiens/quick_start_guide/operation_guide/) covers the RadioMaster Pocket, mode changes, chest LEDs and stops together. Check the matching firmware and display before applying the table. Read [power and E-STOP precautions](operation.md) first.

| SC | SB | Request |
|---|---|---|
| Up | Any | Damping. K1 can sag under its own weight. |
| Middle | Any | ReadyPose. K1 holds its pose but needs gantry support. |
| Down | Up | Locomotion requests Velocity. |
| Down | Middle | No new request. A dash can appear while movement continues. |
| Down | Down | SelectedMode starts the selected Mimic on transition. |

Start with both switches up toward the antenna and both sticks centered. On TELE, check UPLINK, DOWNLINK, K1 BATT percentage and voltage, and BATT TELE. Stop for WEAK, LOST, LOST ?, NO BATT or missing readings. NO BATT means missing or stale telemetry. Confirm Damping on return to the main screen.

Moving orange on the chest means K1 is waiting for control. Before requesting Ready Pose, look for two cyan pulses every two seconds. Keep SB up and the gantry attached through Ready Pose. Follow the guide's supported transition to Locomotion. If K1 cannot balance independently, stop with the gantry attached. Use the guide's LED table for other patterns.

The wheel beside MDL also acts as ENTER. Select a motion in EDIT and confirm with ENTER or RTN to return to VIEW. Selection alone leaves K1 in Locomotion. The RadioMaster SD package 1.1.1 labels slots 0–5 `GetUp`, `LieFaceDown`, `LieFaceUp`, `Squat`, `Dance1`, and `Dance2` in that order. Slot 6 starts at `Mimic_custom1`. The Operation Guide's `Mimic_squat` example shows an older label. Confirm the selected slot against the deployed robot's `mimic_selector` before playback. Custom labels do not establish that a motion is configured.

After playback, K1 can return to Velocity while the display still shows SelectedMode, as in the guide's squat example. The matching default robot configuration sets `LieFaceDown` and `LieFaceUp` to enter Damping on completion. Replay requires a fresh SB transition. SB Middle alone will not stop playback. Keep Damping, API heartbeat loss and [E-STOP](operation.md) distinct.
