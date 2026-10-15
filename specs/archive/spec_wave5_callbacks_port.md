# agent — Wave 5 Callback Wiring Port Spec

**Status:** APPROVED
**Date:** 2026-05-20
**Branch base:** `feat/textual-migration`
**Addresses:** WIRE-CB-DELTA, WIRE-CB-BATCH, WIRE-CB-USAGE
**Test file:** `tests/agent/test_wave5_callbacks_port.py`
**Estimated tests:** 18

---

## Summary

The Wave 5 origin/main merge extracted monolithic `run_agent.py` into `agent/*` submodules (`conversation_loop`, `tool_executor`, `chat_completion_helpers`). During extraction, three TUI streaming callbacks lost their firing sites: `tool_gen_args_delta_callback`, `tool_batch_callback`, `usage_callback`. All three kwargs are still accepted by `AIAgent.__init__` (verified `run_agent.py:428,430,431`) and forwarded to `agent.agent_init.init_agent`, where they are stored on `self`. They are passed in by `cli.py:5099-5101`. Currently zero firing sites exist anywhere under `agent/*` (`grep` confirms only definitions/storage, never invocation).

This spec re-installs the three firing sites in the correct extracted modules and pins their payload shapes. Also fixes a latent signature bug: 3 existing `_fire_tool_gen_started(name)` call sites in `chat_completion_helpers.py` pass a single arg but the method signature is `(idx, tool_name)`.

---

## WIRE-CB-DELTA — Re-fire tool_gen_args_delta_callback in streaming arg accumulator

### Problem

`agent/chat_completion_helpers.py` accumulates streaming tool-call argument deltas at lines 1457-1469 inside `_call_chat_completions._collect_chunks`:

```python
# chat_completion_helpers.py:1468-1469
if tc_delta.function.arguments:
    entry["function"]["arguments"] += tc_delta.function.arguments
```

`_fire_tool_gen_started` is invoked at lines 1232, 1482, 1621 — but `_fire_tool_gen_args_delta` is invoked **nowhere**. The TUI's per-tool delta routing is dead.

Additionally, the three `_fire_tool_gen_started(name)` sites pass one positional arg but the method signature at `run_agent.py:3139` is `_fire_tool_gen_started(self, idx: int, tool_name: str)`. Python binds `name → idx` and raises on the missing `tool_name`. Existing test `test_gen_started_signature_has_idx` confirms the (idx, name) contract.

### Fix

**1.** In `agent/chat_completion_helpers.py` `_call_chat_completions` (after line 1469, inside the `if tc_delta.function.arguments:` block):

```python
if tc_delta.function.arguments:
    entry["function"]["arguments"] += tc_delta.function.arguments
    # WIRE-CB-DELTA — emit token-level arg deltas for TUI streaming routing.
    name = entry["function"]["name"]
    if name:
        agent._fire_tool_gen_args_delta(
            idx, name,
            tc_delta.function.arguments,
            entry["function"]["arguments"],
        )
```

**2.** Fix `_fire_tool_gen_started` call sites at `chat_completion_helpers.py:1232, 1482, 1621` to pass `(idx, name)`. Bedrock and Anthropic paths do not currently track slot index; for those paths use slot index 0 (single-call) at site 1232 and a `tool_use_idx` counter incremented per `content_block_start` for site 1621. Site 1482 already has `idx` in scope.

**3.** For Anthropic streaming (`_call_anthropic`, line 1623 `content_block_delta` → `input_json_delta`), fire `_fire_tool_gen_args_delta` too. Currently Anthropic accumulates `tool_use` input via the SDK and does not surface deltas in this branch — accumulate locally via `partial_json` if `delta_type == "input_json_delta"`. If Anthropic deltas are out of scope for v1, mark with `# WIRE-CB-DELTA-ANTHROPIC: deferred` and emit only on chat-completions path.

### Tests (6)

