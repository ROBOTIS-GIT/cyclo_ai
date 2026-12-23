# Runtime architecture

Codex and Claude Code start one Python process for the MCP server. Only the MCP SDK writes to stdout. Diagnostic messages go to stderr. The 28 skills share the same server.

```text
Host ──stdio──> cyclo_ai.server ──> Tools.call
                                    ├── source ─────> official sites and HTTP response cache
                                    └── session and bus policy
                                         └── device operations
                                              └── SDK connection
                                                   └── serial, TCP or UDP
```

## Where to make a change

Paths start at `src/cyclo_ai/`. Device modules live in `dynamixel/` and have no MCP imports.

| Files | Responsibility |
| --- | --- |
| `server.py`, `tool_schema.py`, `tools.json` | Register the four tools, validate arguments, supply defaults and return MCP content and errors |
| `config.py`, `tools.py` | Load operator policy, check permission and confirmation, route previews and live requests |
| `session.py` | Register observed devices and track inherited permissions, revisions and reconciliation |
| `bus.py`, `cancellation.py` | Reserve the physical bus, check cancellation and confirm closure |
| `read_selection.py`, `reading.py` | Resolve read targets, combine adjacent ranges and report results for each device |
| `writing.py`, `motion.py` | Check write targets, sequence profile and goal writes, and monitor each motor on the reserved bus |
| `discovery.py`, `control.py`, `group.py`, `workflow.py` | Inspect devices, plan and verify reads, writes and address transitions |
| `registry.py`, `catalog_json.py`, `custom_tables.py` | Resolve models and item metadata from checked catalog shards and operator profiles |
| `table_conditions.py`, `validation.py` | Apply scalar and live conditions, resolve indirect items and recheck outgoing bytes |
| `sdk.py`, `transports.py`, `upstream/` | Use the pinned ROBOTIS packet handlers over serial, TCP and UDP |
| `source.py`, `source_cache.py` | Route source requests, rank results and cache public responses |
| `knowledge.py` | Verify pinned files for offline maintenance and validation |
| `source_docs.py`, `web_search.py`, `shop_details.py` | Parse official manuals, reference tables and regional shop listings |
| `github_source.py` | Search public repositories and read a file at a specific commit |

Public lookups access the HTTP cache without starting a device session. The first device request loads the bundled registry. When `CYCLO_PRODUCTS_CUSTOM_TABLES` is set, startup still validates the operator profile and loads the registry.

The SDK connection accepts a registry and exposes synchronous packet operations. To test the full policy path, pass a connection factory and a lease factory to `Tools` as shown in [the policy tests](../tests/test_policy.py). To use a device operation directly in Python, supply a registry, an owned `Link` and a verified target as in [the operation tests](../tests/test_operations.py). Direct callers own authorization, bus reservation and session recovery.

## Ownership and cancellation

Each worker holds a bus lease across transport changes. A competing request waits up to two seconds for the bus, subject to its own deadline. It waits outside the session lock so other buses can continue. The worker checks the selected targets again before opening the transport. If the bus stays busy, the request returns `BUS_BUSY` without sending a packet.

The OS locks a persistent `.lease` file for each bus key. Windows locks one byte, and Linux and macOS use `flock`. Closing the descriptor releases the lock. The OS also releases it when the owning process exits. Keep these files in place so workers always lock the same file.

Cancelling an asyncio task cannot interrupt a running driver call. The worker checks the cancellation flag and deadline between operations and before transmission. It closes its connection before releasing the lease. If closure fails, the worker leaves the bus locked until the process exits. A timed-out write can have reached the device. Wait for closure, inspect the bus and scan again before another write.

## Device contracts

A completed scan registers unambiguous targets with the permissions of the scanned bus. An incomplete scan leaves that bus’s existing registrations intact. Address changes require verified addressing and destination checks. The SDK connection rechecks identity, item layout, live conditions and encoded bytes immediately before transmission. A verified register value does not establish physical motion.

Large reads use batches of at most 16 IDs and 4096 returned bytes. The entire operation spans multiple observations. Integer reads up to six bytes fit in exact JSON numbers. Seven- and eight-byte integers use decimal strings. Wider blocks retain raw bytes.

The [release inventory](../release-files.json) lists the files allowed in source and install archives. See [release preparation](releasing.md) for dependency bundles and verification.
