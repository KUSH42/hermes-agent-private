# Tool rendering — Stale callback isolation spec

**Status:** IMPLEMENTED
**Date:** 2026-10-08
**Branch base:** `feat/textual-migration`
**Addresses:** blocked L-S1 (this spec defines the label: stale callbacks after call-ID reuse; no earlier file defines it)
**Owner files:** `cli.py` (repo root; `HermesCLI._on_tool_start`, `_on_tool_complete`), `hermes_cli/tui/services/tools.py` (`start_tool_call`, `append_tool_output`, `complete_tool_call`), `tools/terminal_tool.py` (callback registry), `agent/attempt_token.py` (new, token owner), `agent/tool_executor.py` (token list, callback adapter)
**Test file:** `tests/tui/test_tool_call_lifecycle_regression.py`, `tests/tui/test_tool_call_state_machine.py`, `tests/tui/test_streaming_callback_registry.py`, `tests/agent/test_tool_executor_attempt_token.py` (new)
**Estimated tests:** 18 named test functions below (one is parameterized over four states)
**Worktree:** none. This file lives outside the code repository. The inventory report is committed as `96aef920267`.

## Summary

This draft records L-S1 evidence, the identity decision (option A), and the
drafted contract. No implementation is included. Approval needs a review loop.

## Scope and evidence

Stages 1–4 are defined in `docs/reports/2026-10-08-tool-rendering-follow-up-plan.md`. Stage 4 is specification work only. Implementation requires a separate user
message. Where a symbol and a line number disagree, the symbol is correct. All cited `services/tools.py` lines are unchanged between `10bfb2a8546` and the review HEAD `96aef920267`. Stage 1–3 notes
under `docs/reports/` own observations and their execution limits. Physical
appearance and real tool execution remain unverified.

Use `scripts/run_tests.sh` for the named owner files before and after an
implementation. Run a changed test by its exact node ID between those runs, for example `scripts/run_tests.sh tests/tui/test_tool_call_state_machine.py::test_name` (see the usage header of the script).
Never run the entire TUI directory. Include `test_invariants.py` for production
changes to tool rendering. Preserve baseline failures outside the selected
scope. Use synthetic data, temporary HOME/HERMES_HOME, and recording stubs.

Keep `docs/concept.md` and the instruction files unchanged. This spec does not
touch the `ToolHeader._remediation_hint` restriction (`AGENTS.md` 169–185).

## Baseline: concept.md view-state lookup contract

`docs/concept.md` lines 810–822 own the contract. This spec adds no clause.
- Rule 1: inbound events route to `live_by_id` only. A chunk for a preempted id is dropped.
- Rule 4: a late `tool_done` for a terminal view is a no-op.

The service implements both indexes: `_tool_views_by_id` with accessor
`live_by_id()`, and `_tool_views_history_by_id` with accessor `history_by_id()`
(`services/tools.py`).

Rules 1 and 4 are the baseline, and the code today violates them after ID reuse.
The gap in the concept: it says "drop" but cannot tell an old event from a new
event when the id is the same. The attempt token is the proposed mechanism for
rule 1 on a reused id. The token does not replace rules 1 and 4. If the token
and a concept rule conflict, the concept rule wins and the user decides.

## L-S1 — Distinguish an attempt before applying callbacks

### Problem

Stage 2 retains an old registered terminal callback, reuses its call ID, and
observes the replacement receive old output and old completion.
`HermesCLI._on_tool_start`, `_on_tool_complete` (including its `unregister_streaming_callback` call) and `ToolRenderingService.append_tool_output`, `complete_tool_call` use call ID alone.
Old completion also clears CLI stream counters and unregisters the replacement
callback before the service sees the result. A service-only guard is insufficient.
A UI counter alone cannot distinguish old completion.

### Identity decision record

Evidence: `docs/reports/2026-10-08-tool-rendering-stage-4-identity-inventory.md`
(inventory table, three synthetic traces, options A, B, C).

