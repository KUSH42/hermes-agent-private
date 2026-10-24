# Streaming presentation: shared reveal library

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `cd516847074606482e3a15345056440dccc5eb17`
**Concept owners:** [Motion](../docs/motion-concept.md), STREAM owners,
M-1 through M-3, M-6, M-8, and M-9;
[streaming](../docs/streaming-concept.md), I-1 archive path and stream preview
**Addresses:** SPL-1, SPL-2; shared behavior for the stream-effects demo
**Test files:** `tests/tui/test_stream_presentation.py` (new),
`tests/tui/test_transcript_panel_integration.py`
**Estimated tests:** 8 new functions

## Summary

Extract the existing paced reveal and effect coordination into an internal
Python module. Hermes and the demo use that module so the demo exercises
production behavior. Keep durable capture and archive coordination in Hermes.
This document proposes an internal library, with no separate distribution.

## Scope and owners

The proposed module is `hermes_cli/tui/stream_presentation.py`.
`ArchivePresentation` and the
[demo](2026-10-24-stream-effects-demo-spec.md) are its two initial callers.
The demo child owns its controls, completion policy, and acceptance.
This spec owns the reusable API and the production adapter migration.

Existing owners retain their contracts:

| Owner | Responsibility retained |
| --- | --- |
| [Pacing spec](2026-10-16-stream-effects-pacing-spec.md), SEP-1 | `CharacterPacer` deadlines, rate, bounded catch-up, and stale callback protection |
| [Rendering spec](2026-10-16-stream-effects-rendering-spec.md), SER-1 through SER-3 | Renderer storage, input geometry, pure sampling, elapsed time, and shimmer continuity |
| [Archive spec](2026-10-16-stream-effects-archive-spec.md), SEA-1 | Admission receipts, byte offsets, promotion, resource accounting, revision eligibility, and copy |
| [Configuration spec](2026-10-16-stream-effects-config-spec.md), SEC-1 | Effect registry and normalization |
| `hermes_cli/tui/ansi.py`, `StreamPresentationInput` | Incremental ANSI and grapheme assembly |
| `widgets/utils.py`, `_typewriter_*` readers | Existing typewriter setting resolution, including environment overrides and fallback behavior |

Do not move archive IO, parsing, view eligibility, scrolling, or policy
registration into the library. Do not migrate legacy LiveLine, code-block,
or thinking consumers in this change. Do not change the pacer formula or
configuration defaults. The separately owned SER-4 amendment adds gradient
completion; this library forwards that API without defining the fade.

No package publishing, dependency addition, plugin API, or public stability
promise is proposed. A separate package needs demand from external callers
and a separate dependency and compatibility assessment.

### Shared-contract recommendation

Recommend a narrow update to `docs/motion-concept.md` before approval:
name the internal module under STREAM and distinguish reveal coordination
from archive admission and policy ownership. M-2's host registration,
M-3's clock owner, M-6's pacer, and M-8's renderer remain authoritative.
This draft does not edit or approve that concept. Resolve the owner amendment
with explicit user approval before this spec becomes APPROVED.

## SPL-1 — Share pacing, effect, and cursor coordination

### Problem

At the source revision, `scripts/demo_stream_effects.py:251–258` feeds
arrivals directly to the renderer. `transcript/presentation.py:149–166`,
`:267–319`, and `:388–423` compose input units, pacing, effects, and cursor
display for the production archive. Copying those rules into the demo
creates a second implementation of reveal behavior.

### Fix

Extract a source-local `StreamPresentation` coordinator. Reuse
`CharacterPacer`, `StreamEffectRenderer`, and `PresentationCluster`.
The module imports no application class, transcript service, store, or
window controller. Importing it reads no configuration and starts no timers.

Accept resolved effect configuration, resolved pacing rate, cursor enablement,
an app with its shared `AnimationClock`, the mounted owner, an injected
monotonic clock, and an `on_reveal` callback. The callback receives the
ordered tuple of released `PresentationCluster` objects. It updates the
host's byte watermark and visible-unit references, then requests host paint.
The coordinator registers the released styled text with the effect before
calling the host, so synchronous paint observes the new effect state.

Move the existing pending-unit queue into the coordinator; do not retain a
second host pending queue. Keep the existing visible-unit queue in the host.
Transfer cluster references without copying their raw text or style data.
The host reserves capacity before `feed`; existing SEA-1 accounting remains
responsible for all retained source, pending, and visible data. Release that
charge through the existing host paths. Add no uncharged replay buffer.

The following API is the proposed boundary. Names are internal Python APIs.

