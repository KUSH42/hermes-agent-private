# CHROME motion repair: thinking policy and static fallback

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `a6afdd70d1f` plus the existing working-tree changes
**Concept owners:** [Motion](../docs/motion-concept.md), M-1/M-2/M-3/M-9 and drift D-9
**Addresses:** CMT-1
**Test files:** `tests/tui/test_thinking_widget_activate.py`, `tests/tui/test_thinking_widget_v2.py`, `tests/tui/test_thinking_chroma_gradient.py`

## Summary

Make production thinking honor policy for explicit and automatic modes while
preserving readable labels and safe retirement.

## Scope and owners

`widgets/thinking.py` owns activation, mode resolution, labels, and cleanup.
Use [CMP-1](2026-10-24-chrome-motion-accounting-repair-spec.md) for accounting.
The [chroma owner](../docs/spec_thinking_chroma_gradient.md) retains shipped
interpolation. Add no thinking mode, engine, color algorithm, or demo gate.
The demo retains its independent host replacement contract.

## CMT-1 — Apply policy before explicit mode resolution

### Problem

`ThinkingWidget._resolve_mode` (`thinking.py:619–640`) returns an explicit
mode before its TTE/AMBIENT query. `on_resize` (`:560–577`) passes the cached
ceiling mode to that explicit branch. Label decoration queries a separate
SHIMMER gate (`:1180–1201`), which does not establish shared ownership.

### Fix

Resolve OFF first so it remains inactive. Apply CMP-1 policy before selecting
any non-OFF animated mode; denial resolves to the production static LINE
presentation. Keep requested mode separate from resolved mode so restored
policy can recover the requested choice without overwriting user intent.
On genuine terminal-width changes, Auto re-runs the production width resolver;
explicit modes retain their requested layout only while policy permits it.
Keep source labels and elapsed-state updates live while decoration is denied.
Treat label decoration and surface decoration as separate owned work where
production uses different channels. Release both on denial and retirement.
Preserve the widget's delayed hide/reserve contract and production constants.

| Case | Required outcome |
| --- | --- |
| OFF under any policy | Remain inactive with no decorative handles |
| Auto or explicit animated request with denied policy | Resolve static LINE; retain requested mode |
| Policy restored while active | Resolve the retained request through production mode rules |
| Auto terminal-width change | Re-run width resolution without changing requested Auto |
| Explicit terminal-width change | Retain requested layout subject to policy |
| Replacement, deactivate, or unmount | Retire owned work; reject stale callbacks |

### Acceptance criteria

CMT-1-AC1: Activate through the real public API for Auto and every enum mode.
Toggle reduced motion and minimum budget during active work; resize across
owner-defined boundaries; replace/deactivate/unmount. Assert the table,
readable progressing static labels, unchanged source text, and baseline owned
resources. Record requested/resolved modes, callback generations, versions,
and revision. A real PTY at 80x24 and 160x48 verifies fallback readability,
recovery, handoff, and restored input.

### Tests

- `test_cmt_explicit_mode_obeys_policy` — prevents explicit selection bypass.
- `test_cmt_auto_resize_uses_requested_mode` — prevents cached-mode lock-in.
- `test_cmt_denied_decoration_keeps_label_progress` — preserves information.
- `test_cmt_policy_recovery_retires_old_work` — prevents stale decoration.

## Implementation order

This child owns thinking execution.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMT-T1 | CMT-1-AC1 | CMP-T1; spec approval; implementation authority | Repair requested/resolved policy transitions and owned decoration. | blocked | Named tests, existing three thinking files, and real-PTY observations pass. | Approve the CMP contract, then record baseline. |

Use the repository wrapper for the three named files and
`tests/tui/test_motion_arbiter.py`, once before and after implementation.
Run changed tests individually between passes; follow bounded serial limits.

## Verification evidence

Runtime and terminal behavior remain unverified.

| Criterion | Result | Revision/environment | Procedure | Observed result and next action |
| --- | --- | --- | --- | --- |
| CMT-1-AC1 | unverified | Not run | Mounted mode/policy/resize matrix and real PTY | Source finding only; resolve shared accounting before implementation. |

## Rollout and recovery

No durable data changes. Revert the thinking change if static labels or
retirement regress. Keep production chroma behavior and CMP compatibility.

## Open decisions

No thinking-only decision remains. CMP-O1 blocks approval and implementation;
its owner must settle ownership and policy-change notification first.

## Change control

Keep DRAFT until CMP-1 and focused review resolve all findings. Approval
does not authorize implementation. Behavior changes invalidate evidence.