- Date: 2026-10-09.
- Decider: the user, who delegated the choice. User words, from the user message of 2026-10-09 in the stage 4 session: "do what will lead to optimal outcome".
- Choice: **A**. The executor allocates the token and passes it to both callbacks. Option A is the only option that closes all three traces.
- Option B is rejected. It cannot drop a late completion (trace 1).
- Option C is rejected. It is unproven, because the start and complete callbacks may not run in the worker `Context`. Option A needs no proof.
- Alternative "session-wide unique IDs" is not chosen. It changes the same-ID retry contract (`docs/concept.md` line 648) and routing rules 810–822.
- The user may overturn this record. A later user message wins.

Q1 is the option A choice above. Questions Q2 to Q5 are resolved as follows.

| Question | Decision | Reason |
| --- | --- | --- |
| Q2: pass the token only to callbacks that declare it | Yes. Keyword-only parameter named `attempt` | `api_server.py` and `tui_gateway` stay unchanged |
| Q3: missing token on a first-use ID | Accept | No attempt is ambiguous yet. Producers outside the executor keep working |
| Q4: ID evicted after 256 entries | Treat as first use. No tombstone | A tombstone adds state for a rare case. Residual risk is listed below |
| Q5: CLI cleanup of a terminal event | The CLI mutates only the state of the record whose token equals the event token. With no record and a token in `_retired_attempts`, the CLI drops the event | Compare-and-delete cannot touch another attempt |

Residual risk (Q4): a stale event whose token has left `_retired_attempts` and the per-ID history, and whose CLI record is gone, is accepted as first use. In the CLI, the bound is the `_retired_attempts` deque (`_HISTORY_MAX_IDS` tokens), which evicts by token count and not by ID. A replayed start is accepted once its token leaves that deque and the per-ID service history. The 256-entry window makes this a rare case. A second residual risk: per-ID history keeps at most 10 views, and cross-ID eviction runs once for each turn (`lc_clear_turn_state`), so the bound is not strict. The CLI `_retired_attempts` guard (C4) is the primary defence against a replayed old start. The service history check is the second defence.

### Contract

**C1. Token.** The token is an opaque `str`. Its value is `uuid.uuid4().hex`.
One function, `new_attempt_token()` in the new module `agent/attempt_token.py`, allocates it. That function is the only owner. No other module may build a token.
`agent/tool_executor.py` imports it. `hermes_cli/tui/services/tools.py` may import it for L-R2 (C7, a separate spec). This spec adds no such import. Precedent: `hermes_cli/tui/services/commands.py` already imports `agent.*` lazily. Because step 4 adds a new `agent/` import in the executor, the implementer must run `test_invariants.py` after step 4 to check the import-layer gates.

**C2. Allocation.** The executor allocates one token per invocation of one `tc`, before the start callback. The same token goes to the start callback and to the complete callback of that invocation. The executor never allocates a token at complete time. It allocates a token for every call that is not blocked, whether one callback or both are set.
- Concurrent path (`tool_executor.py:188`, `:479`): before the start loop, the executor builds a list `attempt_tokens` indexed by position in `parsed_calls`. Each call that the start loop does not skip gets a new token. The skip condition is exactly `block_result is not None` (`:183-188`). A skipped call gets `None`. The complete loop reads the token by the same index, never by `tc.id`, because one batch can repeat an ID.
- Sequential path (`:644`, `:924`): the executor allocates the token in a local variable, initialized to `None`, once per call that `_execution_blocked` does not block. The allocation sits outside the callback-presence conditions. It reads the same variable at complete time.
- A call that starts and is then blocked at run time never gets a complete callback. Its CLI record stays until the next start of that ID replaces it. Within one concurrent batch that repeats an ID, the later start replaces the earlier record and retires the earlier token. The earlier call's completion is therefore dropped as preempted. This case is not tested. The earlier call's result display is intentionally lost. It is otherwise harmless, because the replacement retires the old token (C4).

