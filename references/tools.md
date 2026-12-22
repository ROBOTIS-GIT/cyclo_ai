# DYNAMIXEL tools and runtime behavior

| Task | Tools |
| --- | --- |
| Find models, official manuals and implementation evidence | [`robotis_source`](#search-robotis-sources-and-shops) |
| Inspect supported models, capabilities, unresolved operations and session permissions | `dynamixel_registry` |
| List adapters and scan a selected bus | `dynamixel_ports`, `dynamixel_scan` |
| Select one or several devices from one scan | `dynamixel_select`, `dynamixel_select_many`, `dynamixel_targets` |
| Inspect tables and read named fields | `robotis_source` with `action:"manual"`, `dynamixel_read` |
| Read a common field across a robot, with automatic batching | `dynamixel_read_many` |
| Inspect unknown controllers or raw byte ranges | `dynamixel_ping`, `dynamixel_read_raw` |
| Write documented settings, goals, modes or torque | `dynamixel_write` |
| Write one common RAM item across selected motors in one packet | `dynamixel_write_many` |
| Swap persistent device IDs with verified intermediate steps | `dynamixel_swap_ids` |

Read-only targets preserve read-only permissions. Scans remain usable for multiple selections until they expire or a bus operation invalidates them. Scan budgets adapt to the requested matrix; an optional explicit budget returns an incomplete result when time runs out. Large native group read requests are split into bounded SDK batches; they do not require the user to split a robot into groups of 16.

The bundled catalog covers 89 actuator documents through a shared contract engine. Firmware, encoding and item-specific conditions determine executable support. Custom tables use an [offline importer and reviewed contracts](custom-control-tables.md). Controllers and sensors can omit torque and baud registers; unknown encodings remain available as raw reads. See [item coverage](control-table-runtime.md) for remaining gaps, including original MX Current(68).

Serial, explicit TCP and UDP bridges are supported. The adapter passes rates including 6 Mbps to the OS; actual adapter/driver support and a bridge's downstream rate must match the connection. Windows COM aliases are normalized; Linux/macOS use canonical character-device identities. CI runs the offline suite on Linux, macOS and Windows. Physical adapter compatibility must be verified separately.

Verified register readback does not establish physical motion completion. Reset, reboot, flashing and unsupported encodings are separate capabilities, not generic register writes.

See [runtime configuration](device-runtime.md), [first connection](first-run.md), and the [skill catalog](skills.md).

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

Use a model name or the `catalogId` returned by `models`. The ID is a path in the official Docs sitemap. For custom devices, inspect the operator profile and `dynamixel_registry`. Public lookups never load operator tables, generated register rules or bundled search indexes.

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