| API | Contract |
| --- | --- |
| `feed(units)` | Accept finalized `PresentationCluster` objects in source order. Queue each once. Use the existing atomic pacer path when pacing is enabled; otherwise reveal immediately. Preserve control-only ranges and their preceding reveal boundary as the archive does today. |
| `pending_count` | Report pending cluster count, including control-only ranges, for the existing host burst check. This count is not a byte count. |
| `advance(now)` | Delegate effect sampling; return visible change. Never read wall-clock time. |
| `needs_frame` | Report pending reveal, renderer demand, or an enabled cursor on an open source. A false visible-change return does not end demand. |
| `continuous` | Expose the renderer's existing `continuous_tui` value. |
| `set_open(value)` | Control cursor eligibility only. Closing the cursor does not discard pending reveal or stop an expressly retained continuous preview. |
| `begin_finish(now)` | Forward `begin_finish_tui(now)` after the last unit is revealed. Preserve renderer frame demand throughout SER-4's gradient fade. Never start finish on an arrival gap. |
| `render(buf, accent, text)` | Return the renderer's sampled Rich text, without cursor insertion. Preserve the renderer's pure-render contract. |
| `append_cursor(content)` | Return cursor-decorated content only when pacing and cursor are enabled and the source is open. Reuse the existing `▌` and Rich `blink` style. Never change a source offset. |
| `drop_prefix(count)` | Delegate retirement of already painted source to the renderer. Keep remaining reveal order and phase. |
| `close()` | Invalidate delivery, stop the pacer, discard its queue and pending references, clear effect state, and suppress the cursor. Repeated calls have no further effect. |

Expose no pacer or renderer private fields to either adapter. Add only the
read-only state required by this table. The library starts no second effect
timer. Hosts sample effects through their existing shared-clock callback;
the pacer retains its own subscription to that same clock.

Each host checks motion policy before feeding or advancing optional work.
The host owns the single CURSOR registration. Closing a coordinator never
unregisters another source. Generation retirement invalidates queued callbacks
before releasing their handles. If the host closes during `on_reveal`, the
coordinator performs no later mutation or repaint for that retired source.
Unexpected callback errors retain traceback logging and release optional
work through the host failure path; do not discard errors silently.

| Condition | Required result |
| --- | --- |
| Pacing disabled, effect `none` | Immediate decoded text; no cursor or idle subscription |
| Pacing enabled, burst below threshold | Existing SEP-1 rate and bounded catch-up; no new rate formula |
| Burst exceeds threshold or capacity fails | Host promotes through SEA-1; library closes without replaying pending text |
| Policy denial or hidden archive | Host promotes and releases its group; coordinator closes |
| Equal-time repeated render | Identical source text and spans; no state change |
| Close, replacement, or unmount | No retired reveal callback, frame demand, or retained cluster references |

### Acceptance criteria

SPL-1-AC1: Feed finalized units from the real `StreamPresentationInput` into
the coordinator, using a real `AnimationClock` and injected monotonic time.
Use plain text, split combining accents, split emoji sequences, split SGR,
OSC links, and control-only final input. At 30, 60, and 120 cps, compare
released units against SEP-1's deadline model under regular frames,
20/40/40-ms jitter, and a one-second stall. Require exact order, whole
clusters, preserved raw offsets/styles, the SEP-1 rate tolerance, and its
bounded stall batch. Also verify pacing off. Record Python/Textual versions,
revision, schedule, and assertions in this spec's evidence table.

SPL-1-AC2: Through the public API, reveal text with `none`, `flash`,
`gradient_tail`, one finite effect, and both continuous effects. Verify
effect registration precedes host paint, demand survives a no-change sample,
and repeated render calls preserve text and spans. Enable and disable the
cursor and close the source. Require one presentation-only cursor at most,
with no raw offset changes. Record headless checks here; actual cursor blink
remains part of the demo child's terminal criterion. Call `begin_finish`
after gradient reveal and require SER-4 frame demand through its fade.

SPL-1-AC3: Queue text, then close, replace, and unmount the owner. Deliver an
already queued pacer callback in each case. Require no retired callback,
pending unit, subscription leak, or reference retained by the coordinator.
Repeat close and close from `on_reveal`. Verify a mounted owner uses the
shared clock without a fallback timer. Record the targeted test command and
resource/subscription counts here.

### Tests (5)

Add these functions in `tests/tui/test_stream_presentation.py`:

- `test_spl_pacing_preserves_atomic_units_under_jitter` — prevents split units,
  order loss, and a second rate model.
- `test_spl_pacing_off_reveals_units_without_delay` — preserves immediate mode.
- `test_spl_paint_observes_registered_effect_state` — prevents stale paint.
- `test_spl_cursor_never_changes_source_offsets` — protects canonical content.
- `test_spl_retirement_rejects_stale_delivery` — prevents stale text and leaks.

## SPL-2 — Migrate the archive adapter without changing capture

### Problem

`transcript/presentation.py:31–56` and `:149–166` retain source presentation
state. The archive mixes shared reveal coordination with archive-specific
receipts, reservations, and revision gates. A broad extraction can change
content admission or make capture wait for animation.

### Fix

Replace the source's direct pacer/effect/pending ownership with one
coordinator. Retain `_load`, `_read`, identity checks, resource reservations,
visible-unit metadata, waits, eligibility, promotion, and `_paint_tail`
ownership in `ArchivePresentation` and its window controller.