- `test_args_delta_fires_per_chunk` — feed 3 fake `tc_delta.function.arguments` chunks; assert `tool_gen_args_delta_callback` called 3× with monotonic `accumulated`.
- `test_args_delta_idx_pairs_with_started` — assert `(idx, name)` of `_fire_tool_gen_started` matches `(idx, name)` of all subsequent `_fire_tool_gen_args_delta`.
- `test_args_delta_skipped_when_name_unknown` — first delta arrives without name; no callback fires.
- `test_args_delta_callback_none_no_throw` — `tool_gen_args_delta_callback=None`; chunk loop runs without raising.
- `test_args_delta_callback_exception_swallowed` — raising callback does not abort the chunk loop or corrupt `tool_calls_acc`.
- `test_gen_started_call_sites_pass_idx_and_name` — patch `_fire_tool_gen_started`; assert all 3 invocations at chat_completion_helpers.py:1232/1482/1621 receive 2 positional args.

---

## WIRE-CB-BATCH — Re-fire tool_batch_callback at parallel batch start

### Problem

`agent/tool_executor.py:execute_tool_calls_concurrent` (line 65) and `execute_tool_calls_sequential` (line 468) fire `agent.tool_progress_callback` and `agent.tool_start_callback` per-tool (concurrent: lines 161-164, 171-175). Neither calls `agent.tool_batch_callback` to announce the full batch.

`cli.py:11810` defines `_on_tool_batch(batch: list[tuple[str, str, dict]])` expecting `(tool_call_id, function_name, function_args)` triples. The TUI uses this to populate the plan panel before per-tool starts fire. Currently the plan panel never receives a batch announce.

### Fix

In `agent/tool_executor.py:execute_tool_calls_concurrent`, after `parsed_calls` is built and before the per-tool `tool_progress_callback` loop at line 158, add:

```python
# tool_executor.py — insert before line 158
if agent.tool_batch_callback:
    try:
        batch = [
            (tc.id, name, args)
            for tc, name, args, _block, _blocked in parsed_calls
            if _block is None  # skip plugin/guardrail-blocked tools
        ]
        if batch:
            agent.tool_batch_callback(batch)
    except Exception as cb_err:
        logging.debug(f"tool_batch_callback error: {cb_err}")
```

For `execute_tool_calls_sequential` (line 468): the sequential path processes one tool at a time and has no "batch" notion in the old code. Either (a) emit a 1-element batch at the top of the function before the loop, or (b) document that sequential is single-tool and skip. Decision: emit a single-element batch at the top of `execute_tool_calls_sequential` (before line 470) for parity, so the TUI sees a uniform batch announce regardless of path.

```python
# tool_executor.py:469 — insert at top of execute_tool_calls_sequential
if agent.tool_batch_callback and assistant_message.tool_calls:
    try:
        batch = []
        for tc in assistant_message.tool_calls:
            try:
                args = json.loads(tc.function.arguments) or {}
                if not isinstance(args, dict):
                    args = {}
            except json.JSONDecodeError:
                args = {}
            batch.append((tc.id, tc.function.name, args))
        if batch:
            agent.tool_batch_callback(batch)
    except Exception as cb_err:
        logging.debug(f"tool_batch_callback error: {cb_err}")
```

### Behavior table

| Path | Batch size | tool_batch_callback fires | Per-tool start_callback still fires |
|------|-----------|---------------------------|-------------------------------------|
| concurrent, 3 tools, 0 blocked | 3 | yes, once with 3 triples | yes, 3× |
| concurrent, 3 tools, 1 plugin-blocked | 2 | yes, once with 2 triples | yes, 2× (blocked tool skipped earlier) |
| concurrent, 3 tools, all blocked | 0 | no | no |
| sequential, 1 tool | 1 | yes, once with 1 triple | yes, 1× |
| sequential, interrupted before start | 0 | no (early return) | no |
| any path, callback is None | n/a | no | yes |

### Tests (7)

