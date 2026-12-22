# Standalone DYNAMIXEL product runtime

`cyclo-mcp` uses the [pinned ROBOTIS DynamixelSDK](../src/cyclo_ai/dynamixel/SDK-UPSTREAM.json) directly. Its [license](../src/cyclo_ai/dynamixel/upstream/LICENSE) and original source files ship with the package.

## Runtime and configuration

Follow the [quickstart](../README.md#quickstart). Set `CYCLO_OFFLINE=1` or `CYCLO_PRODUCTS_ENABLE_HARDWARE=0` to disable device discovery and access. These switches govern hardware. Manual reads, source code reads and [live searches](tools.md#search-robotis-sources-and-shops) can still contact public sites. For offline searches, call `robotis_source` with `live: false`.

Optional `CYCLO_PRODUCTS_CONFIG` binds named buses/targets with separate discovery, scan and configuration permissions. Without a policy file, discovery can scan recognized adapters or a specified port. A completed scan registers the identified endpoints. Explicit policies cannot be bypassed with dynamic aliases. Scans, reads and writes require the customer's authorization and `confirmed:true`; previews do no device I/O. Dynamic targets are session-local and become blocked after uncertain state, binding changes or unconfirmed closure. Operator files are never rewritten.

## Transport

`port` accepts a discovered serial device or an explicit `tcp://host:port` / `udp://host:port` packet-bridge endpoint. The plugin-owned serial adapter delegates to pyserial and supports the SDK's standard host rates plus 4.5, 6 and 10.5 Mbps without changing vendored SDK source. Driver/adapter errors propagate before any register write. Baud transitions open/probe the destination rate before writing. A supported host rate is not proof of an actual bridge channel's physical rate; bridge routing and channel configuration are never changed implicitly.

TCP/UDP adapters expose the SDK's byte-port interface with bounded connect/send/receive behavior. Their host baud is metadata for an already configured bridge; it does not configure a network channel. The cooperative lease owns serial canonical path/device identity or the whole explicit network host, so concurrent requests and baud reconnects cannot overlap participating operations. DNS aliases, separate hosts, and unrelated tools are outside that cooperative guarantee.

Stop older MCP servers before upgrading. This version ignores legacy `.lock` files, so older and newer servers cannot coordinate access to the same bus. Leave the new `.lease` files in place. The operating system releases the lock when the owner exits, even after a forced shutdown.

If a request returns `BUS_BUSY`, another operation held the bus for the two-second wait. The request sent no packets. Check for an active scan or an earlier operation that could not confirm closure. If closure failed, stop the owning process and verify the device state before issuing another write. See [ownership and cancellation](architecture.md#ownership-and-cancellation).

## Catalog and custom devices

`dynamixel_device` with `action:"ping"` and `dynamixel_read` with `address` and `length` permit explicit, bounded, read-only inspection of unindexed controllers/sensors that have no actuator torque/baud register contract. They return Ping evidence and raw bytes without inventing a model table, signed units or write permission. Target-specific grants cannot change the inspected ID/rate/protocol; explicit bus grants and all offline/confirmation/binding/lease checks remain in force. Use source-resolved named reads where available.

The bundled catalog retains 89 actuator documents and the item inventory, including precise firmware/mode/torque/lock/range conditions. Reads return actual bytes, raw values where known, and unit/scale metadata. Writes target one exact source-resolved item; torque, operating mode, limits and goals are never changed as prerequisites for a different request. Unknown widths/encodings or manufacturer write contracts remain explicitly unresolved. Original MX Current(68) is not silently mapped to Goal Torque(71).

[Custom Control Tables](custom-control-tables.md) are native operator-owned profiles loaded at startup through `CYCLO_PRODUCTS_CUSTOM_TABLES`. An offline XML importer generates a reviewable profile; RW attributes alone do not grant writes. The registry and packet checks validate source hashes, explicit firmware applicability, non-overlapping register definitions, raw encodings/bounds and declarative live conditions. Namespaced `custom/` identities cannot replace bundled catalog entries. Custom models use the same discovery, read, write, ID and baud operations and can be selected on multi-device buses without a global catalog edit. The initial custom schema supports single-axis scalar writes; custom protocol changes, indirect aliases and unresolved conditions require additional source-contract support rather than guessed behavior.

[`dynamixel_read`](tools.md#read-devices) checks each motor's layout before combining adjacent items. It uses Protocol 2 Sync Read for matching ranges and Bulk Read for supported mixed layouts. Protocol 1 Bulk Read support depends on the model. The SDK splits large transfers into bounded batches. Samples can come from different instants even within one request.

`dynamixel_write` handles one named item, including ID and baud through verified transitions. The legacy public configure and multi-item read tools are removed. `dynamixel_swap_ids` performs `A -> temporary`, `B -> A`, `temporary -> B` under one bus lease with identity, prerequisites, destination probes, continuity/readback and closure checks at each step. Failures retain the observed partial state for read-only reconciliation and never trigger a blind retry or rollback. Identical model/firmware values are not proof of a unique physical serial identity.

See [item-level conditions and coverage](control-table-runtime.md). Reset/reboot/flash are not register writes and are not exposed. Tests establish synthetic workflow and packet/stdio behavior; they do not certify physical devices, firmware revisions, motion, timing or an installed host session.
