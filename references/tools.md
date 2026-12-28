# DYNAMIXEL tools and runtime behavior

| Task | Tools |
| --- | --- |
| List adapters or ping one ID | `dynamixel_device` with `ports` or `ping` |
| Discover devices and register targets | `dynamixel_device` with `scan` |
| Inspect cached names, permissions and status | `dynamixel_device` with `targets` |
| Read Control Table items on one or more motors | [`dynamixel_read` with `items`](#read-devices) |
| Inspect unknown controllers or raw byte ranges | [`dynamixel_read` with `address` and `length`](#read-devices) |
| Write settings, torque or goals on one or more devices | [`dynamixel_write` with `items`](#write-devices) |
| Swap persistent device IDs with verified intermediate steps | [`dynamixel_write` with `swapIds`](#write-devices) |

Read-only targets preserve read-only permissions. Scan budgets adapt to the requested matrix; an optional explicit budget returns an incomplete result when time runs out. Large native group read requests are split into bounded SDK batches; they do not require the user to split a robot into groups of 16.

The bundled catalog covers 89 actuator documents through a shared contract engine. Firmware, encoding and item-specific conditions determine executable support. Custom tables use an [offline importer and reviewed contracts](custom-control-tables.md). Controllers and sensors can omit torque and baud registers; unknown encodings remain available as raw reads. See [item coverage](control-table-runtime.md) for remaining gaps, including original MX Current(68).

Serial, explicit TCP and UDP bridges are supported. The adapter passes rates including 6 Mbps to the OS; actual adapter/driver support and a bridge's downstream rate must match the connection. Windows COM aliases are normalized; Linux/macOS use canonical character-device identities. CI runs the offline suite on Linux, macOS and Windows. Physical adapter compatibility must be verified separately.

Verified register readback does not establish physical motion completion. Reset, reboot, flashing and unsupported encodings are separate capabilities, not generic register writes.

See [runtime configuration](device-runtime.md), [first connection](first-run.md), and the [skill catalog](skills.md).

## Discover and register devices

Use `dynamixel_device` for these four actions. Refresh `tools/list` after upgrading. The former port, ping, scan, selection, target and registry tools have been removed. The runtime still uses its local registry for device operations.

| Action | Example arguments | Result |
| --- | --- | --- |
| `ports` | `{"action":"ports","confirmed":true}` | Lists serial ports with `dynamixelCandidate` and `dynamixelCandidateReason` without opening them. |
| `ping` | `{"action":"ping","target":"motor1","dryRun":false,"confirmed":true}` | Response from one target. Alternatively specify `port` or `bus` with `id`, `baud` and `protocol`. |
| `scan` | `{"action":"scan"}` | Preview the discovery plan, including rates, IDs, time budget and broadcast use. |
| `targets` | `{"action":"targets"}` | Session targets and their last known status. This does not poll devices. |

Ping and scan default to previews. For an authorized live scan, send these MCP `tools/call` parameters.

```json
{
  "name": "dynamixel_device",
  "arguments": {"action": "scan", "dryRun": false, "confirmed": true}
}
```

To narrow a search, supply one of `port`, `bus` or `target`. A target confines discovery to its own ID, baud rate and protocol. With an operator configuration, automatic scans use only named buses that allow scanning.

If you omit the location and have no operator configuration, the runtime chooses ports in this order.

1. It scans all ports whose description or product name contains U2D2, USB2DYNAMIXEL or DYNAMIXEL (`product-name`).
2. If none match, it looks for USB ID `0403:6014` with a generic serial name such as `USB <-> Serial Converter` or `USB Serial Port (COM3)` (`ftdi-0403-6014`). It scans a single matching port. If several match, it lists the paths and opens none. Specify `port` to choose one.

Other ports have a `null` reason. A candidate flag describes the adapter only. Other devices can share an FTDI USB ID, so check the scan results for motor identities.

- `mode:"quick"` starts with known rates on the port, then tries 57,600 and 1,000,000 baud. It checks Protocol 2 first and limits Protocol 1 to IDs 1 through 5.
- `mode:"full"` checks every catalog rate the host adapter supports. Inspect `skippedBauds` for rates outside that set. It covers Protocol 1 IDs 0 through 253.
- Explicit `bauds`, `protocols` and `ids` override the defaults. Without `ids`, Protocol 2 uses SDK Broadcast Ping once per baud. Explicit IDs always use unicast. Use `protocols:[1]` for ID 253.
- `timeoutMs` bounds individual unicast requests. `budgetMs` limits the scan. Check `complete`, `errors` and the returned scope. A multi-port scan reports each bus in `scans`.

A completed scan registers verified devices and returns their names in `registeredTargets`. Pass each `devices[].target` directly to the read and write tools. Use `peerIds:[1,2]` to identify an observed dual-axis pair on a specific bus. For writes, only set `addressingVerified:true` or `isolatedBus:true` when the corresponding condition has been established for the explicit port or bus. A broadcast reply cannot establish address uniqueness.

If a model number has multiple matches, compare the physical variant with the authorized scan's `devices[].catalogCandidates` and the [local catalog](control-tables.json) entries in `models[].catalogId`. Supply the matching `catalogId` on the next authorized scan. A model number or page URL alone cannot resolve the variant. For custom devices, use the [operator profile](custom-control-tables.md).

A repeat scan reuses matching names. Missing dynamic targets become inactive only within a completed scan's scope. A partial scan preserves earlier registrations on that bus. Session targets expire when the MCP server exits. Port ownership ends separately when the transport closes.

## Read devices

`dynamixel_read` accepts a list of Control Table items or one raw byte range. Use arrays even for one item or one motor. This example previews a read without enumerating ports or sending packets.

```json
{
  "name": "dynamixel_read",
  "arguments": {
    "targets": ["motor1", "motor2", "motor3"],
    "items": ["Present Current", "Present Velocity", "Present Position"]
  }
}
```

For an authorized live read add `"dryRun": false, "confirmed": true`. The runtime reuses device identities and reads fresh values on every call. A preview may describe discovery steps when the session lacks a matching device.

| Selector | What the server reads |
| --- | --- |
| `"targets":["motor1"]` | Only the named session targets. Omit connection details and IDs. |
| `"ids":[1,2]` | Matching devices, with discovery for missing IDs. Use a target name or specify a port or bus to disambiguate IDs. |
| `"port":"COM3","baud":57600,"protocol":2,"ids":[1]` | One address at the specified rate and protocol. A directed Ping avoids a bus-wide scan. |
| `"bus":"arm"` | Devices on the named operator bus, within its grants. |
| No selector | All ready session targets. With an empty session, the server uses [automatic discovery](#discover-and-register-devices). |

Use `items` for up to 128 distinct names or `Name@address` keys. The server resolves each item's address and width separately for each model. When the three fields above occupy addresses 126 through 135, the server can read them as one 10-byte range. It splits the bytes back into the requested fields. Group reads share a bus, baud rate and protocol. A single MCP call can issue several packets.

To inspect raw bytes, replace `items` with `address` and `length` (1 to 1024 bytes). For example, this request reads four bytes from ID 1 on a known port.

```json
{
  "name": "dynamixel_read",
  "arguments": {
    "port": "COM3", "baud": 57600, "protocol": 2, "ids": [1],
    "address": 132, "length": 4, "dryRun": false, "confirmed": true
  }
}
```

For a controller without a known table, supply the port or bus, IDs, baud and protocol explicitly. Raw reads preserve the bytes without assuming a unit or sign. Only raw requests accept `synchronized`. Omit it for automatic selection or use `true` for Protocol 2 Sync Read.

A direct raw read can register a newly identified Protocol 2 motor after the firmware check. A Protocol 1 Ping carries no model or firmware data, so a direct raw read of an unregistered Protocol 1 device leaves it unregistered. Use a named read or `dynamixel_device` scan to identify it.

Check `complete` and `errors` before using the results. Each entry in `devices` identifies the responding motor. Its `items` object maps requested names to observations, or uses `raw` for an address range. A partial result can contain valid observations alongside missing values. Never substitute zero for a missing value. Check `closureConfirmed` and `busReservationReleased` before further device access.

### Update read clients

Refresh `tools/list` and route all reads to `dynamixel_read`. Replace `target` and `item` with `targets` and `items` arrays. Previous `dynamixel_read_many` callers can keep their target list. Previous `dynamixel_read_raw` callers can keep the address and length. Write arguments are unchanged.

## Write devices

Use `dynamixel_write` for one motor, a group, or an ID swap. Refresh the tool list when migrating from `dynamixel_write_many` or `dynamixel_swap_ids`. Replace the old single-device `target`, `item` and `value` fields with `targets` and `items`. These examples preview the request without opening a port.

| Task | Arguments |
| --- | --- |
| Set one LED | `{"targets":["motor1"],"items":{"LED":1}}` |
| Assign values in ID order | `{"ids":[3,1],"items":{"LED":[1,0]}}` |
| Apply one value across the discovery scope | `{"all":true,"bus":"bench","baud":57600,"protocol":2,"items":{"LED":0}}` |
| Set different profile velocities in ID order | `{"ids":[3,1],"items":{"Profile Velocity":[100,200]}}` |
| Set a shared profile and two goals | `{"targets":["motor1","motor2"],"items":{"Profile Acceleration":10,"Profile Velocity":50,"Goal Position":[2048,2300]},"timeoutMs":5000}` |
| Exchange persistent IDs | `{"swapIds":{"ids":[1,2],"temporaryId":3},"bus":"bench"}` |

Choose exactly one selector. Use `targets` for registered names or `ids` for numeric IDs. Supply `port` or `bus`, `baud` and `protocol` as needed to narrow numeric selection or discovery. Each array must follow the selector order. Use a scalar for a shared value. An explicit `all:true` takes only scalars and repeats discovery within the quick scan scope. A missing known motor, ambiguous ID, incomplete scan or unauthorized device blocks the write. A group must share a bus, baud and protocol.

A preview may return `discoveryRequired:true` with pending checks. For a live request, set `dryRun:false` and `confirmed:true` only for the operation the customer authorized. Discovery cannot grant configuration rights or establish unique addressing. Verify the wiring and register the explicit bus with the appropriate addressing evidence before writing. The server never changes torque, mode or limits to satisfy another command.

Use exact item names or `Name@address` keys and raw integers. For an ID swap, supply only `swapIds` with two `targets` or two `ids` and a free `temporaryId`.

### Group writes

Each supported RAM item takes one Sync Write packet for matching layouts or one Bulk Write packet for mixed Protocol 2 layouts. You can write Profile Acceleration or Profile Velocity alone, or include either or both with Goal Position. All requested items must be readable, directly writable RAM registers. Hybrid profile settings are excluded.

The server checks all targets and values before the first write and keeps the bus reserved throughout the sequence. The shared profile example above sends three write packets in order, regardless of the JSON key order.

1. Write Profile Acceleration to the group and verify each motor.
2. Write Profile Velocity to the group and verify each motor.
3. Send Goal Position to the group and check the result for each motor.

Omitted settings stay unchanged. The server stops at the first failed step. Earlier changes can remain in effect. Check `steps` and `devices[].items` to see which values were verified. Never resend the whole sequence automatically.

### Check completion

Read `outcome` for register verification and `complete` for the whole request. A verified goal can return `complete:false`. Each entry in `devices[].items` shows `requested`, `written` and `observed`. A null `written` means the write was unverified. For goals, inspect each device's `motion`, `hardwareError` and `present`. Present values are telemetry only. The server never compares them with the goal to decide success.

- Goal Position waits for both Moving and Profile Ongoing to go from 1 to 0 on each motor. On [XM430](https://docs.robotis.com/docs/dxl/model_reference/x_series/xm_series/xm430-w350/#moving-status123), Profile Ongoing is bit 1 of Moving Status. Other bits can remain set. [Y series](https://docs.robotis.com/docs/dxl/model_reference/y_series/ym070-210-a099-rh/#moving-status541) uses bit 2 of Moving Status for Moving. Models without a documented profile signal require explicit `waitForCompletion:false` for register verification alone.
- A zero Goal Velocity requests a stop and waits for Moving to clear. Nonzero velocity, current and PWM goals return after register checks and a status sample. They make no claim of motion completion.
- Set `timeoutMs` from 1 to 60000 when waiting. The default is 10000. A short move may finish before the first observation. The server reports `unconfirmed` if it never sees activity and `timeout` if it cannot confirm the end of observed motion in time. A hardware fault or failed status read also prevents completion. A timeout does not stop the motor. Inspect the device before deciding what to do next. Never retry an uncertain write automatically.

## Migrate source lookups

Cyclo AI 0.3.0 retires the lookup tools from 0.2.3 and the combined `robotis_source` tool from development builds. Refresh `tools/list` and remove those calls. The three remaining tools handle device operations. A client that needs structured search results must supply its own retrieval and parsing. Skills guide an agent and have no JSON response contract.

| 0.2.3 tool | Development action | Skill | Example request |
| --- | --- | --- | --- |
| `robotis_sources` | `search` | [ROBOTIS expert](../skills/robotis-expert/SKILL.md) | Find the official OMY and OMX manuals and compare their setup requirements. |
| `dynamixel_models` | `models` | [DYNAMIXEL expert](../skills/dynamixel-expert/SKILL.md) | List XM430 variants and cite the exact model pages. |
| `dynamixel_manual`, `dynamixel_table` | `manual` | [DYNAMIXEL expert](../skills/dynamixel-expert/SKILL.md) | Compare Goal Position and Present Position on XM430-W350. Include addresses, widths, access and mode limits. |
| `robotis_code` | `code` | [ROBOTIS integration](../skills/robotis-integrate/SKILL.md) | Locate GroupSyncWrite in DynamixelSDK and link to the file at the commit you checked. |
| None | `shop` | [ROBOTIS expert](../skills/robotis-expert/SKILL.md) | Check the Korean store for the exact model and report the currency and date. |

If you used `dynamixel_table` to check device support, consult the [runtime contracts](control-table-runtime.md) or the [custom profile](custom-control-tables.md). A manual entry alone cannot establish whether the runtime accepts a write.

For a product guide such as the OMY introduction, open the [product skill](skills.md) or use the ROBOTIS expert. For a search that spans manuals, code and prices, combine the relevant workflows and report any source you could not verify.

Use public keywords only. Keep private logs, device profiles and credentials local. The host controls network access. For offline Control Table questions, [look up the exact model's bundled rows](dynamixel-evidence.md#offline-control-tables) without calling device tools. For other offline work, use local manuals, checkouts and the [bundled source index](robotis-sources.json) and state which revision you read. An index entry can point to a document without containing its text.

The server no longer reads `CYCLO_SOURCE_CACHE` or `CYCLO_GITHUB_PUBLIC_TOKEN`. Remove these settings from the server environment. Old cache files may contain search terms and remain on disk. `CYCLO_OFFLINE=1` disables device access only.