- `test_concurrent_fires_batch_once` — 3-tool message, assert callback called 1× with 3 triples.
- `test_concurrent_batch_excludes_blocked` — 3-tool with 1 plugin-blocked, assert batch has 2 entries.
- `test_concurrent_batch_payload_shape` — assert each triple is `(tc.id: str, name: str, args: dict)`.
- `test_sequential_fires_batch_once` — single-tool message, assert callback called 1× with 1 triple.
- `test_sequential_batch_skipped_on_interrupt` — set `_interrupt_requested=True`, assert callback not called.
- `test_batch_callback_none_no_throw` — `tool_batch_callback=None`, concurrent + sequential both run without raising.
- `test_batch_callback_exception_swallowed` — raising callback does not abort execution; subsequent per-tool starts still fire.

---

## WIRE-CB-USAGE — Re-fire usage_callback after each API call usage resolves

### Problem

`agent/conversation_loop.py:run_conversation` resolves token usage at lines 1531-1577. `cost_result` is computed at line 1579. After accumulating per-call totals into `session_*` fields, the function never invokes `agent.usage_callback`. `cli.py:11825` defines `_on_usage(prompt_tokens, completion_tokens, cost_usd)` — the TUI's per-turn token/cost surface never updates.

### Fix

In `agent/conversation_loop.py:run_conversation` after `cost_result` is computed and `agent.session_cost_status` / `agent.session_cost_source` are set (after line 1589), insert:

```python
# conversation_loop.py — insert after line 1589
if agent.usage_callback:
    try:
        agent.usage_callback(
            prompt_tokens,
            completion_tokens,
            float(cost_result.amount_usd) if cost_result.amount_usd is not None else 0.0,
        )
    except Exception as cb_err:
        logger.debug(f"usage_callback error: {cb_err}")
```

Placement rationale: must be inside the `if hasattr(response, 'usage') and response.usage:` block (started at line 1531) so `prompt_tokens` / `completion_tokens` are defined, and after `cost_result` (line 1579) so the cost is real (not the fallback 0.0). The callback fires **once per resolved API call**.

### Behavior table

| Condition | Callback fires | Payload |
|-----------|---------------|---------|
| usage object present, cost resolved | yes | `(prompt, completion, cost_usd)` floats/ints |
| usage object present, cost unknown (amount_usd is None) | yes | `(prompt, completion, 0.0)` |
| `response.usage` is None or absent | no | n/a |
| `usage_callback` is None | no | n/a |
| callback raises | no propagation | logged at debug |

### Tests (5)

- `test_usage_fires_once_per_api_call` — mock 2-iteration conversation, assert callback called 2×.
- `test_usage_payload_shape` — assert positional args are `(int, int, float)` and match `canonical_usage` values.
- `test_usage_cost_unknown_becomes_zero` — `cost_result.amount_usd=None`, assert payload cost is `0.0` (not `None`).
- `test_usage_skipped_when_response_has_no_usage` — `response.usage=None`, assert callback not called.
- `test_usage_callback_none_no_throw` + `test_usage_callback_exception_swallowed` (single parametrised test).

---

## How the AIAgent instance reaches each helper

| Module | Function | Reached via |
|--------|----------|-------------|
| `agent/chat_completion_helpers.py` | `_call_chat_completions` (nested in `interruptible_streaming_api_call`) | `agent` parameter passed to `interruptible_streaming_api_call(agent, api_kwargs, ...)` — closure-captures `agent` |
| `agent/tool_executor.py` | `execute_tool_calls_concurrent` / `_sequential` | first positional parameter `agent` |
| `agent/conversation_loop.py` | `run_conversation` | first positional parameter `agent` |

No signature changes required — every helper already has `agent` in scope. The fix is purely "add the missing invocations".

---

## Implementation order

1. **WIRE-CB-DELTA** first — also fixes the latent `_fire_tool_gen_started(name)` arity bug at 3 sites. Without this fix, any test that drives streaming with a registered `tool_gen_callback` already crashes; this surface must be sound before adding delta tests.
2. **WIRE-CB-BATCH** second — independent of (1), but the batch announce semantics should be pinned before any per-tool start callback work.
3. **WIRE-CB-USAGE** last — fully independent, easy to add and verify at the end.

---

## Test file layout

