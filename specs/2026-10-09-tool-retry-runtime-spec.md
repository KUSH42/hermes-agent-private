# Tool rendering — L-R2 per-tool runtime retry Spec

**Status:** IMPLEMENTED
**Date:** 2026-10-09
**Branch base:** `feat/textual-migration`
**Addresses:** L-R2 from `2026-10-08-tool-rendering-lifecycle-retry-spec.md`
**Test files:** LR2-1 tests in `tests/agent/test_agent_retry_tool.py` (new file); LR2-2 and LR2-3 tests in `tests/tui/test_tool_retry_runtime.py` (new file)
**Estimated tests:** 16

---

## Summary

Pressing `r` on a failed tool panel re-runs that one tool with its original name and args. The run happens on the agent, only while the agent is idle. The result shows in a new attempt panel appended at the end of the current output. The result does not enter the model conversation (Option A in the L-R1 spec, section on the retry runtime decision, `2026-10-08-tool-rendering-lifecycle-retry-spec.md`, adopted under the user's delegation on 2026-10-09). The failed attempt keeps its ERROR state and evidence. This spec makes no edit to `docs/concept.md`.

Decisions (user delegated, 2026-10-09):
1. Keep the ten-attempt history limit (the literal `10` in the per-ID cap check `if len(hist) > 10: del hist[0]` and the constant `_HISTORY_MAX_IDS`, both in `services/tools.py`).
2. Keep ERROR absorbing. Do not change it to CANCEL.
3. Do not claim the append-only clause (`docs/concept.md:813`) is satisfied. Report it as drift.
4. An attempt evicted from history is not retryable. Two caps evict: ten attempts for each ID, and 256 IDs overall (`_HISTORY_MAX_IDS` in `services/tools.py`).
5. One retry in flight for each tool call (all attempts of one `tool_call_id` share one guard).

Runtime map: see "L-R2 runtime map" in the L-R1 spec. Reads for this spec confirmed that the agent callbacks accept `attempt=` (`_invoke_tool_callback` in `agent/tool_executor.py`), and the TUI reaches the agent through `app.cli.agent` (`app.py` stores `self.cli = cli` at line 473; `cli.agent` is the agent attribute of that `HermesCLI` object).

---

## LR2-1 — Agent API `AIAgent.retry_tool` (thin forwarder, no busy state)

### Problem (before this change)

No per-tool entry exists. Tools run only inside a turn (`_run_tool` in `agent/tool_executor.py`).

### Fix

Scope: the retry is TUI-only. Only the Textual app starts a retry, on the agent instance that the TUI's CLI owns. Gateway, ACP, API-server and cron callers use their own agent instances and are not touched. This spec adds no busy flag, lock, or exception type to the agent core and does not edit `run_conversation`. The TUI narrows, but does not guarantee, idleness: LR2-2 steps 2 and 4 and the `cli.py` wait gate delay a turn until a retry ends, except in the accepted races of LR2-2 step 4. `retry_tool` does not read `_interrupt_requested`.

Add `AIAgent.retry_tool(function_name, function_args, tool_call_id, attempt, task_id, approval_callback=None, sudo_password_callback=None) -> str` in `run_agent.py` as a forwarder. Put the logic in `agent/agent_runtime_helpers.py` as `retry_tool(agent, ...)`, next to `invoke_tool`.

Steps, in order:
1. Open one `try`/`finally` block that covers steps 2 to 6. An exception in step 2 or 3 fires no start and no complete callback. It propagates out of `retry_tool` after the `finally` cleanup, and the TUI step 7a handles it as any other escaped exception.
2. On the current (worker) thread, call `set_approval_callback(approval_callback)` and `set_sudo_password_callback(sudo_password_callback)` from `tools.terminal_tool`. The caller captures both values before the worker starts, because the callbacks are thread-local and a new thread has none. Clear both in `finally`.
3. Set `terminal_tool._current_tool_call_id` to `tool_call_id` with `set` and keep the token. Reset it with `reset(token)` in `finally`. `_run_tool` (`agent/tool_executor.py:248`) calls `set` and keeps no token. The retry uses the token so it does not leak into the worker thread's later work. The streaming-callback lookup and approval attribution depend on it.
4. Call `_invoke_tool_callback(agent.tool_start_callback, tool_call_id, name, args, attempt=attempt)` if the callback is set. This is the only start event. It reaches the CLI `_on_tool_start`, which takes the edit snapshot for write tools and registers the streaming callback.
5. Call `invoke_tool(agent, name, args, task_id, tool_call_id, messages=None, pre_tool_block_checked=False)`. Never call `handle_function_call` directly. The retry does not repeat the per-turn guardrail check that `_run_tool` does. A retry is one explicit user action, and the guardrail counts repeats inside a turn.
6. Call `_invoke_tool_callback(agent.tool_complete_callback, tool_call_id, name, args, result, attempt=attempt)` from `agent/tool_executor.py` if the callback is set. The helper passes `attempt` only if `_declares_attempt` says the callback declares it.
7. Return the result string. Do not append to any `messages` list. Do not write to session history.

If step 4 raises, log it with `exc_info=True`, skip steps 5 and 6, and re-raise after the `finally` cleanup, the same as a step 2 or 3 failure. A write tool must not run without its edit snapshot, and a complete event without a start record is not tolerated by the CLI handler (`_on_tool_complete` runs the body when no attempt record exists). If step 5 raises, convert the exception to the JSON string `{"error": "Error executing tool '<name>': <exc>"}` (use `json.dumps`), log it with `exc_info=True`, and still run step 6 and the `finally` cleanup. The string must be JSON, because the CLI `_on_tool_complete` marks ERROR only for JSON with `error` or `success: false`. A plain string would end the attempt in DONE. A blocked pre-tool hook returns a JSON `{"error": ...}` string from `invoke_tool`. The complete callback receives that string as `result`. The TUI decides error state from the result text, as it does for a normal turn.

### Behavior table

| Condition | Result |
|---|---|
| Agent idle (narrowed by the TUI; see the two accepted races in LR2-2 step 4), tool succeeds | one start callback, result string, one complete callback, both with `attempt` |
| Agent idle, tool raises | one start callback, JSON `{"error": "Error executing tool ..."}` string, one complete callback |
| Pre-tool hook blocks | one start callback, JSON `{"error": ...}` string, one complete callback |
| Start callback raises | tool does not run, no complete callback, exception reaches TUI step 7a (untested by decision) |
| Complete callback raises | exception propagates out of `retry_tool` without a log there, after the `finally` cleanup; the TUI handles it by step 7a |
| Step 2 or 3 raises | no callbacks, exception reaches TUI step 7a |
| Agent-level tool (`todo`, `memory`) | runs through the `invoke_tool` agent-level branch, not the registry |

### Tests (4)

- `test_retry_tool_does_not_touch_messages` — a retry must not change model-visible history
- `test_retry_tool_uses_invoke_tool_for_agent_level_tools` — `todo` retry must hit the agent store
- `test_retry_tool_fires_callbacks_with_attempt_token` — stale-event guards need the token on both events, start before complete
- `test_retry_tool_exception_reports_failure_and_clears_callbacks` — a crash must not leak thread-local approval callbacks or the tool-call ContextVar

---

## LR2-2 — TUI route `retry_tool_call`

### Problem (before this change)

`retry_tool_call` (`services/tools.py`) reads only the live map, so archived ERROR views are not found. It archives the live view as CANCELLED, starts a UI view, and never calls the agent. `action_retry` (`tool_panel/_actions.py`) also stops before the route: it flashes "per-tool retry unavailable" when `live_by_id(_tid)` is `None`, and an archived ERROR view is never live.

### Fix

Change `action_retry`: remove the `live_by_id` gate. Pass the bound view: `retry_tool_call(_tid, view=_view)`. Keep the `initiate_retry` fallback for panels with no `_view_state` or no `tool_call_id`.

Rewrite `retry_tool_call(tool_call_id, view)` in `services/tools.py`. `view` is the panel's bound `ToolCallViewState`. The retry targets that view, not the newest one.
1. If `view.tool_name is None`, or `view` is not in `history_by_id(tool_call_id)` (test by identity: `any(v is view for v in ...)`) or its state is not ERROR, flash "per-tool retry unavailable" and return. (The `tool_name` guard mirrors the existing code in `retry_tool_call`.) An evicted attempt is not in history and takes this branch.
   - Per-ID cap: all attempts of one ID, including retries, share the ten-entry cap. The cap is enforced on every insert. The eleventh attempt evicts the oldest.
   - ID cap: the 256-ID cap removes all attempts of the oldest ID. It runs at turn end, so a test fills 257 IDs and calls `svc.lc_clear_turn_state()`.
   - Order: eviction follows the insertion order of the first history entry for each ID (the history-cap loop in `services/tools.py`), not true LRU.
   - Flash call: every "flash" in this section, except the `retry failed` flash in the remaining `except` block of `action_retry` (which stays on `_flash_header`), goes through one new helper, `ToolRenderingService._retry_flash(tool_call_id, text, tone="error")`. It calls `self.app.feedback.flash(f"tool-retry::{tool_call_id}", text, duration=1.2, tone=tone, priority=NORMAL)` (`NORMAL` from `hermes_cli.tui.services.feedback`), the same duration and priority as `ToolPanel._flash_header` in `tool_panel/_actions.py`. The helper catches `Exception` (as `_flash_header` does) but, unlike `_flash_header`, logs it with `logger.debug(..., exc_info=True)`, because the feedback service may be absent or shutting down. `action_retry` does not call this helper. For a panel with no `_view_state` or no tool-call ID it keeps calling `initiate_retry()` and shows no flash, the same as today (`action_retry` in `tool_panel/_actions.py`).
   The panel keeps showing its `r` hint; the flash is the only feedback.
2. If `app.agent_running` or `app.cli._agent_running`, flash "Cannot retry while agent is running" and return.
3. Read `agent = app.cli.agent`. `app.cli` is always set in the production app; a test app with `cli=None` is out of scope. If it is `None`, flash "agent unavailable" and return.
4. If `tool_call_id` is in `self._retry_inflight`, flash "retry already running" and return. Declare `self._retry_inflight: set[str]` in `ToolRenderingService.__init__`. Add the ID on the event loop before any other work in this step. Steps 5 and 6, up to and including the `run_worker` call, run on the event loop inside one `try`/`except Exception`. If it raises, the `except` block calls `logger.exception`, flashes `Retry failed: <exc>`, and runs `_cleanup_retry(tool_call_id, attempt)` (step 8) directly, because the worker `finally` never runs. A retry is not interruptible: `app.agent_running` stays false, so the interrupt key has no effect on it. This is a decision, not a gap. While `_retry_inflight` is non-empty, the `process_loop` gate, through which every interactive turn start passes, waits up to 30 s (see accepted races 1 and 2 below). Add one chokepoint, `HermesApp.can_start_turn() -> bool`, that returns false while `_svc_tools._retry_inflight` is non-empty.
   - Turn-start paths, checked by grep on 2026-10-09:
     - (a) The interactive chat loop in `cli.py` is the mandatory gate (`self._agent_running = True` in `process_loop`; the loop then calls `chat()`, whose `self.agent.run_conversation` call is at `cli.py:14357`). Every item reaches this loop through `_pending_input`: typed input, slash commands (including the ones that run with `task_id=self.session_id`), and internally queued items (goal continuation, follow-ups, `/retry`, synthetic input). So the one gate covers all of them.
     - (b) `cli.py:17791` is the one-shot non-interactive mode. It has no TUI and no retry, so it needs no gate.
     - (c) `bg_agent` and `btw_agent` (`cli.py:10488`, `10625`) use separate agents and need no gate.
     - A composer-side gate is not part of this spec.
   - Wait gate: the gate is a wait, not a drop. Insert the wait immediately after the `if not user_input: continue` check in `process_loop` and before the `_detect_file_drop(user_input)` call. This point is before the slash-command branch (`_looks_like_slash_command` then `self.process_command(...)`) and before the user echo block (`echo_user_message`). If `_tui_app` is set and `_tui_app.is_running` is true, call `wait_for_retry_clear(app, timeout=30.0, poll=0.1, should_exit=lambda: self._should_exit)` on the CLI thread (the signature is defined in the Tests section below). It returns `True` when no retry is in flight, and `False` on timeout or shutdown. It polls `app.can_start_turn()` until it is true or 30 s pass. It also returns at once if `_tui_app.is_running` becomes false or the CLI `_should_exit` flag is true. The CLI thread reads `can_start_turn()`, which tests `not _retry_inflight`; the read is GIL-safe.
   - Wait flash: on the first poll that finds a retry in flight, the CLI thread takes `ids = list(app._svc_tools._retry_inflight)`. If `ids` is empty, it skips the flash. The flash is attempted once, even if `ids` is empty on that poll. Otherwise it calls `safe_call_from_thread(_tui_app, _tui_app._svc_tools._retry_flash, ids[0], "Retry running, wait", tone="info")` once. It never calls the feedback API directly.
   - Wait scope: no command bypasses the wait, including `/quit` and every slash command; a command typed during a retry waits up to 30 s. If `_tui_app.is_running` is false (shutdown), skip the wait. The wait keeps queue order and loses no item. The slash-command branch, the user echo and the `_handle_tui_command` intercept all come after the wait, so no orphan echo exists.
   - Accepted race 1 (timeout): if 30 s pass, stop waiting and continue. A tool that runs longer than 30 s then overlaps the next turn.
   - Accepted race 2: the CLI thread passes the wait gate, then the user presses `r` before the CLI thread sets `_agent_running`; step 2 sees `_agent_running` false and the retry starts. Step 2 reads `app.cli._agent_running` to narrow this window, but the window remains.
   - Effect of races 1 and 2: a turn and the retry run on the agent together. The retry writes no `messages` and no session history, so the shared state is the tool callbacks, the thread-local approval callbacks, the agent-level tool state (`todo`, `memory`), and the task-scoped terminal and browser environment. Both races are stated decisions, not gaps.
5. `attempt = new_attempt_token()` from `agent/attempt_token.py`. Record `self._pending_retry[attempt] = view`. `_pending_retry` is a plain dict on the event loop. Declare `self._pending_retry: dict[str, ToolCallViewState]` in `__init__`. When `start_tool_call` creates a view whose `attempt` is a key of this dict, it pops the entry, sets `retry_of` to the stored view, and sets `retry_count = stored.retry_count + 1`. `start_tool_call` does not archive or change the stored view. `start_tool_call` has two edit sites. Site 1, before the `_pop_pending_gen_for` call: compute `is_retry = attempt is not None and attempt in self._pending_retry`. If true, skip `_pop_pending_gen_for`, so a retry never adopts a pending GENERATED view. Site 2, right after `view.attempt = attempt`, where the gen-view and fresh-view branches have met: if `is_retry`, pop the entry and set `retry_of` and `retry_count`. The route does not call `start_tool_call` itself. The retry panel gets no user overrides: `_copy_user_overrides` copies from `existing`, which is `None` for a retry. This is a decision. `retry_count` is `stored.retry_count + 1`, so retries of sibling attempts can share a count; this is accepted. The new panel mounts through the normal start path, at the end of the current output.
6. On the event loop, capture `approval_callback = app.cli._approval_callback` and `sudo_password_callback = app.cli._sudo_password_callback`. Run `agent.retry_tool(view.tool_name, dict(view.args), tool_call_id, attempt, task_id=app.cli.session_id, approval_callback=approval_callback, sudo_password_callback=sudo_password_callback)` in a thread worker started by calling `app.run_worker(fn, thread=True)` inline. Read `app.cli.session_id` on the event loop, in the same step as the two callbacks, never inside the worker thread, because `session_id` is reassigned in several places. Do not import or copy `_thread_worker` from `sessions.py`. `@work` does not run on a plain service object. Wrap the body in `try`/`except Exception`. The `except` block calls `logger.exception` (the module logger in `services/tools.py`) and then runs the step 7a hop. The `finally` block is step 8. A retry never has a live `existing` view for its ID: `_retry_inflight` and the history ERROR check exclude it. A late event that breaks this invariant is a bug, not a handled case. The agent fires the start and complete callbacks. They reach the existing `start_tool_call` and `complete_tool_call` paths, which the attempt token guards.
7. Check the outcome on the event loop. The worker never reads `_tool_views_by_id` or the history on its own thread. Define `new_view` as the result of `_retry_view_for(tool_call_id, attempt) -> (view | None, is_live)`, that is the view for `tool_call_id` with `attempt == attempt`, found in `live_by_id(tool_call_id)` first and then in `history_by_id(tool_call_id)`. A terminal view leaves the live map (`_terminalize_tool_view` pops it), so a completed retry is found in history only.
   - 7a. (Event-loop method `_retry_failed(tool_call_id, attempt, view, exc_text)`.) On any exception caught by the step 6 `except` block, hop to the event loop and flash `Retry failed: <exc>`. Then, only if `new_view` is in the live map (so not terminal), call `complete_tool_call(tool_call_id, view.tool_name, view.args, failure_text, is_error=True, summary=None, attempt=attempt)`. If `new_view` is in history, the agent already fired the complete callback and this call is skipped. Here `failure_text = json.dumps({"error": "Error executing tool '<name>': <exc>"})`, the same format as LR2-1. The prior ERROR evidence stays unchanged. If `new_view` is `None` in both maps, only the flash runs.
   - 7b. (Event-loop method `_retry_returned(tool_call_id, attempt)`.) After `agent.retry_tool` returns normally, hop to the event loop and look up `new_view`. If it is `None` in both maps (the start callback returned without creating a view, for example when the CLI stale-event guard drops a late duplicate start, or when no start callback is set; a start callback that raises always takes the 7a path), flash `Retry failed to start`; no panel appears. A found view, live or in history, means success and no flash. The 7b hop runs inside the same `try` as `agent.retry_tool`. If the hop itself raises after a successful retry, the 7a path runs and flashes `Retry failed: <exc>`. This is accepted: the hop only schedules a closure, and a failure there means the app is shutting down.
   - Fallback leak: 7a bypasses the CLI attempt records (`_tool_attempts`, `_active_stream_tool_ids`, the streaming callback). Accepted leak: the next `_on_tool_start` for the ID replaces them.
8. In the worker `finally` block, call `safe_call_from_thread` (`hermes_cli/tui/services/_thread_utils.py`) once with one closure, `_cleanup_retry(tool_call_id, attempt)`. The closure runs `_retry_inflight.discard(tool_call_id)` and `_pending_retry.pop(attempt, None)` on the event loop. `start_tool_call` may already have popped the entry. `call_from_thread` blocks until each hop finishes, so the cleanup hop runs after the step 7a and 7b hops. `safe_call_from_thread` already handles app shutdown, and the sets die with the app.

### Behavior table

| Condition | Result |
|---|---|
| ERROR archived, agent idle | new attempt panel, one agent call |
| `r` pressed twice fast | one agent call, second press flashes "retry already running" |
| Agent running | flash "Cannot retry while agent is running", no new panel |
| Bound attempt evicted (10 newer attempts for the ID, retries count; or 256 newer IDs) | flash "per-tool retry unavailable", no new panel, even if a newer ERROR exists |
| Attempt 1 and attempt 2 both ERROR, `r` on attempt 1 | new attempt has `retry_of` = attempt 1 |
| Tool raises after start | new attempt shows ERROR (agent fires complete), prior evidence unchanged |
| Exception before start (steps 2 to 4 of LR2-1) | flash; no new panel, or an ERROR panel if the start callback created a view before it raised (step 7a); prior evidence unchanged |
| `app.cli.agent` is `None` | flash "agent unavailable", no new panel |
| `r` on attempt 1 while attempt 2 retry runs | flash "retry already running", no new panel |
| User submits chat input while a retry runs | flash "Retry running, wait"; the turn starts after the retry ends or after 30 s |

### Tests (10)

- `test_failed_tool_retry_dispatches_once_and_preserves_evidence` — the retry must run the tool once with original args and keep the first failure visible
- `test_retry_double_press_dispatches_once` — a double press must not run a tool with side effects twice
- `test_retry_while_agent_running_is_refused` — a retry must not race a live turn
- `test_retry_dispatch_failure_keeps_prior_error` — a refused or failed retry must not erase the original evidence; covers step 7a (fallback `complete_tool_call` when the new view is live, skip when it is in history)
- `test_retry_evicted_attempt_unavailable` — behavior after eviction is a stated decision; cover both caps (ten attempts for one ID, 256 IDs after a turn ends)
- `test_retry_missing_agent_and_start_failure_flash_and_clean_up` — `agent is None` and an exception before any start event must flash, create no panel, and leave `_retry_inflight` and `_pending_retry` empty. It also covers the 7b "Retry failed to start" flash by calling `_retry_returned` directly. The LR2-1 row "start callback raises, tool does not run" has no test
- `test_retry_token_failure_clears_inflight` — a failed token must not leave the call ID in flight, or later retries flash "retry already running"
- `test_turn_start_waits_while_retry_inflight` — a turn must not start beside a retry that shares the agent; covers `can_start_turn`, the "Retry running, wait" flash, the 30 s timeout, and the wait logic of the `cli.py` loop gate (extract the wait into a helper `wait_for_retry_clear(app, timeout, poll, should_exit=None)`, where `should_exit` is an optional `Callable[[], bool]` that makes the wait return at once when true (`cli.py` passes `lambda: self._should_exit`), defined in `hermes_cli/tui/services/tools.py` and imported by `cli.py`, so a test can call it)
- `test_retry_start_does_not_adopt_pending_gen_view` — a retry must not take over a pending GENERATED view of the same tool name
- `test_action_retry_routes_archived_error_view` — the `r` key must reach the route for an archived ERROR view with no live-map entry

---

## LR2-3 — Regression and gate pins

### Fix

- Rewrite the existing tests that pin the old behavior. They are rewrites, not new tests, and are not part of the 16. State the reason in each docstring. The list:
  - `tests/tui/test_aud3_tb_fixes.py`, all 6 tests in class `TestHTbRetry` (`test_aud3_tb_fixes.py:81` onward): it expects CANCELLED archive of a live ERROR view, and its `fake_start` has no `attempt` parameter.
  - The L-R1 tests that pin the `live_by_id` gate: `tests/tui/test_tool_call_lifecycle_regression.py::test_error_retry_routes_view_to_runtime_or_falls_back_to_turn_retry` (renamed from `test_error_retry_without_runtime_dispatch_flashes_unavailable`; the test asserts a route to `retry_tool_call` with `view=`), `tests/tui/test_tool_panel.py::test_action_retry_flashes_unavailable_for_archived_error_panel` (now named `test_action_retry_routes_archived_error_view`; it is one of the 10 rewritten tests and is a different test from the new test of the same name in `tests/tui/test_tool_retry_runtime.py`, which is one of the 16 new tests; the two live in separate files, so the counts do not overlap), and `tests/tui/test_feedback_contract.py::TestFC4OtherActions::test_retry_unavailable_flashes_error_for_archived_error_panel`.
  - `tests/tui/test_tool_call_lifecycle_regression.py::test_error_retry_targets_its_tool_instead_of_the_turn`: it asserts `retry_tool_call.assert_called_once_with("tc-1")`; the new `view=` kwarg changes the call. Find each with `grep -rn "per-tool retry unavailable\|retry_tool_call" tests/tui/`.
- Add `test_regression_l_r2_retry_does_not_mutate_prior_error` to `test_tool_retry_runtime.py`: the prior view stays ERROR after retry.
- Add `test_retry_new_attempt_carries_retry_of_and_count` to the same file: the new view has `retry_of` = bound view and `retry_count` + 1.
- Run the gates in `tests/tui/test_invariants.py` and `ruff check --select=F841,F821,F811 hermes_cli/tui/`.

### Tests (2)

- `test_regression_l_r2_retry_does_not_mutate_prior_error`
- `test_retry_new_attempt_carries_retry_of_and_count`

---

## Implementation order

1. LR2-1 first — the TUI route needs the agent API.
2. LR2-2 second — depends on LR2-1.
3. LR2-3 last — migrates old tests after the contract is final.

## Open items

- Drift report: `docs/concept.md:813` (append-only) conflicts with the ten-attempt limit. No change here.
- `docs/concept.md:648` wording says CANCEL. This spec keeps ERROR. Any doc edit needs explicit user approval.
- Accepted difference: the interactive CLI passes `task_id=self.session_id` (`cli.py:14361`), and a retry uses `app.cli.session_id`, so they match (`cli.py` reassigns `self.session_id` at several sites (for example 5149, 7151 and 8426), so the retry reads the current value). Other entry points that pass `task_id=None` get `uuid4()` per turn, and a retry may use a different task-scoped terminal or browser environment for them. Report it if a tool depends on it.
- Split check: 2 subsystems (agent, TUI), 16 new tests (under the ~35 limit) plus 10 rewritten tests (6 in the `TestHTbRetry` class and the 4 named L-R1 tests). Below the split thresholds.
