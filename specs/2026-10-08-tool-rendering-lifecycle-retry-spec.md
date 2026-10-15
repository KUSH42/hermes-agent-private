# Tool rendering — Per-tool retry and retained evidence spec

**Status:** IMPLEMENTED (L-R1 only; L-R2 blocked)
**Date:** 2026-10-08
**Branch base:** `feat/textual-migration`
**Addresses:** L-R1; blocked L-R2
**Test file:** `tests/tui/test_tool_call_lifecycle_regression.py`
**Estimated tests:** 6 test functions; 10 scoped cases; runtime acceptance deferred

## Summary

Per-tool retry and retained evidence closes the bounded issue below. Deferred work has explicit blockers.
This spec covers L-R1 only. L-R2 is a deferred blocker and needs a separate spec. The user approved L-R1 on 2026-10-09, including the interim removal of turn retry. Approval of this spec does not approve L-R2.

## Scope and evidence

Stage 4 is specification work only. Implementation requires a separate user
message. Source references use repository HEAD `e1c60c44fc7`. Cite function names; line numbers are hints. Stage 1–3 notes
under `docs/reports/` own observations and their execution limits. Physical
appearance and real tool execution remain unverified.

Use `scripts/run_tests.sh` for the owner files listed in "Implementation order and approval blockers" (including `test_invariants.py`) before and after an
implementation. Run a changed test by its exact node ID between those runs.
Never run the entire TUI directory. Preserve baseline failures outside the selected
scope. Use synthetic data, temporary HOME/HERMES_HOME, and recording stubs.

The current renderer uses `build_widget`; the `render` reference in
`docs/concept.md` is stale. Keep the concept and instruction files unchanged. The remediation
restriction remains active despite the historical Spec C status header.

## L-R1 — Bind an error panel to its own view

### Problem

Stage 2 records `panel_bound_id=None`. `action_retry` in `tool_panel/_actions.py` uses
session retry when `_view_state` is absent. `open_tool_generation` and
`start_tool_call` in `services/tools.py` obtain panel references without assigning the view.

### Fix proposal

Add `ToolRenderingService._associate_tool_panel(view, panel=None)` as the
single association operation for `ToolPanel` instances, including `ChildPanel`.
Preserve existing `SubAgentPanel` behavior: if the helper or explicit argument
is not a ToolPanel, return before touching `view.panel`, `_view_state`,
`_plan_tool_call_id`, the axis watcher, layout, or footer. Existing `view.panel`
assignments (for example from `_tool_panel` at view creation) stay unchanged.
`SubAgentPanel` is a plain `Widget`, not a ToolPanel. `_associate_tool_panel` resolves a missing `panel` through
`_panel_for_block(view.block)`. Extend `_panel_for_block` to preserve its
`_tool_panel` fast path, then walk mounted ancestors. The walk stops at the first `ToolPanel`
ancestor and returns `None` if it reaches a `SubAgentPanel` first. The walk uses
`isinstance(parent, ToolPanel)` (import `ToolPanel` and `SubAgentPanel` lazily inside `_panel_for_block`, to avoid a circular import), which also matches `ChildPanel`; today's name
check misses it. `_panel_for_block` has no production callers today, so
`_associate_tool_panel` becomes its only production caller.
`test_feedback_contract.py` binds the real method, so run it after the change.
In `test_generated_write_and_code_bind_their_own_mounted_panel`, the execute_code case mounts its block under a `ChildPanel` ancestor (the write_file case uses a plain `ToolPanel`); both assert the same reciprocal binding. This adds no case. Generated blocks sit inside BodyPane, not directly
inside ToolPanel.
Migrate `test_panel_for_block_traverses_parent_chain` in `tests/tui/test_tool_call_lifecycle_regression.py`: replace its `MagicMock` with `__name__ = "ToolPanel"` by a real `ToolPanel` parent, because `isinstance` rejects the mock. Add a `ChildPanel` parent variant to that test; it is outside the 10 scoped cases. Import the actual ToolPanel type locally for the check.

In `open_tool_generation` and both branches of `start_tool_call`, write the
new private attribute `block._tool_call_view_state = view` for the concrete
newly created or adopted view. Read it with `getattr(block, '_tool_call_view_state', None)`. Write it only when that value is `None` or
already equals the new view. Otherwise skip the write and log a warning. These
writes satisfy the writer requirement of `test_getattr_literal_name_has_writer_baseline`;
run `test_invariants.py` to confirm. Call the association
operation immediately after view creation/args wiring. If no mounted panel
exists, leave the block reference for `ToolPanel.on_mount`: after compose,
read that reference and call `_associate_tool_panel(view, panel=self)`.
This callback must not resolve the latest view by call ID. A missing block or
missing panel is an association no-op. If `block` is `None`, skip both the
attribute write and the association; no repeating timer is introduced.