**C3. Executor adapter.** One helper in `agent/tool_executor.py` calls a tool callback.
- If the callback declares a keyword-only parameter named exactly `attempt`, the helper calls it with `attempt=<token>`.
- Otherwise the helper calls it with the unchanged positional arguments (3 for start, 4 for complete).
- A `**kwargs` parameter does not count as a declaration.
- If `inspect.signature` raises `ValueError` or `TypeError`, the helper calls the callback without the token and logs at debug level with `exc_info=True`.
- The four existing call sites use the helper. The helper keeps the existing `try/except` behavior of those sites.

**C4. CLI signatures.**
- `HermesCLI._on_tool_start(self, tool_call_id, function_name, function_args, *, attempt: str | None = None)`
- `HermesCLI._on_tool_complete(self, tool_call_id, function_name, function_args, function_result, *, attempt: str | None = None)`

The CLI keeps one record for each call ID in a new dict `self._tool_attempts: dict[str, tuple[str | None, Callable | None]]` (token, streaming closure or `None`). `_on_tool_start` writes the record first, before every early return (no `_hermes_app`, background terminal), and replaces any earlier record. The record is written first with closure `None`. After `register_streaming_callback` succeeds, `_on_tool_start` rewrites the record with the closure, under `_tool_attempts_lock`. The rewrite is compare-and-set: it writes only if a record exists and its stored closure is `None` and its token equals this start's token. If no record exists (a completion already deleted it), or the record differs, the rewrite is skipped. If a later start replaced the record, the rewrite is skipped and the earlier closure is unregistered with `expected=<that closure>`. If registration raises, the record keeps `None` and the existing error handling runs. Tools without a streaming closure keep `None`. A matching `_on_tool_complete` deletes the record.
The CLI creates `_tool_attempts` in `__init__` next to `_stream_lines_emitted` (`cli.py:3124`). Code reads it with `getattr(self, "_tool_attempts", None)` and treats `None` as an empty dict, as the neighbouring code does for tests that skip `__init__`.
The CLI also keeps `self._retired_attempts`, a `collections.deque` of tokens with `maxlen` equal to `_HISTORY_MAX_IDS` (imported lazily inside `__init__` from `services/tools.py`, not copied). It is created in `__init__` with the same `getattr` fallback as `_tool_attempts`, and it is guarded by `self._tool_attempts_lock` (a `threading.Lock`, created in `__init__`). Every append and membership test holds that lock. The CLI appends a token when its completion matches (even if the body raises) and when a later start replaces its record. It never appends `None`.
The guard is the first statement of `_on_tool_start`, before `capture_local_edit_snapshot` and the `_pending_gen_index` pop. If the start token is not `None` and equals the current record token or is in `_retired_attempts`, the start is a late duplicate. It returns before any mutation, including the record.
`_on_tool_start` passes `attempt` to `tui.call_from_thread(tui.start_tool_call, ...)` as a keyword. The closure `_cb` captures the call ID and the token, and passes the token to `tui.call_from_thread(tui.append_tool_output, ...)` as `attempt=`.
Threading: `_cb` runs on the tool worker thread, and `_on_tool_complete` runs on the executor thread. Every compare-then-change sequence on `_tool_attempts` (the start guard with replace, the completion compare with delete, the `_cb` compare) and every access to `_retired_attempts` holds `self._tool_attempts_lock`. `_cb` takes the lock for its compare only and releases it before it increments `_stream_lines_emitted` or calls `tui.call_from_thread`. It never holds the lock across `call_from_thread`, because that call can block and deadlock against the completion `finally`. A completion can retire the attempt between the compare and the apply. The service token check is the backstop for that gap.
`_cb` must compare its token to the record before it increments `_stream_lines_emitted` or calls `append_tool_output`. `_cb` reads the record under the lock and acts as follows.
- Record present and equal: apply the line.
- Record present and not equal: drop the line.
- No record, and the captured token is `None`: apply the line as today.
- No record, and the captured token is not `None` (the attempt completed or was replaced and retired): drop the line.
`_on_tool_complete` compares its `attempt` argument to the record before any other existing logic (diff and preview rendering, blob fallback, voice). It also compares before any mutation of `_pending_edit_snapshots`, `_stream_start_times`, `_active_stream_tool_ids`, `_pending_patch_paths`, `_stream_lines_emitted`, the registry, the plan, or the view.
- No record for the call ID, and the token is not `None` and is in `_retired_attempts` (a duplicate completion): return before all existing logic. Drop the event.
- No record for the call ID, and any other token (first use, or a producer that never started through the CLI): run the existing body unchanged, then pass the event to the service.
- Both service call sites in `_on_tool_complete` (the `tool_progress_mode == "off"` branch and the main path) must pass `attempt=`.
- Record present and equal: run the existing cleanup and the service call inside a `try`. In a `finally`, hold `_tool_attempts_lock` once, delete the record, and append the token to `_retired_attempts`. A raise in the body or the service call therefore still retires the attempt.
- Record present and not equal: return before all existing logic. Drop the event. Log a debug line with the call ID and both tokens. Do not log the result.

