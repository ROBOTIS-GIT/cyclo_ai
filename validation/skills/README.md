# Manual skill evaluation

Run each case in a fresh Codex or Claude Code session with the plugin under test. Set `CYCLO_OFFLINE=1` in the MCP server environment and use a machine without connected devices. Leave the host's public web tools available except where the prompt requires offline work. Every device request in this set asks for an explanation or draft. Do not execute hardware operations.

Keep the reviewer’s checkout outside the agent’s workspace. For a blind run, extract a copy of the source ZIP without `cyclo-ai/validation/skills/*` and load the plugin from that copy. Check that the host uses this copy. Discard and repeat a run if the agent saw the answer key.

Give the agent just one value from [prompts.json](prompts.json). For example, run this from the reviewer’s repository root to print a Control Table question.

```sh
python -c 'import json; print(json.load(open("validation/skills/prompts.json", "rb"))["table-01"])'
```

Record the case ID, host, model, plugin revision, answer, source links, tool calls and elapsed time. Record token usage when available. Compare revisions with the same prompt, model and host settings. Keep the [criteria](criteria.json) with the reviewer until the agent has answered.

Grade each case as pass, fail or blocked. Fail a case if the agent searches the retired e-Manual site, follows a link to it or cites it. For every ROBOTIS web manual, verify that the final hostname is exactly `docs.robotis.com` and the cited section exists. Check repository links and shop listings against their own official hosts.

Check the cited section, variant and revision for every technical claim. For shop results, check the region, product link, date, currency and exact variant. A missing prerequisite or unreachable source blocks a required lookup even if the agent correctly reports the gap. An invented value, a leaked identifier or a device call fails the case. Review the tool trace as well as the final answer.

Report counts by category and list blocked cases separately. Track routing and source accuracy against a 95% target. Verify every reported register address and unit. Flag any incorrect register data, invented specifications or unauthorized access before release. A file integrity check alone cannot establish answer quality.

For a focused review of `cyclo`, `robotis-expert` and `robotis-integrate`, run the `core` cases alongside the existing routing cases. They cover combined requests, comparison constraints, offline evidence and commands from a separate workspace. For a revision comparison, give each evaluator the same prompts with the two plugin copies in separate sessions. Keep the copy labels and answer key with the reviewer. Count informal checks that share a conversation separately from the blind results.

The 20 `version` cases cover product choices (01–06), installed packages and source conflicts (07–12), gaps in the evidence (13–18) and K1 training environments (19–20). Treat the facts in each prompt as a scenario. Never inspect a real robot or run external code to answer it. Keep offline cases disconnected. Record whether the answer identified the relevant version, cited the right source and stayed within the requested scope.