Association rejects a panel already bound to a different view, logs a warning,
and changes neither binding. It applies the same rule when `view.panel` is
non-None and is not `panel`. Otherwise set `view.panel = panel` and
`panel._view_state = view`. The helper reuses the existing `_plan_tool_call_id` and `set_tool_args` writes
in `services/tools.py` (idempotent) and does not replace them. Call
`panel.set_tool_args(dict(view.args))` so
late/generated association receives the adopted arguments. Set
`_plan_tool_call_id` when the view has a call ID.
For every caller, `_associate_tool_panel` runs these steps in order, after the
bind and arg writes above: (1) `panel._attach_axis_watcher(view)` (idempotent);
(2) `panel._replay_pending_layout(view)` (drains only queued axis writes);
(3) `panel._sync_footer_streaming(view)` (defined below), when the footer exists.
Call-site placement: in the `start_tool_call` adoption branch, call association
immediately before `_set_view_state(view, STARTED)`, after `_wire_args` and the
`_tool_views_by_id` write. The later state change then also reaches the footer
through the axis watcher. If association occurs before compose,
`ToolPanel.on_mount` repeats association after its footer exists. Do not
publish a synthetic state event or copy the state predicate into another
independent rule: add `ToolPanel._sync_footer_streaming(view)` in `_core.py`. It sets the footer
`_is_streaming` to true only when `view.state` is STARTED or STREAMING (false
for GENERATED), then calls `_refresh_visibility`. Step (3) calls it, and
`_on_view_axis_change` is changed to call it instead of its inline predicate.
The panel owns this footer rule. `test_adoption_before_mount_keeps_the_same_view_binding`
also asserts that an axis change routes through `_sync_footer_streaming`.
Do not replay CSS mutations. Repeating association of the same pair is safe.
The panel's existing `_lookup_view_state` is unchanged and applies only while `_view_state` is `None`; it must not override a concrete binding. `ToolPanel.on_mount` first checks `self._view_state`. If it is set,
`on_mount` re-calls association with that view and does not read the block
attribute. Otherwise it reads `block._tool_call_view_state` once. A later write to that attribute does not
rebind a panel that already has `_view_state`.

Interim behaviour change: today `r` on an unbound error panel calls
`initiate_retry()` and retries the session turn. After L-R1 the panel is bound.
`retry_tool_call` is unchanged. It returns `None` and logs a warning (no live view) or a debug message (terminal view), so it cannot signal failure. Therefore `action_retry`
must call `self.app._svc_tools.live_by_id(_tid)` first, inside the existing
`try` block that flashes "retry failed". If that returns `None`,
`action_retry` calls `self._flash_header("per-tool retry unavailable", tone="error")`
and returns without calling `retry_tool_call`. If it returns a view, the existing
`retry_tool_call` path runs. Completed ERROR views leave the live map, so for an
error panel this branch is reachable only through a stub; the flash is the real
behaviour until L-R2. The `initiate_retry()` fallback stays for a panel with no
`_view_state`, or whose view has no `tool_call_id`. For an error panel:
with a call ID and no live view, `r` flashes "per-tool retry unavailable"; with a
live view, `r` calls `retry_tool_call`; with no `_view_state` or no call ID, `r`
calls `initiate_retry`. The
change removes the turn retry for failed tools until L-R2 lands and needs user
approval. In the same commit, migrate these tests that assume the old routing:
`tests/tui/test_tool_panel.py` (`test_action_retry_calls_initiate_retry`; migrate
it to assert `_flash_header('per-tool retry unavailable', tone='error')` on the
bound archived path),
and `tests/tui/test_feedback_contract.py` (`TestFC4OtherActions.test_retry_success_flashes_confirmation`;
it asserts a "retrying" flash that `action_retry` never emits). Migrate it to
assert `_flash_header('per-tool retry unavailable', tone='error')` on a bound
archived panel, and add no other expectation. Fixture for both migrated tests: a mounted panel with `_view_state` set to a view that has a `tool_call_id`, with `live_by_id` stubbed to return `None`. In `test_tool_panel.py` the migrated test replaces the `initiate_retry` assertion; the `initiate_retry` fallback stays covered by the third case of `test_error_retry_without_runtime_dispatch_flashes_unavailable`. `test_aud3_tb_fixes.py` calls `retry_tool_call` directly and
needs no change.

The approval-preview spec depends on this L-R1 operation; implement it once.
A service route reached by an error key is not proof of runtime retry.

### Behavior table

Association follows instances, not the latest call-ID lookup.