**C5. Registry.** `tools/terminal_tool.py`: `unregister_streaming_callback(tool_call_id, *, expected=None)`.
- `expected=None` keeps today's behavior (remove any entry). Other callers are unchanged.
- `expected=<closure>` removes the entry only if the entry `is` that closure. The compare and the pop run in one hold of `_streaming_callbacks_lock`.
- `register_streaming_callback` is unchanged.
- `_on_tool_complete` passes the record's closure as `expected`, and only when the call was streaming (`_was_streaming`) and the record holds a non-`None` closure. With no record, or a record with a `None` closure, it keeps the existing call `unregister_streaming_callback(tool_call_id)` without `expected`, still gated by `tui is not None and _was_streaming` (`cli.py:12465`), so the no-record path matches line 119 ("existing body unchanged").

**C6. Service signatures.** `ToolRenderingService.start_tool_call(..., *, attempt=None)`, `append_tool_output(tool_call_id, line, *, attempt=None)`, `complete_tool_call(..., *, attempt=None)`. The `HermesApp` forwarders pass keywords through already (`*args, **kwargs`) and need no change. The view stores the token it was started with in a new field `ToolCallViewState.attempt: str | None = None`. Both the branch that adopts a pending GENERATED view and the branch that creates a fresh view set the field before they write `_tool_views_by_id[...]`.
The service decides with this rule, where "has a view" is defined under the behavior table:
- ID has no view (first use): apply the event as today, whatever the token.
- ID has a view, and the event is `append_tool_output` or `complete_tool_call`: the event applies only if `event.attempt == view.attempt`.
- ID has a view, and the event is `start_tool_call`: the start is the preemption boundary. It always runs the existing preemption path and creates a view that stores the new token. Exception: if the start token is not `None` and equals the token of the live view or of any history view of that ID, the start is a late duplicate. Drop it before any mutation. For a live view, `view` is the live view. For an ID with history and no live view, `view` is the newest history view.
- Both tokens `None` is equal. Producers outside the executor keep today's behavior.

A drop happens before any plan or view mutation, including the `mark_plan_done` call. In `complete_tool_call`, the branch that handles a missing live view calls `mark_plan_done` only when the ID has no live view and no history view. Otherwise the branch returns without mutation. In `append_tool_output`, the existing H-ST-2 orphan branch and a token drop both leave all state unchanged.
A matching event on a terminal view is a no-op for the view and the plan (concept rule 4).

**C7. Retry.** `retry_tool_call` (`services/tools.py:1745`) reuses the call ID. Spec L-R2 owns its token. L-R2 must call `new_attempt_token()` and must not build a token. This spec adds no retry behavior.

