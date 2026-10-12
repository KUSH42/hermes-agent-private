# Tool rendering — Per-tool retry and retained evidence spec

**Status:** DRAFT
**Date:** 2026-10-08
**Branch base:** `feat/textual-migration`
**Addresses:** L-R1; blocked L-R2
**Test file:** `tests/tui/test_tool_call_lifecycle_regression.py`, `tests/tui/test_tool_call_state_machine.py`
**Estimated tests:** 5 test functions; 6 scoped cases; runtime acceptance deferred

## Summary

Per-tool retry and retained evidence closes the bounded issues below. Deferred work has explicit blockers.
An approved header covers only the included fixes, not deferred policy choices.

## Scope and evidence

Stage 4 is specification work only. Implementation requires a separate user
message. Source references use repository HEAD `10bfb2a8546`. Stage 1–3 notes
under `docs/reports/` own observations and their execution limits. Physical
appearance and real tool execution remain unverified.

Use `scripts/run_tests.sh` for the named owner files before and after an
implementation. Run a changed test by its exact node ID between those runs.
Never run the entire TUI directory. Include `test_invariants.py` for production
changes to tool rendering. Preserve baseline failures outside the selected
scope. Use synthetic data, temporary HOME/HERMES_HOME, and recording stubs.

The current renderer uses `build_widget`; the concept's `render` reference is
stale. Keep the concept and instruction files unchanged. The remediation
restriction remains active despite the historical Spec C status header.

## L-R1 — Bind an error panel to its own view

### Problem

Stage 2 records `panel_bound_id=None`. `tool_panel/_actions.py:385–405` uses
session retry when `_view_state` is absent. `services/tools.py:1391–1420` and
`start_tool_call:1483–1591` obtain panel references without assigning the view.

### Fix proposal

Add `ToolRenderingService._associate_tool_panel(view, panel=None)` as the
single association operation for `ToolPanel` instances, including `ChildPanel`.
Preserve existing `SubAgentPanel` behavior: if the helper or explicit argument
is not a ToolPanel, return without assigning a ToolPanel binding or calling
watcher/layout methods. The helper fast path itself remains compatible with
SubAgentPanel. Extend `_panel_for_block` to preserve its
`_tool_panel` fast path, then walk mounted ancestors until the owning
`ToolPanel` is found. Generated blocks sit inside BodyPane, not directly
inside ToolPanel. Import the actual ToolPanel type locally for the check.

In `open_tool_generation` and both branches of `start_tool_call`, record
`block._tool_call_view_state = view` for the concrete newly created or adopted
view. Never replace a different existing block reference. Call the association
operation immediately after view creation/args wiring. If no mounted panel
exists, leave the block reference for `ToolPanel.on_mount`: after compose,
read that reference and call `_associate_tool_panel(view, panel=self)`.
This callback must not resolve the latest view by call ID. A missing block or
missing panel is an association no-op; no repeating timer is introduced.

Association rejects a panel already bound to a different view, logs a warning,
and changes neither binding. Otherwise set `view.panel = panel` and
`panel._view_state = view`. Call `panel.set_tool_args(dict(view.args))` so
late/generated association receives the adopted arguments. Set
`_plan_tool_call_id` when the view has a call ID.
Call `panel._attach_axis_watcher(view)` and `panel._replay_pending_layout(view)`;
the former is idempotent, and the latter drains only queued axis writes.
Initialize an existing footer's `_is_streaming` from the bound view's current
state using the same STARTED/STREAMING predicate as `_on_view_axis_change`,
then call its `_refresh_visibility`. If association occurs before compose,
`ToolPanel.on_mount` repeats association after its footer exists. Do not
publish a synthetic state event or copy the state predicate into another
independent rule: factor a named footer-sync method in `_core.py` used by
association and the existing axis watcher. The panel owns this footer rule.
Do not replay CSS mutations. Repeating association of the same pair is safe.
The panel's existing lookup must not override a concrete binding. A preempted
panel retains its original binding and pending callback target.

The approval-preview spec depends on this L-R1 operation; implement it once.
A service route reached by an error key is not proof of runtime retry.

### Behavior table

Association follows instances, not the latest call-ID lookup.

