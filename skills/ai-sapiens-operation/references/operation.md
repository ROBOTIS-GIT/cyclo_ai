# Power, battery and emergency stops

Use the [Operation Guide](https://docs.robotis.com/docs/systems/aisapiens/quick_start_guide/operation_guide/) and its images for onsite instructions. This summary covers the five-LED battery and RadioMaster Pocket shown on 2026-12-24. Stop if the hardware or indications differ.

## Normal power sequence

1. Secure K1 to the gantry before power-on. Clear the area, keep the red stop button accessible and review both emergency stops. With SB and SC up and sticks centered, hold controller POWER until it vibrates and check the logo.
2. With K1 off, orient the battery button toward the chest and the ribbed sliders outward. Squeeze both sliders together, slide the pack straight in and release once flush. An active E-STOP requires the recovery procedure below.
3. Press and release the battery button. All five LEDs should light together. Press again and hold until all five light in sequence, then release. Check [RC telemetry and modes](rc.md) before continuing. Keep the gantry attached in Damping and Ready Pose.
4. For normal shutdown from stable Velocity, center the sticks, secure K1 to the gantry with both feet on the floor and follow the guide back to Ready Pose. Wait for the pose, then lift until both feet clear the floor. Keep K1 supported. Press and release the battery button, then press and hold until the last LED goes out. Confirm power is off. Squeeze both sliders and pull straight out without twisting. Turn the controller off last.

## Emergency stop

Stay clear. K1 can fall when actuator power cuts out. The latching red button on K1's back works without radio. The controller's two dedicated switches beside POWER request E-STOP when held outward together for at least 0.5 seconds. ACTIVATED confirms only the request. Check for a moving red chest light. If you cannot confirm the stop, press the physical button as soon as you can safely reach it.

Keep K1 and the controller on. Restarting the controller can send a release request when the link returns. Secure K1 to the gantry, clear the hazard, set SB and SC up and center the sticks. Inspect joints from a safe distance while E-STOP remains active. On damage, misalignment or uncertainty, leave it active. Do not move K1 or restart services.

Only the onsite operator should follow the guide's recovery procedure. Each stop clears separately. The controller release gesture requires at least three seconds after letting go. Actuator power can return immediately when the last stop clears. Never automate release. After a verified release, follow the guide's service recovery order with separate authorization. Stop Sim2Real before Bringup, verify both are down, start Bringup and wait for it to run before starting Sim2Real. Leave zenoh_daemon running. Confirm Link OK and the normal cyan pulses before Ready Pose.