```python
# tests/agent/test_wave5_callbacks_port.py

class TestWireCbDelta:        # 6 tests
class TestWireCbBatch:        # 7 tests
class TestWireCbUsage:        # 5 tests
# Total: 18 tests
```

All tests use `AIAgent.__new__(AIAgent)` + targeted attribute injection (matching the pattern in `tests/agent/test_tool_gen_args_delta.py`) or direct invocation of the extracted module functions with a `SimpleNamespace`-shaped agent stub. No live network, no full conversation_loop runs — tests for `run_conversation` and `_call_chat_completions` use `MagicMock` for the HTTP client and synthetic chunk iterators.

---

## Review responses (pass 1)

### WIRE-CB-STORAGE — Forward and store the three new kwargs (HIGH-1, must land FIRST)

**Problem (verified).** `run_agent.py:428,430,431` accept `tool_gen_args_delta_callback`, `tool_batch_callback`, `usage_callback` as `AIAgent.__init__` kwargs. The forwarder to `init_agent` at `run_agent.py:461-...` forwards only `tool_gen_callback` (line 499). `agent/agent_init.py:327-338` stores `tool_gen_callback` onto `agent` (line 338) but has zero assignments for the other three. Result: `agent.tool_batch_callback` and `agent.usage_callback` raise `AttributeError`; `getattr(agent, "tool_gen_args_delta_callback", None)` returns `None` forever. Every callback this spec wires is either a silent no-op or a crash.

**Fix.**

1. In `run_agent.py:461-...` forwarder, add the three kwargs adjacent to `tool_gen_callback=tool_gen_callback` at line 499:

   ```python
   tool_gen_callback=tool_gen_callback,
   tool_gen_args_delta_callback=tool_gen_args_delta_callback,
   tool_batch_callback=tool_batch_callback,
   usage_callback=usage_callback,
   status_callback=status_callback,
   ```

2. In `agent/agent_init.py`, extend `init_agent` signature to accept the three kwargs (defaults `None`).

3. In `agent/agent_init.py` adjacent to line 338 (`agent.tool_gen_callback = tool_gen_callback`), add:

   ```python
   agent.tool_gen_callback = tool_gen_callback
   agent.tool_gen_args_delta_callback = tool_gen_args_delta_callback
   agent.tool_batch_callback = tool_batch_callback
   agent.usage_callback = usage_callback
   ```

**Tests (2).**
- `test_storage_kwargs_round_trip` — instantiate `AIAgent` with three sentinel callables; assert `agent.tool_gen_args_delta_callback is sentinel_d`, `agent.tool_batch_callback is sentinel_b`, `agent.usage_callback is sentinel_u`.
- `test_storage_defaults_to_none` — instantiate `AIAgent` without passing them; assert each attribute is `None` (not `AttributeError`).

### HIGH-2 — Arity fix lands in commit 1, before any delta wiring

`_fire_tool_gen_started(self, idx: int, tool_name: str)` is invoked at `chat_completion_helpers.py:1232, 1482, 1621` with one positional arg (`name`). Python binds `name → idx` and raises `TypeError: missing 1 required positional argument: 'tool_name'` **at the call site**, outside the method's internal try/except. This propagates up the chunk loop and aborts streaming the moment any caller registers a `tool_gen_callback`. Once WIRE-CB-STORAGE lands and the TUI's `tool_gen_callback` is reachable, the first streaming tool call crashes.

**Updated Implementation order (binding):**

1. **Commit 1 — Arity fix only.** Update `chat_completion_helpers.py:1232/1482/1621` to pass `(idx, name)`. Site 1482 already has `idx` in scope. Sites 1232 (Bedrock) and 1621 (Anthropic) need slot indices — see MED-1 below for Bedrock. Anthropic site 1621 uses the existing `index` from `content_block_start` event.
2. **Commit 2 — WIRE-CB-STORAGE** (HIGH-1).
3. **Commit 3 — WIRE-CB-DELTA.**
4. **Commit 4 — WIRE-CB-BATCH.**
5. **Commit 5 — WIRE-CB-USAGE.**

