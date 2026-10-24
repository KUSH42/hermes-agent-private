# CHROME motion repair: spinner and status policy

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `a6afdd70d1f` plus the existing working-tree changes
**Concept owners:** [Motion](../docs/motion-concept.md), M-1/M-2/M-3/M-9 and drift D-8/D-9
**Addresses:** CMS-1, CMS-2
**Test files:** `tests/tui/test_polish_animation.py`, `tests/tui/test_header_spinner_removal.py`

## Summary

Gate spinner and status decoration through production policy while retaining
readable phase, error, and running information.

## Scope and owners

`services/spinner.py` owns spinner frames and shimmer. `widgets/status_bar.py`
owns pulse and streaming treatment. Use the approved
[accounting contract](2026-10-24-chrome-motion-accounting-repair-spec.md);
add no local gate or frame driver. Preserve STREAM ownership and spinner
suppression during streaming. No production repairs are authorized yet.

## CMS-1 — Gate spinner frame advance and shimmer separately

### Problem

`SpinnerService.tick_spinner` (`services/spinner.py:78–143`) advances the
frame before checking SHIMMER/EXPRESSIVE and never registers that shimmer.
Denied shimmer therefore still receives changing frame glyphs.

### Fix

Keep static spinner/phase text readable when decoration is denied. Admit
and release shimmer through CMP-1. Advance decorative frame state only
when the corresponding production gate permits it. Resolve CMS-O1 before
assigning frame-motion tier; do not silently treat every spinner update
as ESSENTIAL. Preserve `_clear_spinner_overlay` placeholder restoration.

### Acceptance criteria

CMS-1-AC1: Run the production service in a mounted app with the shared clock.
Toggle reduced motion and minimum-budget pressure during Reasoning and Tool.
Assert the approved frame/shimmer policy, readable label, accurate ownership,
and baseline counts after Streaming/Idle handoff. Record sampled output.

### Tests

- `test_cms_spinner_denial_retains_static_label` — preserves phase information.
- `test_cms_spinner_handoff_releases_only_owned_motion` — prevents shared leaks.

## CMS-2 — Gate streaming status decoration at its owner

### Problem

`StatusBar._start_stream_anim` (`widgets/status_bar.py:793–805`) reads
`_animations_enabled` and subscribes without M-2 admission. The shared clock
suppresses decoration under reduced motion but does not establish ownership
or budget compliance. The clock-less timer has no such protection.

### Fix

Use M-1 policy state and CMP-1 admission for status decoration before
subscribing. Keep the existing animations-disabled compatibility opt-out;
it can further suppress motion but cannot permit motion denied by M-1/M-2.
Release the owned registration and handle on denial, streaming end, eviction,
and unmount. Apply the same policy to the supported clock-less fallback.
Keep required status/error text and the pulse-versus-streaming handoff.
Do not tune pulse timing or change the status layout.

### Acceptance criteria

CMS-2-AC1: Through real status reactives, start streaming, deny and restore
policy, end streaming, evict a callback, and unmount. Exercise shared-clock
and fallback paths. Require readable text, no denied decorative advance,
one admitted handle per owner, and baseline owned resources after cleanup.

### Tests

- `test_cms_status_denial_preserves_streaming_text` — prevents information loss.
- `test_cms_status_fallback_obeys_policy` — closes fallback bypass.
- `test_cms_status_eviction_releases_ownership` — prevents stale occupancy.

## Implementation order

This child owns spinner/status execution.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or blocker and next action |
| --- | --- | --- | --- | --- | --- | --- |
| CMS-T1 | CMS-1-AC1 | CMP-T1; CMS-O1; approvals and implementation authority | Gate spinner motion and preserve static output. | blocked | Named spinner tests and existing handoff tests pass. | Resolve tier ownership, then record baseline. |
| CMS-T2 | CMS-2-AC1 | CMP-T1; approvals and implementation authority | Gate status streaming paths and retirement. | blocked | Named status tests pass on clock and fallback paths. | Wait for approved accounting contract. |

Use the repository wrapper and bounded serial resources for baseline/final
checks of both named test files and `tests/tui/test_motion_arbiter.py`.
Run changed tests individually between those checks. A real-PTY check at
80x24 and 160x48 must observe static denial, recovery, handoff, and restored
input before claiming visible acceptance. Do not run the whole TUI directory.

## Verification evidence

All runtime and terminal checks remain unverified.

| Criterion | Result | Revision/environment | Procedure | Observed result and next action |
| --- | --- | --- | --- | --- |
| CMS-1-AC1 | unverified | Not run | Mounted spinner policy matrix and real PTY | Source finding only; resolve CMS-O1. |
| CMS-2-AC1 | unverified | Not run | Mounted clock/fallback matrix and real PTY | Source finding only; implement after CMP approval. |

## Rollout and recovery

No durable data changes. Revert a caller with its tests if the required label
or handoff regresses. Keep CMP compatibility until all caller rollbacks finish.

## Open decisions

CMS-O1: Decide whether spinner frame motion is ESSENTIAL or decorative, and
name its channel under the motion concept. Recommend static frame glyphs
with readable text when denied; the concept currently lists no ESSENTIAL
caller. This is a concept decision, not permission to add a channel locally.

## Change control

Keep DRAFT until CMS-O1, shared accounting, and focused review resolve all
findings. Approval does not authorize implementation.