| Path | Expected |
| --- | --- |
| Direct start | Mounted panel and created view reference each other |
| Generated adoption | Adopted view references its mounted parent panel |
| Reused ID | Prior panel remains bound to prior instance |
| Archived error panel, `r` pressed | Per-tool service route; no session-turn fallback. `live_by_id` returns `None`, so `action_retry` flashes "per-tool retry unavailable" (interim until L-R2). `initiate_retry()` runs only when the panel has no `_view_state` or the view has no call ID |

### Tests (6 functions; 10 cases)

All tests are in `tests/tui/test_tool_call_lifecycle_regression.py`.

`test_error_retry_targets_its_tool_instead_of_the_turn` (1 case): replay real
callbacks, complete ERROR, assert the panel references the exact failed view,
then stub `live_by_id` to return that view (completed ERROR views leave the live
map, so the real archived path is covered by the next test). Press r, record
the service request with its call ID, and assert no session retry. Current routing carries only call ID; instance-
specific dispatch is deferred to L-R2. Stub per-tool retry; do not claim execution.
`test_error_retry_without_runtime_dispatch_flashes_unavailable` (3 cases): complete ERROR,
archive the view, press r; assert `_flash_header` receives "per-tool retry
unavailable" with `tone="error"`, `retry_tool_call` is not called, and
`initiate_retry` is not called. A second case uses a bound view with no call ID,
and a third case uses a panel with no `_view_state`; both assert
`initiate_retry` runs once.
`test_reused_id_keeps_prior_panel_bound_to_retained_evidence` (1 case): start a second
attempt and assert distinct views/panels and unchanged original body.

`test_generated_write_and_code_bind_their_own_mounted_panel` (2 cases),
parameterized for write_file and execute_code, asserts reciprocal association, one axis
watcher, drained pending layout decisions, resulting density/reason, and panel/
header args matching the adopted view. Assert direct STARTED footer state is
streaming before the first output line.
`test_adoption_before_mount_keeps_the_same_view_binding` (1 case): assert an axis change routes through `_sync_footer_streaming`; open generation,
adopt before mount completes, then mount; assert the original concrete view
is bound, panel/header args match the adopted view, footer streaming is True
before first output, and a reused ID cannot redirect deferred association.
`test_agent_panel_start_and_adoption_keep_their_existing_panel_api` (2 cases):
exercise direct and adopted agent-tool starts in one function; assert start/adoption succeeds
and no ToolPanel watcher, layout, or footer method runs on SubAgentPanel.

## L-R2 — Runtime retry is blocked pending policy and dispatch design

### Problem and missing evidence

`retry_tool_call` in `services/tools.py` looks up only a live view although errors are
archived. Its surviving branch starts a UI view without a runtime dispatch.
The concept requires real runtime retry. No observed runtime route implements
that operation; the Stage 2 runtime recorder receives zero requests.

### Proposed decision, not an implementation fix

Recommend retrying the explicitly bound ERROR attempt using original tool/args,
preserving its ERROR state and evidence, and mounting a new attempt below it.
Do not mutate absorbing ERROR to CANCEL. Disable concurrent retries for that
attempt until dispatch settles. Keep the current history limit unchanged until
a retention decision is approved; do not claim append-only history acceptance.

User decisions must name retained-history policy, ERROR preservation versus
the CANCEL wording at `docs/concept.md:648`, the append-only `history_by_id` clause at `docs/concept.md:813`, and whether archived attempts remain retryable
after ten newer attempts. A separate bounded integration investigation must
identify the agent/runtime entry point, cancellation ownership, permission
checks, result delivery, busy-session gating, and dispatch failure reporting.
Do not substitute `handle_function_call` directly without that contract.

### Deferred acceptance

`test_failed_tool_retry_dispatches_once_and_preserves_evidence` must eventually
observe exactly one runtime request with original args, a new attempt token from `new_attempt_token()` (`agent/attempt_token.py`, the only token source; implemented by the stale-events spec),
retry_of and incremented count, unchanged original evidence, and guarded double
presses. Dispatch rejection must leave evidence intact and report the failure.
These are proposed acceptance checks, not implementable scope in this spec.

### L-R2 runtime map (read-only investigation, 2026-10-09)

Facts from code reads. No code changed.

