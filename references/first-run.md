# First use and first success

Choose the user's goal before setup: official manual/model selection, DYNAMIXEL configuration, robot-arm software integration or AI Sapiens learning/deployment preparation. An explanation or selection question needs no device connection. Installing this package creates no hardware permission, GPU executor or credentials.

## Prepare the package

Follow the [quickstart](../README.md#quickstart) for your archive. Keep the entire directory together, including the manifests, skills and references. The portable package uses uv and Python 3.10 or later. The platform package includes its Python dependencies and requires the matching interpreter. Neither installation includes robot drivers, training frameworks or simulators.

After [installing the plugin](hosts.md), start a fresh conversation with `$cyclo` in Codex or `/cyclo-ai:cyclo` in Claude Code. Ask the agent to find official XM430 model pages using the host's web tools. If those tools are unavailable, ask which models the local index lists and which details still need checking.

To check the local MCP server separately, call `dynamixel_device` with `{"action":"targets"}`. This reads session records without opening ports. An empty list is valid. If the tool is missing, check the host installation before trying device operations.

Examples: “Help me select a DYNAMIXEL for my application”, “Explain current-based position control”, “Help me prepare robot-arm DHI and ROS 2 control configuration”, “Prepare AI Sapiens walking-policy training”. For model selection ask required continuous load/torque-speed, voltage, interface, size and environment, then retrieve exact official specifications. Do not choose from stall torque alone or substitute a related model.

## Discover and configure an actuator

For custom models, customer-supplied Control Tables, or a requested transport/rate outside the bundled provider, first use [custom devices and external Control Tables](custom-control-tables.md). Import a reviewed custom profile first, then use the same product MCP discovery steps below. Do not force a custom device into a different catalog model or require another approval solely because a custom profile is needed. Preserve actual operator policy restrictions and source/live prerequisite checks.

Live tools are available, but a concrete bus/operation must be authorized and its runtime configured before use. Use mocks when live access is outside scope. Without an operator file, explicitly confirmed port listing and a bounded scan using `port` can establish an observed target; no global unlock is required. An optional port-only operator config can persist or restrict discovery without knowing model, firmware, current ID or baud:

```json
{
  "allowPortDiscovery": false,
  "buses": {
    "bench": {
      "port": "/dev/REPLACE_WITH_CONFIRMED_ADAPTER",
      "allowScan": true,
      "allowConfigure": false
    }
  },
  "targets": {}
}
```

Replace the placeholder with the authorized adapter. Use [device discovery](tools.md#discover-and-register-devices) for examples of the four actions. A configuration file is optional.

For a read-only request, you can go straight to [`dynamixel_read`](tools.md#read-devices). For example, `{"ids":[1],"items":["Present Position","Present Temperature"],"dryRun":false,"confirmed":true}` reads two items from ID 1 in one call. The server looks for that ID if the session has no matching target. Use a specific port or bus when multiple devices share the ID.

1. For an authorized scan, call `dynamixel_device` with `{"action":"scan","dryRun":false,"confirmed":true}`. Omit the location for automatic discovery, or supply a specific `port`, named `bus` or existing `target`. Use `mode:"full"` to expand the default quick search.
2. Check `complete`, errors, device identities and `registeredTargets`. If automatic discovery finds no adapter or lists several possible FTDI ports, use `{"action":"ports","confirmed":true}` to inspect the candidates and specify the correct `port`. A scan registers identified targets automatically. A scan-only grant stays read-only.
3. Pass the returned names in `targets` to `dynamixel_read` or [`dynamixel_write`](tools.md#write-devices). Before previewing a write on a registered motor, verify unique addressing and record it with a scan on the explicit port or bus. Then preview an LED write with `{"targets":["motor1"],"items":{"LED":1}}` and check the prerequisites. The customer’s concrete command supplies authorization for that operation. Do not infer unique addressing from a ping.
4. A verified ID or baud change updates the session. After an uncertain operation, confirm closure and inspect the device state before scanning again. Never retry an uncertain write automatically.
5. Use `dynamixel_device` with `{"action":"targets"}` to check cached names and status. The server leaves the operator file unchanged. Dynamic registrations last until the server exits.

All indexed actuator records use one source-bound capability engine; absence/unresolved conditions block only that operation. No physical-device certification is implied. Full snapshot continuity checks are stronger than a destination-ID reply but cannot establish a unique physical serial identity when the hardware provides none; verified addressing and operator confirmation remain necessary. The [generic Control Table tools](control-table-runtime.md) also handle source-resolved Torque Enable, Operating Mode and goal items after the customer explicitly requests them. No unknown raw address, reset, recovery or flashing action is inferred. The current inventory retains two unresolved manufacturer write contracts: Current(68) on original MX-64/MX-106. Do not guess their semantics or promise physical-device certification.

## Robot arm and learning preparation

For ROS 2/DHI, read [integration guidance](../skills/robotis-integrate/references/ros-sdk.md). Collect the actual platform URDF, joint/actuator mapping, distribution and versioned model tables. For a new isolated mock scaffold, locate the [generator](../scripts/prepare_ros2_mock.py) relative to this installed guide. Use Python 3.10+ with PyYAML or the interpreter that matches your offline bundle. Replace each placeholder with an absolute path. The [synthetic fixture](../tests/fixtures/arm-mock-spec.json) shows the required fields. Supply your own calibrated values.

```sh
python3 -I -B "<absolute-plugin-root>/scripts/prepare_ros2_mock.py" "<absolute-spec-path>" "<new-output-directory>"
```

The generator preserves existing files and emits Xacro, controller YAML, a mock-only launch file and a separate DHI review plan. Expand with `xacro`, inspect joint/interface consistency, and keep the real DHI plugin out of mock bringup. Launch only after the requested ROS environment exists and network/process startup is authorized. Xacro validation does not prove ROS runtime or real robot acceptance.

For [K1 walking training](../skills/ai-sapiens-walking/SKILL.md), ask which of Cyclo Lab or Cyclo MJLab to use only if the choice is still open. Check actual prerequisites and executor before a bounded environment-list/simulation smoke test. If Python/ROS/simulator/GPU prerequisites are missing, identify that boundary and deliver the preparation steps; do not start downloads, GPU training or a substitute environment implicitly.

Scaffold sources: [Jazzy mock components](https://control.ros.org/jazzy/doc/ros2_control/hardware_interface/doc/mock_components_userdoc.html), [controller manager/spawner](https://control.ros.org/jazzy/doc/ros2_control/controller_manager/doc/userdoc.html), and the [pinned DHI plugin declaration](https://github.com/ROBOTIS-GIT/dynamixel_hardware_interface/blob/6bb5f93ecad1fe3c231e3ece580344e8f0a6efc3/dynamixel_hardware_interface_plugin.xml). The scaffold is a synthetic two-joint-style preparation aid, not a replacement for the product's real URDF, transmissions or driver lifecycle review.