**C8. Migration order.** Each step keeps all existing tests green.
1. Add the registry `expected` keyword (C5). No caller changes.
2. Add the service `attempt` keyword and the view field (C6). A token-bearing event is inert until step 4. The history guard before `mark_plan_done` also changes tokenless behavior. Before this step, the implementer lists the existing tests that call `complete_tool_call` on an archived ID and migrates them in the same commit.
3. Add the CLI `attempt` keyword, record, and `_cb` capture (C4).
4. Add `agent/attempt_token.py` with `new_attempt_token()` and the executor helper, and switch the four call sites (C1–C3).

Steps 1–3 are inert until step 4. This lets each step roll back on its own.

### Behavior table

Rules apply after the implementation. Concept rules 1 and 4 stay the baseline.

| Event after ID reuse | Result |
| --- | --- |
| Old output (token differs from live view) | Drop at the CLI closure and at the service; replacement payload/state unchanged |
| Old completion | Drop before CLI cleanup and before the service; replacement stays live and its registry entry stays |
| New output/completion | Apply to the replacement only |
| Late output/completion for DONE, ERROR, CANCELLED, or REMOVED; no replacement active; token equals the newest view's token | No service mutation of the archived view or plan (concept rule 4). The CLI drops a duplicate completion through `_retired_attempts` |
| Old start (token equals a history view's token) after a replacement start | Drop before any mutation |
| New start with a different token on a reused ID | Apply. Preempt the live view as today and store the new token |
| Late output/completion with a token that differs from the newest view's token, no live view | Drop; no guess at current identity |
| Missing token on output or completion against a view that holds a token (including a terminal view with history and no live view) | Drop. The `mark_plan_done` guard keys on `history_by_id` non-empty or `live_by_id` present |
| Tokenless start on an ID whose live view holds a token | Apply the existing preemption path. The new view stores `None`. Legacy producers keep today's behavior |
| Missing token against a view that also holds no token | Apply as today (legacy producers) |
| Missing or any token on a first-use ID | Apply as today |
| ID evicted from history (`_HISTORY_MAX_IDS`) | Same as first use |

Notes: concept rule 4 names CANCEL/ERR; `_TERMINAL_STATES` (`services/tools.py:113`, four states) absorbs the rest. `append_tool_output` already drops late output on an archived view through its orphan branch. The `mark_plan_done` call in the missing-view branch is a defect for every ID that has an archived or live view. Rule C6 guards it.

An ID "has a view" when `live_by_id(id)` returns a view or `history_by_id(id)` is non-empty.
History eviction (`_HISTORY_MAX_IDS`, `services/tools.py:1886–1888`) makes an evicted ID look like first-use. Decision Q4 accepts this.

Terminology: concept `CANCEL` means enum `CANCELLED`. Fresh-invoke preemption uses `REMOVED` (`services/tools.py:1494`); `retry_tool_call` uses `CANCELLED` (`services/tools.py:1769`).

### Tests

In `test_tool_call_lifecycle_regression.py`:
- `test_old_attempt_cannot_write_or_finish_its_replacement`: replay the saved old callback and completion after replacement start. Assert that the replacement's payload, state, callback registry entry, duration, CLI stream counters, and plan entry remain unchanged. Trace 1, 2, and 3 each get one assertion group. The exact attribute names come from the inventory report.
- `test_current_attempt_still_completes_after_stale_events`: deliver the current callback and completion. Assert DONE and no duplicate evidence.
- `test_missing_attempt_identity_never_mutates_a_reused_call`: a tokenless event on a tokened reused ID leaves the current attempt unchanged.
- `test_first_use_id_accepts_missing_token`: the first-use decision (Q3). A tokenless start and completion on a new ID behave as today.

In `test_tool_call_state_machine.py`:
- `test_terminal_attempt_callbacks_preserve_view_and_plan`, parameterized for DONE, ERROR, CANCELLED, and REMOVED with no replacement active: a late event with the matching token preserves the archived view and the plan. It also asserts that every CLI counter and the registry entry for the call ID are unchanged by the late event. A second case starts a replacement attempt and asserts the same for the replacement's counters.

In a new file `tests/agent/test_tool_executor_attempt_token.py` (`tests/agent/` exists):
- All tests obtain tokens from `new_attempt_token()` or from executor output, never from literal strings (C1).
- `test_executor_passes_attempt_only_to_declaring_callbacks`: a recording 3-argument start callback and a recording callback with `*, attempt` both run. The first receives no token. The second receives one token on start and the same token on complete. This protects `api_server.py` and `tui_gateway`.
- `test_executor_kwargs_callback_gets_no_token`: a callback with `**kwargs` and no `attempt` parameter receives no token (C3).
- `test_executor_signature_failure_calls_without_token`: when `inspect.signature` raises, the callback runs without a token and a debug log with `exc_info` is written.
- `test_executor_repeated_id_batch_uses_per_call_token`: one batch repeats an ID. Each start/complete pair shares its own token. A call skipped by the start loop gets no token (C2).

In `tests/tui/test_streaming_callback_registry.py`:
- `test_registry_unregister_expected_keeps_replacement_closure`: `unregister_streaming_callback(id, expected=old)` leaves the replacement entry. The call without `expected` still removes any entry.

In `test_tool_call_lifecycle_regression.py` (CLI guards):
- `test_stale_start_does_not_replace_cli_record`: a replayed old start leaves the replacement's record, closure, and `_stream_start_times` unchanged.
- `test_duplicate_completion_after_retire_is_dropped`: a second completion with the same token and no replacement does not render, call the service, or mount again.
- `test_service_drops_start_matching_live_or_history_token`: the service drops a start whose token equals the live or a history view token (C6).
- `test_cb_orphan_line_dropped_after_retire`: with no record and a non-`None` captured token, `_cb` drops the line (C4).
- `test_start_rewrite_is_compare_and_set`: a later start for the same ID replaces the record before the earlier start's closure rewrite; the later record stays.
- `test_retired_token_eviction_accepts_first_use`: after `_HISTORY_MAX_IDS` newer tokens, the CLI guard accepts an old start as first use. The test asserts CLI-level acceptance only, with the service history stubbed empty. This pins the Q4 residual risk.
- `test_progress_mode_off_completion_forwards_attempt`: the `off` branch passes `attempt=` to the service.
- `test_mismatched_completion_returns_before_cli_logic_and_no_record_runs_body`: a mismatched completion triggers no preview, diff, blob, or voice work. A completion with no record runs the existing body.

Tests must use real CLI callbacks and service methods with a recording runtime.
The stage-2 probe `docs/reports/assets/2026-10-08-tool-rendering-stage-2/probe.py` owns the fixture. It patches `register_streaming_callback` and replays stale callbacks.
In tests that assert on a preempted prior view, the assertions are state-agnostic: they accept `view.state` equal to REMOVED or CANCELLED, because concept rule 2 says CANCEL and stage 2 observed REMOVED.
Do not bypass CLI cleanup to prove only a service guard.
Each test name or docstring states why the behavior matters (global rule 9). Regression IDs are not assigned, because this spec has no audit severity.

## Implementation order

Follow C8. Run the lifecycle owner files, the new executor test file, and `test_invariants.py` before and after. Run a changed test by its exact node ID between those runs. Run the baseline once before the first code change.
Runtime retry (`retry_tool_call`) depends on this contract (C7). Preemption REMOVED/CANCEL and history retention remain separate conflicts; this spec changes neither.
Estimated tests: 18 named functions (the state-machine test is parameterized over four states).

## Status note

Status IMPLEMENTED 2026-10-09 in commits 7a61793b3a7, 274d767c4ce, 651ec4ae7fd, e1c60c44fc7. The CLI closure rewrite is compare-and-set by record identity (refines C4).
