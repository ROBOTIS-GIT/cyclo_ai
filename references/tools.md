# DYNAMIXEL tools and runtime behavior

| Task | Tools |
| --- | --- |
| Find models, official manuals and implementation evidence | [`robotis_source`](#search-robotis-sources-and-shops) |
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

A completed scan registers verified devices and returns their names in `registeredTargets`. Pass each `devices[].target` directly to the read and write tools. Use `catalogId` to resolve a model ambiguity and `peerIds:[1,2]` to identify an observed dual-axis pair on a specific bus. For writes, only set `addressingVerified:true` or `isolatedBus:true` when the corresponding condition has been established for the explicit port or bus. A broadcast reply cannot establish address uniqueness.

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

- Goal Position waits for both Moving and Profile Ongoing to go from 1 to 0 on each motor. On [XM430](https://emanual.robotis.com/docs/en/dxl/x/xm430-w350/#moving-status123), Profile Ongoing is bit 1 of Moving Status. Other bits can remain set. [Y series](https://emanual.robotis.com/docs/en/dxl/y/ym070-210-a099-rh/#moving-status541) uses bit 2 of Moving Status for Moving. Models without a documented profile signal require explicit `waitForCompletion:false` for register verification alone.
- A zero Goal Velocity requests a stop and waits for Moving to clear. Nonzero velocity, current and PWM goals return after register checks and a status sample. They make no claim of motion completion.
- Set `timeoutMs` from 1 to 60000 when waiting. The default is 10000. A short move may finish before the first observation. The server reports `unconfirmed` if it never sees activity and `timeout` if it cannot confirm the end of observed motion in time. A hardware fault or failed status read also prevents completion. A timeout does not stop the motor. Inspect the device before deciding what to do next. Never retry an uncertain write automatically.

## Search ROBOTIS sources and shops

Call `robotis_source` for public information. It does not contact devices. A query alone searches current ROBOTIS Docs, GitHub and four shops. Live searches send keywords to external services, so keep private data out of queries. Set `live: false` to prevent network access even when hardware is enabled. The `CYCLO_OFFLINE` setting controls device access independently.

Request related registers and their explanations in one MCP call. The server checks the sitemap once and reads the model page once.

```json
{
  "name": "robotis_source",
  "arguments": {
    "action": "manual",
    "model": "XM430-W350",
    "query": ["goal_position", "present_position"]
  }
}
```

The response includes the matching Control Table rows in `items`. For each register with a matching manual section, inspect `anchor`, `description` and `section.sourceLines` for the original wording, limits and conditions. Compact results include excerpts. Set `detail:"full"` for longer sections and original table cells. If a section continues, use its `nextLine` as `startLine` in a follow-up request for that topic.

A manual query accepts a string or an array of up to 20 names or topics on the same page. `Goal Position` and `goal_position` match the same register. For arrays, check `topics` for each match and `missing` for unmatched terms. For a single topic, the top-level `sourceLines` and `nextLine` remain available. Omit `query` for the table of contents (`toc`) and a page of registers. Pass `nextOffset` as `offset` to continue through the rows.

### Migrate an existing client

Refresh `tools/list`. Replace the former `table` action with `manual`. The five previous tool names have been removed. Choose an action to skip unrelated sites and reduce latency. The default result limit is 10, or the number of manual queries if greater. The maximum is 100. Set `detail` to `full` for additional evidence where available.

| Previous tool | Example `arguments` | What to inspect |
| --- | --- | --- |
| `robotis_sources` | `{"query":"XM430-W350 Goal Position"}` | `sources` and per-site `searches`. Docs search uses sitemap paths and checks up to two candidate articles for matching text. |
| `dynamixel_models` | `{"action":"models","query":"XM430"}` | `models` lists matches. Supply `model` instead of `query` for the model's specifications. |
| `dynamixel_manual` | `{"action":"manual","model":"XM430-W350","query":"Operating Mode"}` | `sourceLines` contains article text blocks. Use `nextLine` as the next `startLine`. For a guide, replace `model` with e.g. `"guide":"docs/systems/omy/introduction"`. |
| `dynamixel_table` | `{"action":"manual","model":"XM430-W350","query":"goal_position","detail":"full"}` | `items` contains published rows and their associated sections, including mode limits and firmware notes where available. |
| `robotis_code` | `{"action":"code","repository":"DynamixelSDK","query":"GroupSyncWrite"}` | `sources` includes matching paths and available line excerpts. Use `path` for a specific file. |
| New shop action | `{"action":"shop","region":"korea","query":"XM430","detail":"full"}` | Regional product links, prices and sale information where published. |

Use a model name or the `catalogId` returned by `models`. The ID is a path in the official Docs sitemap. For custom devices, inspect the operator profile and the device scan result. Public lookups never load operator tables, generated register rules or bundled search indexes.

For [source files](../skills/robotis-integrate/references/dhi-source-workbench.md), use `repository` and `ref` in place of `package` and `profile`. To inspect a specific manual revision, replace `pinned` and `sourcePath` with `action:"code"`, `repository:"docs"`, the Git `ref` and the repository-relative `path`.

### GitHub scope

Without `repository`, live code lookup searches public ROBOTIS-GIT repository names, descriptions and READMEs. A server operator can set `CYCLO_GITHUB_PUBLIC_TOKEN` to a token limited to public repositories to use [GitHub code search](https://docs.github.com/en/rest/search/search#search-code) for organization-wide code queries. Only that endpoint receives the token. The server ignores Git credentials and other token variables. It filters results to public ROBOTIS-GIT repositories. Authenticated searches run online only and bypass the cache.

For a single repository, pass its name or `ROBOTIS-GIT/name`. The two supported upstream repositories are `ros-controls/ros2_control` and `ros-controls/ros2_controllers`. The server resolves the default branch or an explicit `ref` (branch, tag or commit) before reading files. Search compares paths and inspects up to eight candidate files per call. Check `inspected`, `unreadable`, `truncated` and `nextOffset` before concluding that a symbol is missing. For reproducible reads, pass the returned `revision` as `ref`.

```json
{"action":"code","repository":"DynamixelSDK","path":"python/src/dynamixel_sdk/group_sync_write.py","startLine":1,"lineCount":30}
```

### Regional shops

`region` defaults to `all`. Choose [`korea`](https://shop-kr.robotis.com/shop/), [`international`](https://shop-global.robotis.com/shop/), [`america`](https://robotis.us/) or [`japan`](https://e-shop.robotis.co.jp/) to limit the shop portion of a search. When a search starts with a model number followed by a topic, the shops receive only the model name. Use `action:"shop"` to send the full query to shops and skip Docs and GitHub. Korea and International accept 2 to 20 characters. For an offline lookup, repeat a previous product search with `live:false`.

Compact results use the search response. Full detail also reads up to three product pages per selected shop where needed. Check the listed currency and variant. Japan reports prices by variant, with tax-inclusive totals when available. An order button alone does not establish stock. Check the linked page before quoting current terms.

### Freshness and failures

Check `origin`, `searchedAt`, `oldestRetrieval` and the per-site `searches` where available. Every live lookup contacts the selected sources. If the server confirms that a saved response is current (HTTP 304), the client reuses it. A failed live request never falls back to older content. A partial response indicates missing results from one or more sources. An empty list on a successful site means no matches.

With `live:false` the client reads only cached responses, including the sitemap needed for model lookups. A missing response produces an error or partial results when other sites have cached data. A cold cache cannot answer queries. Saved responses can be older than the current website.

The server keeps up to 16 responses in memory and 64 on disk under `CYCLO_SOURCE_CACHE` or `$XDG_CACHE_HOME/cyclo-ai/sources` (default `~/.cache/cyclo-ai/sources`). Cached public responses can contain the original search terms.
