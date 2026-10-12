# Stage 4 identity inventory (stale tool events)

Date: 2026-10-09
Spec: `~/.hermes/2026-10-08-tool-rendering-lifecycle-stale-events-spec.md` (L-S1)
Scope: read-only trace. No code changed.

## Inventory

| producer/caller | current signature | identity source | compatibility constraint |
|---|---|---|---|
| `agent/tool_executor.py:188` (concurrent path) and `:644` (sequential path) call `agent.tool_start_callback` | `(tc.id, name, args)`, positional | `tc.id` from the model response. The runtime allocates no per-attempt value. | Callback arity is 3. Every consumer below must accept any new argument. |
| `agent/tool_executor.py:479` and `:924` call `agent.tool_complete_callback` | `(tc.id, name, args, function_result)`, positional | Same `tc.id`. | Arity is 4. Same constraint. |
| `agent/tool_executor.py:221` (`_run_tool`) | sets `_current_tool_call_id` ContextVar in the worker `Context` | `tool_call.id` | The worker `Context` is a throwaway copy. The start and complete callbacks at `:188` and `:479` are called outside `_run_tool`. Whether they share a thread or `Context` with the worker: unresolved. |
| `cli.py:12360` `HermesCLI._on_tool_start` | `(tool_call_id, function_name, function_args)` | the `tc.id` argument | Writes `_pending_edit_snapshots`, `_stream_start_times`, `_active_stream_tool_ids`, `_pending_patch_paths`, all keyed by call ID alone. |
| `cli.py:12421` `_cb` streaming closure | `(line, _tid=tool_call_id)` | closure captures the call ID only | Increments `_stream_lines_emitted[_tid]` and calls `tui.append_tool_output(_tid, line)`. An old closure and a new closure for one ID are indistinguishable. |
| `cli.py:12437` `_on_tool_complete` | `(tool_call_id, function_name, function_args, function_result)` | the `tc.id` argument | Pops snapshots and counters by call ID. Calls `unregister_streaming_callback(tool_call_id)` at `:12469`. Calls `tui.complete_tool_call` at `:12567` and `:12808`. |
| `tools/terminal_tool.py:272–289` registry | `register_streaming_callback(tool_call_id, cb)`; `unregister_streaming_callback(tool_call_id)` | call ID only | `register` replaces any earlier entry (documented as "idempotent on retry"). `unregister` removes whatever entry exists, with no check of ownership. |
| `tools/terminal_tool.py:292` `get_streaming_callback_for` | `(tool_call_id \| None)` | reads `_current_tool_call_id`, then the registry | The reader finds the replacement closure after reuse. This is correct for output of the new attempt only. |
| `hermes_cli/tui/app.py:2093–2100` wrappers | `*args, **kwargs` forwarding | call ID | Pass-through. They accept a new argument without change. |
| `services/tools.py:1483` `start_tool_call` | `(tool_call_id, tool_name, args, gen_index=None)` | call ID. The `existing` view is archived as REMOVED at `:1490`. | The service creates the only attempt boundary today. |
| `services/tools.py:1290` `append_tool_output` | `(tool_call_id, line)` | call ID | No attempt check. |
| `services/tools.py:1593` `complete_tool_call` | `(tool_call_id, tool_name, args, raw_result, *, is_error, summary, diff_lines=None)` | call ID | The missing-view branch updates the plan at `:1609–1613`. |
| `services/tools.py:1745` `retry_tool_call` | `(tool_call_id)` | reuses the prior call ID at `:1777` | Creates a deliberate same-ID attempt. Its token owner: unresolved (retry spec, L-R2). |
| `services/tools.py:1886` history eviction | `_HISTORY_MAX_IDS = 256` | insertion order | An evicted ID looks like first use. |
| `gateway/platforms/api_server.py:1162/1188` and `:2226/2234` | `_on_tool_start(id, name, args)`, `_on_tool_complete(id, name, args, result)` | `tc.id` | Same executor callbacks, same arity. A new positional argument breaks them. |
| `tui_gateway/server.py:1508/1530` | `(sid, id, name, args[, result])` | `tc.id` | Out of scope per project rule (Textual only). Listed because it shares the executor signature. |

## Findings

1. No component owns an attempt token today. Owner: unresolved.
2. The only per-attempt object that exists is the closure `_cb` created in `_on_tool_start`. It does not carry a token.
3. The executor is the only place that knows one invocation from the next. It calls start and complete for the same `tc` object.
4. Two consumers outside the Textual path (`api_server.py`, `tui_gateway`) share the callback arity. This limits a signature change.

## Synthetic traces (one per propagation boundary)

Setup for all traces: attempt A1 and attempt A2 use call ID `t1`. A2 starts while A1 still runs.

**Boundary 1: executor to callbacks.**
1. Executor calls `start(t1)` for A1, then `start(t1)` for A2. The service archives the A1 view.
2. A1 finishes late. Executor calls `complete(t1, ...)` with A1's result.
3. Today, `_on_tool_complete` cannot tell A1 from A2. It unregisters A2's closure and pops A2's counters.
4. With a token on both callbacks, `_on_tool_complete` sees token A1 against the current token A2 and drops the event.

**Boundary 2: streaming closure to service.**
1. A1's closure fires `append_tool_output(t1, line)` after A2 started.
2. Today, the service appends the line to the A2 view.
3. With the token captured in `_cb`, the service sees the pair `(t1, A1)` against the live pair `(t1, A2)` and drops the line.

**Boundary 3: registry ownership.**
1. A1's `_on_tool_complete` calls `unregister_streaming_callback(t1)`.
2. Today, this removes A2's closure. A2 output stops reaching the view.
3. With a compare-and-delete on the closure object, A1's call finds A2's closure and leaves it.

## Identity choices the inventory supports

| Choice | Fixes boundary | Does not fix | Cost |
|---|---|---|---|
| **A. Executor allocates the token and passes it to both callbacks.** | 1, 2, 3 | Nothing in the traces. | Changes the callback arity. `api_server.py` and `tui_gateway` must accept the new argument, or the executor must pass it only to callbacks that declare it. |
| **B. CLI allocates the token in `_on_tool_start` and captures it in `_cb`. Registry unregister compares the closure.** | 2, 3 | Boundary 1. `_on_tool_complete` receives no token, so late A1 completion cannot be told from A2 completion. | No signature change outside the CLI. Leaves the service completion path unguarded. |
| **C. Token in a ContextVar next to `_current_tool_call_id`.** | None proven | Not applicable | Unresolved. The callbacks at `:188` and `:479` may not run in the worker `Context`. A test must prove thread and `Context` identity first. |

Recommendation: choose A with a signature-aware adapter. It is the only choice that closes all three traces. Choice B is a safe first step if the user rejects a callback signature change.

## Open questions for the user

1. Approve choice A, B, or A-then-B for the identity owner.
2. If A: may the executor pass the token only to callbacks that declare it (keyword-only `attempt`)?
3. Missing token on a first-use ID (spec L-S1 blocked item): accept or drop?
4. Evicted ID after 256 entries: treat as first use, or keep a token tombstone?
5. CLI cleanup for a late terminal event with a valid token: may it clean that attempt's own counters and registry entry?