| Path | Expected |
| --- | --- |
| Direct start | Mounted panel and created view reference each other |
| Generated adoption | Adopted view references its mounted parent panel |
| Reused ID | Prior panel remains bound to prior instance |
| Archived error, block r | Per-tool service route; no session-turn fallback |

### Tests (5 functions; 6 cases)

`test_error_retry_targets_its_tool_instead_of_the_turn`: replay real callbacks,
complete ERROR, press r, assert the panel references the exact failed view, record the service request
with its call ID,
and assert no session retry. Current routing carries only call ID; instance-
specific dispatch is deferred to L-R2. Stub per-tool retry; do not claim execution.
`test_reused_id_keeps_prior_panel_bound_to_retained_evidence`: start a second
attempt and assert distinct views/panels and unchanged original body.

`test_generated_write_and_code_bind_their_own_mounted_panel`, parameterized
for write_file and execute_code, asserts reciprocal association, one axis
watcher, drained pending layout decisions, resulting density/reason, and panel/
header args matching the adopted view. Assert direct STARTED footer state is
streaming before the first output line.
`test_adoption_before_mount_keeps_the_same_view_binding`: open generation,
adopt before mount completes, then mount; assert the original concrete view
is bound, panel/header args match the adopted view, footer streaming is True
before first output, and a reused ID cannot redirect deferred association.
`test_agent_panel_start_and_adoption_keep_their_existing_panel_api`: exercise
direct/adopted agent-tool cases in one function; assert start/adoption succeeds
and no ToolPanel watcher, layout, or footer method runs on SubAgentPanel.

## L-R2 — Runtime retry is blocked pending policy and dispatch design

### Problem and missing evidence

`services/tools.py:1745–1785` looks up only a live view although errors are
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
the concept's CANCEL wording, and whether archived attempts remain retryable
after ten newer attempts. A separate bounded integration investigation must
identify the agent/runtime entry point, cancellation ownership, permission
checks, result delivery, busy-session gating, and dispatch failure reporting.
Do not substitute `handle_function_call` directly without that contract.

### Deferred acceptance

`test_failed_tool_retry_dispatches_once_and_preserves_evidence` must eventually
observe exactly one runtime request with original args, new attempt identity,
retry_of and incremented count, unchanged original evidence, and guarded double
presses. Dispatch rejection must leave evidence intact and report the failure.
These are proposed acceptance checks, not implementable scope in this draft.

## Implementation order and approval blockers

Review the association proposal first. Resolve L-R2 policy and runtime design
before approving this spec for implementation; L-R1 alone must not be presented
as completed retry. Attempt identity depends on the stale-event spec.
For baseline and verification run `scripts/run_tests.sh` with
`tests/tui/test_tool_call_lifecycle_regression.py`,
`tests/tui/test_tool_call_state_machine.py`, `tests/tui/test_tool_panel.py`,
`tests/tui/test_density_resolver.py`, and `tests/tui/test_invariants.py`.
Run `test_error_retry_targets_its_tool_instead_of_the_turn` separately between
those passes. No suite rerun is needed for specification work. Retry retention, terminal meaning, and dispatch design
remain explicit approval blockers. The complete spec stays DRAFT.

## Review record

Pass 1: three HIGH findings (ancestor ownership, deferred mount timing, watcher/
layout replay) and one MEDIUM finding (routing test claimed attempt identity).
Fixed all four in L-R1. Rejected findings: none.
Pass 2: one HIGH finding (SubAgentPanel compatibility), two MEDIUM findings
(deferred args and initial footer state), and one LOW finding (case count).
Fixed all four. Added the agent-panel regression; updated counts to five
functions and six cases. Rejected findings: none.
Pass 3: one MEDIUM finding (panel owner verification files omitted).
Fixed with panel/density owner files in the exact wrapper command.
Rejected findings: none.
Pass 4: fresh reviewer reports zero HIGH, MEDIUM, or LOW issues in L-R1.
Loop ends after four passes. Runtime, identity, terminal meaning, and retention
remain approval blockers; the complete spec remains DRAFT.
A zero-finding review does
not resolve policy blockers or authorize implementation.