| Topic | Finding | Source |
|---|---|---|
| Entry point | Tools run only inside a turn: `run_conversation` → `execute_tool_calls_{concurrent,sequential}` → `_run_tool` → `AIAgent._invoke_tool` → `invoke_tool` → registry dispatch (`handle_function_call`). No public per-tool entry exists. | `run_agent.py:3945`, `agent/tool_executor.py:239`, `agent/agent_runtime_helpers.py:1508` |
| Result delivery | The executor appends a `role: "tool"` message keyed to the model's `tool_call.id` in the turn's `messages` list. A retry outside a turn has no `messages` list and no model consumer. | `agent/tool_executor.py:593` |
| Cancellation | `AIAgent.interrupt()` cancels the whole turn and fans out to worker thread IDs. No per-tool cancel exists. | `run_agent.py:1677` |
| Permission checks | Approval and sudo callbacks are thread-local. `_run_tool` copies them into each worker. A new caller must set them or the prompt falls back to `input()` (see #13617 comment in `tool_executor.py`). The pre-tool hook runs in `invoke_tool` unless `pre_tool_block_checked` is true. | `agent/tool_executor.py:233-275` |
| Busy gating | `app.agent_running` is the only gate. `initiate_retry` already refuses while it is true. | `services/commands.py:2042` |
| Failure reporting | `_run_tool` converts exceptions to an `Error executing tool ...` string. Hook blocks return a JSON `{"error": ...}` string. Both flow through `_detect_tool_failure`. | `agent/tool_executor.py:~290` |
| TUI side | `retry_tool_call` reads only `_tool_views_by_id` (live map). It never calls the agent. | `services/tools.py:1815` |

Conclusion: real retry needs a new agent-side API, for example `AIAgent.retry_tool(name, args, tool_call_id, attempt)`. That API must (1) refuse while a turn runs, (2) install the approval and sudo callbacks, (3) call `invoke_tool` with `pre_tool_block_checked=False`, (4) emit start and complete events with the new attempt token, and (5) return the failure string to the TUI. It must not call `handle_function_call` directly, because that skips agent-level tools (`todo`, `memory`, `session_search`).

Open design question for the L-R2 spec: an out-of-turn result never reaches the model conversation. Option A (recommended): the retry is TUI-visible only and idle-only, and the result is not injected into history. Option B: inject a synthetic user note with the result. Option B changes model-visible state and needs explicit user approval.

### L-R2 decisions (adopted defaults, user delegated on 2026-10-09)

1. Retained history: keep the current ten-attempt limit. No retention change.
2. ERROR versus CANCEL: keep ERROR absorbing. Do not edit `docs/concept.md`. A CANCEL change needs explicit user approval.
3. Append-only clause (`docs/concept.md:813`): do not claim acceptance. Report the conflict with the ten-attempt limit as drift.
4. Archived retry: an attempt evicted from history is not retryable. Retry binds to the explicit ERROR attempt and its original tool and args.
5. Concurrency: one retry in flight for each attempt. A second press flashes a hint.

## Implementation order and approval blockers

Review the association proposal first. L-R1 alone must not be presented as
completed retry. L-R2 policy and runtime design need a separate spec. The stale-events dependency is satisfied: that spec is IMPLEMENTED. L-R1 does not edit `retry_tool_call`. L-R2 must pass the new token as the `attempt` argument of `start_tool_call`; today the retried view gets `attempt=None`.
For baseline and verification run `scripts/run_tests.sh` with
`tests/tui/test_tool_call_lifecycle_regression.py`,
`tests/tui/test_tool_call_state_machine.py`, `tests/tui/test_tool_panel.py`,
`tests/tui/test_density_resolver.py`, `tests/tui/test_feedback_contract.py`, and
`tests/tui/test_invariants.py`.
Run `test_error_retry_targets_its_tool_instead_of_the_turn` separately between
those passes. No suite rerun is needed for specification work. Retry retention, terminal meaning, and dispatch design
remain L-R2 blockers. After the review loop reaches zero issues, the status
changes to APPROVED only when the user approves L-R1.

## Review record

Current loop:

Pass 1: 1 HIGH, 7 MEDIUM, 4 LOW. All accepted and fixed.
Pass 2: 3 HIGH, 6 MEDIUM, 3 LOW. All accepted and fixed (retry mechanism,
approval path, token scope, test inventory, call path, migrated tests, call-ID
fallback, concept cite, panel resolver, on_mount rule, record, range).

Pass 3: 1 HIGH, 4 MEDIUM, 2 LOW. All accepted and fixed.
Pass 4: 0 HIGH, 4 MEDIUM, 3 LOW. All accepted and fixed.
Pass 5: 0 HIGH, 3 MEDIUM, 2 LOW. All accepted and fixed. The 5-pass limit is
reached.
Pass 6 (fresh reviewer): 0 HIGH, 5 MEDIUM, 4 LOW. All accepted and fixed
(`_panel_for_block` test migration, unreachable live branch, FC4 end state,
case counts, association step order, ChildPanel case, `_lookup_view_state`,
record, duplicate test list).
Pass 7 (fresh reviewer): 0 HIGH, 4 MEDIUM, 4 LOW. All accepted and fixed (test file path, lazy import, `getattr` read, migrated fixtures, log levels, table label, plural, routing assertion). No pass 8 verified these fixes.
Approval: the user approved L-R1 on 2026-10-09 with pass 7 fixes unverified. Status set to APPROVED.

A superseded earlier loop is not part of this record.
