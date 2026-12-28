# Product configuration and TableSync traces

Filter `products` in the [product map](../../../references/dhi-products.json) by package and profile. Select the relevant artifact paths and [inspect the code](../SKILL.md#find-an-implementation) at the listed repository and revision. Verify the user's loaded configuration separately. Do not infer a dependency commit from a consumer's mutable `main`/distribution `.repos` reference.

## Consumer coverage

The curated snapshots include OpenMANIPULATOR (OM-X, OMY/OMX variants), ROBOTIS Hand (HX5-D20 revisions and left/right), AI Sapiens K1, AI Worker FFW configurations, RH-P12-RN-A, the TurtleBot3 Autorace **arm configuration**, and DHI demos. Their artifact inventories contain launch argument expressions, xacro conditions/includes, plugin alternatives, ordered GPIO parameter sequences and interface declarations. These are source-backed discovery records; the analyzer does not claim that all alternatives execute simultaneously or that every possible argument combination has been tested. Additional candidates and public-manifest search coverage are recorded separately; repository names and package dependencies alone do not establish a working physical integration. The TurtleBot3 arm record does not imply its mobile base uses DHI.

For a product question:

1. Resolve exact robot variant/revision, physical versus simulator/mock mode, launch entrypoint, arguments and namespaces. Search product paths first, then read the launch and xacro include chain. Do not execute the launch to find its arguments.
2. Trace selected controller YAML and spawner arguments, including inactive/delayed/conditional controllers and controller-manager namespace. A configured update rate is not measured loop frequency or actuator bandwidth.
3. Identify the selected hardware plugin. K1 MuJoCo and radio receiver configurations use different plugins; do not import DHI torque behavior into them. Older sources may use `fake_components/GenericSystem`, newer ones `mock_components/GenericSystem`; resolve the actual ROS version rather than silently renaming it.
4. Compare every hardware parameter, GPIO role, `comm_id`, virtual `model_num`, interface, matrix and unit override with the actual DHI source. If a consumer declares parameters absent from the indexed driver (for example optimized-read settings in K1 HAT), report source drift and locate its intended dependency branch or installed patches. Do not assert the parameter works because xacro accepts it.
5. Use the offline inspector on the **expanded** user description and actual selected YAML. Preserve original artifact hashes and separate source defaults from observed runtime evidence. Explain missing model firmware, controller claims or calibration instead of guessing.

## Trace TableSync

TableSync mirrors data in the device controller. Host SDK GroupSyncRead/GroupSyncWrite and ROS controller synchronization operate at separate layers. The indexed DHI implementation has no generic `use_table_sync` switch. Product GPIO parameters initialize controller registers. Virtual devices route mirrored data through controller IDs and model tables.

- Check the controller model, bus protocol, firmware, slot and channel definitions, enable and watchdog behavior, memory class and power or torque prerequisites. The [HX Hand TableSync mapping](https://docs.robotis.com/docs/systems/hx/specifications/control_table/#tablesync-id-read-address-read-size-write-address-write-size-read-data-write-data-1024--2013) describes five channels with up to six slots per channel. ID 255 disables a slot. Compare the firmware and configured slots. Report any conflict between an example and its table. Leave the minimum firmware unspecified unless the manual or source establishes it.
- Follow the product xacro in order. Locate the controller disable step, slot IDs, addresses and sizes, then any later enable step. DHI iterates declared GPIOs and `InitItem` groups writes within each GPIO. Parameter maps can lose XML ordering. Keep each dummy GPIO phase separate.
- Match `virtual_dxl` and `virtual_sensor` roles, virtual IDs, `comm_id` and `model_num` to mirrored field addresses, widths and unit rows. The virtual model number selects a decoder. It proves neither a separate actuator response nor the physical register layout.
- Trace DHI and SDK handler grouping, direct or indirect layouts, conversions and read/write buffers. Identify which address space each field belongs to (physical servo, controller, mirror region or host process interface).
- Separate configured enable values from observed state. Watchdog events, power, errors and failed initialization can change the result. Never run recovery or toggle power or TableSync to answer a question.

## Reviewed product-specific distinctions

The pinned right Hand rev2 configuration sets Table Sync Enable to 0 on controller ID 110 and declares SyncTable mappings. A later dummy GPIO enables TableSync. Virtual IDs starting at 111 route through `comm_id=110` and configured mirror model numbers. Read the Hand xacro and corresponding DHI `.model` files because mirror widths and addresses differ from the physical actuator table.

In the pinned OMY END configuration, virtual model 231 routes through controller ID 210. Use the END layout for the mirror addresses and sizes. The [OMY control tables](https://docs.robotis.com/docs/systems/omy/specifications/control_table/#control-table-structure) place Table Sync Enable at address 514 on BASE and 46 on END. The HX Hand uses [address 70](https://docs.robotis.com/docs/systems/hx/specifications/control_table/#tablesync-enable-70). For [BASE EEPROM writes](https://docs.robotis.com/docs/systems/omy/specifications/control_table/#initial-value), DXL Power Enable (512) must also be 0. Verify each layout against the exact unit. These addresses confer no permission to write registers.

Some consumer configurations select current controllers, others position/impedance, tactile/pressure, IMU or receiver broadcasters. Do not specialize the reasoning to one example: trace arbitrary declared interfaces and their actual mapping. The same process applies to custom product configurations and future official repositories outside this curated subset.

To extend/update coverage, regenerate source metadata from explicitly pinned local checkouts with `scripts/index_dhi_sources.py` and `scripts/index_dhi_products.py`, inspect diffs and run source/configuration evaluations. A refresh never automatically grants register execution or replaces a user's configured dependency.