Arity fix is its own commit so the regression test `test_gen_started_call_sites_pass_idx_and_name` pins the contract before any downstream wiring changes the surface.

### MED-1 — Bedrock multi-tool slot collision

`chat_completion_helpers.py:1232` (Bedrock `on_tool_start`) may be invoked more than once per turn for multi-tool responses. A hardcoded `idx=0` collides every tool call onto slot 0, breaking per-slot delta routing. Fix: thread a closure-scoped counter at the top of the Bedrock streaming branch:

```python
_bedrock_tool_idx = [0]
# ...inside on_tool_start callback at line 1232:
idx = _bedrock_tool_idx[0]
_bedrock_tool_idx[0] += 1
agent._fire_tool_gen_started(idx, name)
```

Test: `test_bedrock_multi_tool_assigns_distinct_idx` — drive 3 `on_tool_start` invocations, assert `_fire_tool_gen_started` receives `idx=0,1,2`.

### MED-2 — Thread-marshalling contract (spec note, not enforced by tests)

`usage_callback` and `tool_batch_callback` (and `tool_gen_args_delta_callback`) fire from the agent's worker thread (HTTP streaming thread or conversation loop thread). TUI handlers at `cli.py:11810` `_on_tool_batch` and `cli.py:11825` `_on_usage` MUST marshal to the Textual event loop via `app.call_from_thread(...)` before touching reactive state, plan panel, or any DOM. The agent does not marshal on the caller's behalf.

Tests do not assert thread identity (test stubs are single-threaded); contract is documented in this spec and enforced in `cli.py` review.

### MED-3 — Guardrail-blocked tools parity in batch filter

The WIRE-CB-BATCH concurrent-path filter excludes `_block is not None` entries (plugin/guardrail-blocked). Add an explicit test row and case:

- `test_concurrent_batch_excludes_guardrail_blocked` — 3-tool message with 1 guardrail-blocked (non-None `_block` from guardrail subsystem); assert batch has 2 entries, blocked tool's `tc.id` absent.

Behavior-table row to add to WIRE-CB-BATCH: `concurrent, 3 tools, 1 guardrail-blocked | 2 | yes, once with 2 triples | yes, 2×`.

### MED-4 — Usage fires once per successful response, not per retry

`agent/conversation_loop.py` may retry an API call (rate-limit, transient 5xx) before `response.usage` resolves. The usage callback must fire exactly once per successful API response, not per attempt.

- `test_usage_not_fired_on_retried_failure` — mock 2 failed attempts (no `response.usage` reachable) followed by 1 success; assert `usage_callback` called exactly 1×, with the successful response's usage.

### LOW-1 — Tighten swallowed-exception logging

Per CLAUDE.md exception discipline, swallow sites in this spec must use `_log.warning(..., exc_info=True)` (not `_log.debug`). Update the snippets:

- WIRE-CB-BATCH concurrent + sequential: replace `logging.debug(f"tool_batch_callback error: {cb_err}")` with `logger.warning("tool_batch_callback raised; ignoring", exc_info=True)`.
- WIRE-CB-USAGE: replace `logger.debug(...)` with `logger.warning("usage_callback raised; ignoring", exc_info=True)`.
- WIRE-CB-DELTA delta-fire site: same treatment.

Each module must have a module-level `_log = logging.getLogger(__name__)` (or `logger = ...` per local convention) — verify before edit.

### LOW-4 — Anthropic delta deferral tracking ID

Mark Anthropic `input_json_delta` deferral as `WIRE-CB-DELTA-ANTHROPIC` (issue ID for follow-up tracking). Out of scope for this spec. Source comment in code:

```python
# WIRE-CB-DELTA-ANTHROPIC: deferred — Anthropic input_json_delta routing
# not wired in v1. See spec_wave5_callbacks_port.md LOW-4.
```

### LOW-2 / LOW-3 / LOW-5

No action.

### Estimated test count update

Original: 18. After review: 18 + 2 (storage) + 1 (bedrock multi-idx) + 1 (guardrail-blocked) + 1 (retried failure) = **23 tests**.
