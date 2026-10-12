# Tool rendering — Stale callback isolation spec

**Status:** DRAFT
**Date:** 2026-10-08
**Branch base:** `feat/textual-migration`
**Addresses:** blocked L-S1
**Test file:** `tests/tui/test_tool_call_lifecycle_regression.py`, `tests/tui/test_tool_call_state_machine.py`
**Estimated tests:** acceptance proposals; implementation count blocked

## Summary

This draft records L-S1 evidence and the unresolved identity contract.
No implementation fix is included. Approval remains blocked until the
investigation defines a compatible contract.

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

## L-S1 — Distinguish an attempt before applying callbacks

### Problem

Stage 2 retains an old registered terminal callback, reuses its call ID, and
observes the replacement receive old output and old completion.
`cli.py:12348–12490` and `services/tools.py:1290,1593` use call ID alone.
Old completion also clears CLI stream counters and unregisters the replacement
callback before the service sees the result. A service-only guard is insufficient.

### Proposal and approval blocker

Recommend a stable attempt token allocated by the runtime before invocation,
carried through start/output/completion, and captured by streaming closures.
Keep call-ID reuse and permit at most one live view per call ID. Validate the
pair before any CLI counter, snapshot, callback-registry, plan, or view mutation.
The service must independently verify the same pair. Reject missing/mismatched
identity for a reused call ID rather than aliasing it to the current attempt.
Log stale drops at debug level. Do not log result payloads.

This proposal requires user approval of identity compatibility. The callback
start/completion signatures currently expose no token. No runtime producer or
adapter inventory has established a compatible token owner. The bounded
investigation starts from `HermesCLI._on_tool_start/_on_tool_complete` wiring,
`run_agent.py` runtime callback invocations, `tools/terminal_tool.py` callback
registration/unregistration, and service start/output/completion entry points.
Trace direct callers and adapters that feed those entry points. Produce a table
with producer/caller, current signature, identity source, and compatibility
constraint. Mark an unknown owner unresolved. Record source lines and one
synthetic trace for every proposed identity propagation boundary. Present only
identity choices supported by that inventory, then obtain user policy approval
before drafting exact signatures and migration rules. Choosing a UI counter alone cannot distinguish old completion.
The alternative is session-wide unique IDs enforced by the producer; that
changes the existing same-ID contract and also requires approval.

### Behavior table

The proposed contract remains outside approved implementation scope.

| Event after ID reuse | Proposed result |
| --- | --- |
| Old output | Drop; replacement payload/state unchanged |
| Old completion | Drop before cleanup; replacement remains live |
| New output/completion | Apply to replacement only |
| Late output/completion for DONE, ERROR, CANCELLED, or REMOVED; no replacement active | No archived view, plan, or CLI cleanup mutation |
| Missing token on reused ID | Drop; no guess at current identity |

### Proposed tests

`test_old_attempt_cannot_write_or_finish_its_replacement`: replay the saved old
callback and completion after replacement start, asserting payload, state,
registry, duration/snapshot/counters, and plan remain unchanged.
`test_current_attempt_still_completes_after_stale_events`: deliver the current
callback and completion; assert expected DONE and no duplicate evidence.
`test_missing_attempt_identity_never_mutates_a_reused_call`: reject missing
identity on a reused ID while preserving the current attempt.
`test_terminal_attempt_callbacks_preserve_view_and_plan`, parameterized for
DONE, ERROR, CANCELLED, and REMOVED with no replacement active: late output
and completion preserve archived evidence, plan, counters, snapshot, and callback
registry. Current missing-live completion updates the plan at
`services/tools.py:1613–1618`; the future identity contract must guard that path.
Tests must use real CLI callbacks and service methods with a recording runtime.
Do not bypass CLI cleanup to prove only a service guard.

## Implementation order and approval blockers

Inventory producers/callers first. Present supported choices for user approval,
then draft exact signatures and migration rules. Review the resulting fix again before approval. Runtime
retry depends on that completed contract. Preemption REMOVED/CANCEL and history
retention remain separate conflicts; this draft changes neither.
Run the lifecycle owner files and invariants for future implementation.
This draft records a blocker, not a guessed token API. Status remains DRAFT.

## Review record

Pass 1: one HIGH finding (summary implied fixes), two MEDIUM findings
(unbounded investigation and unspecified late-terminal acceptance). Fixed all
three. Rejected findings: none.
Pass 2: fresh reviewer reports zero HIGH, MEDIUM, or LOW findings.
Loop ends after two passes. Identity owner, inventory, compatibility, exact
signatures, and migration remain approval blockers. Status remains DRAFT.
Reviewers must not choose
identity policy or invent a runtime owner to supply approval.