Read settings through the current readers before constructing the coordinator.
Preserve their actual fallback and environment behavior. `DEFAULT_CONFIG`
and reader fallback values differ today; this extraction must not resolve
that difference by introducing another default.

In the reveal callback, move released units to the source's visible queue,
advance `revealed` using their existing `end_byte`, and wake eligible views.
Retire painted prefixes through `drop_prefix`. Preserve archive-specific
leading/trailing newline trimming before calling `append_cursor`.

On source completion, flush, cancellation, policy denial, resource refusal,
or scroll-away, retain SEA-1's immediate canonical promotion. Do not wait
for pending pacing or decorative settling. Close the coordinator during
promotion. Keep one controller registration across overlapping sources.
Preserve plain fallback when optional presentation cannot allocate.

### Acceptance criteria

SPL-2-AC1: Through the mounted transcript service, send assistant text with
newlines and parser commits while pacing is slower than admission. Compare
raw copy, receipts, archive ranges, and visible promotion with pacing off.
Require the same accepted source and source order, no duplicated preview,
and no capture or receipt dependency on reveal. Verify painted prefix
retirement preserves the remaining effect phase and source styles.
Record the targeted integration command and environment here.

SPL-2-AC2: Through mounted archive entry points, overlap two sources, then
exercise completion, flush, cancellation, scroll-away, reduced motion,
capacity refusal, replacement, and unmount. Require immediate canonical
promotion where SEA-1 requires it, one shared registration while active,
and baseline reservations/subscriptions after retirement. Verify the failure
path logs a traceback and keeps accepted content. Record every case here.

### Tests (3)

Add these functions to `tests/tui/test_transcript_panel_integration.py`:

- `test_spl_archive_capture_does_not_wait_for_shared_reveal` — protects capture.
- `test_spl_archive_painted_prefix_does_not_replay` — protects view handoff.
- `test_spl_archive_retirement_preserves_canonical_content` — protects fallback
  and releases shared resources across the event matrix.

## Implementation order

This table owns library execution. The demo child depends on SPL-T2.
Drafting starts no review or implementation. Before implementation, approve
the ownership amendment and this spec, then obtain implementation authority.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPL-T1 | SPL-1-AC1 through SPL-1-AC3 | STE-GF-T1; approval and implementation authority | Extract the coordinator and its five focused tests. | pending | Public API tests pass; SEP-1 and SER-3 contracts remain unchanged; gradient completion forwards SER-4. | Review the proposed boundary first. |
| SPL-T2 | SPL-2-AC1, SPL-2-AC2 | SPL-T1 | Migrate the archive adapter and add its three regression tests. | pending | Mounted archive tests pass without changed source, capture, or resource semantics. | Record baseline before extraction and final results after migration. |

Use the following targeted set once before and once after the change. Omit
the new file from the baseline because it does not exist yet. Between those
runs, run each changed test alone with its complete pytest node ID.
Apply repository resource limits before mounted test runs and record them.
Do not run the whole TUI directory.

```bash
scripts/run_tests.sh tests/tui/test_stream_presentation.py tests/tui/test_character_pacer.py tests/tui/test_timer_pacer_lifecycle.py tests/tui/test_stream_effect_rendering_contract.py tests/tui/test_transcript_panel_integration.py -q
```

## Verification evidence

Source inspection establishes the current ownership, not proposed acceptance.
All five criteria remain unverified. Runtime checks are excluded from this
drafting task; document checks do not change acceptance.

| Criterion | Result | Tested revision and changes | Environment | Procedure | Evidence and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPL-1-AC1 | unverified | No implementation | Not run | Atomic input and deadline tests | No runtime evidence | Implement and run named tests. |
| SPL-1-AC2 | unverified | No implementation | Not run | Effect/cursor API tests | No runtime evidence | Implement and run named tests. |
| SPL-1-AC3 | unverified | No implementation | Not run | Lifetime tests | No runtime evidence | Implement and record subscription counts. |
| SPL-2-AC1 | unverified | No implementation | Not run | Mounted capture and view-handoff tests | No runtime evidence | Compare capture with pacing disabled. |
| SPL-2-AC2 | unverified | No implementation | Not run | Mounted retirement matrix | No runtime evidence | Record resources and failure-path behavior. |

## Rollout and recovery

This change adds no deployment or durable-data migration. Migrate the archive
in a separate commit from the coordinator. If archive checks regress, revert
the adapter migration and retain the prior archive path. Do not replace it
with the demo or alter capture deadlines. A later demo migration must remain
independently reversible.

## Open decisions

The internal module boundary is a recommendation pending review. The motion
concept owner amendment requires explicit approval. A separate published
library is excluded from this draft. Existing defaults and fallback differences
remain unchanged; any cleanup needs a separate decision and owner.

## Change control

Review findings and implementation evidence update this spec. Approval does
not authorize implementation. Relevant implementation changes invalidate
the corresponding criterion evidence until its checks run again.
