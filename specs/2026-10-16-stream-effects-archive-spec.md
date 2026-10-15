# Streaming effects: archive presentation and line integrity

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-16
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `5a098579d6c`
**Concept owners:** `docs/streaming-concept.md`, I-1 archive path and stream
preview, I-2 through I-4; `docs/output-history-c.md`, Contract owners;
`docs/motion-concept.md`, M-1 through M-3 and M-6 (DRAFT)
**Addresses:** audit F1, F3; combined runtime performance acceptance
**Test file:** `tests/tui/test_archive_stream_effects.py` (proposed)
**Estimated tests:** 10

## Summary

Apply configured pacing and effects to current assistant archive presentation.
Keep archive capture immediate, source text exact, and projected entries
ordered. Repair legacy multiline effect alignment without adding a writer.

## Scope and owners

`TranscriptService` and its store retain canonical content ownership.
`TranscriptWindowController._paint_tail` remains the only LiveTail writer,
as [streaming I-1](../docs/streaming-concept.md#i-1--single-chokepoint)
already states. The controller owns temporary presentation progress and
preview-to-entry handoff. `IOService` schedules it without feeding assistant
chunks into the legacy live line in archive mode.

Reuse the [pacer contract](2026-10-16-stream-effects-pacing-spec.md),
[renderer contract](2026-10-16-stream-effects-rendering-spec.md), and
[config schema](2026-10-16-stream-effects-config-spec.md). Copy and export
retain Output history C's source-byte snapshot contract. No database schema,
parser grammar, tool-block placement rule, or commit owner changes.
Startup output before the first turn stays with
[PTC](spec_archive_pre_turn_capture.md). The
[index](2026-10-16-streaming-text-effects-plan.md) owns execution.

## SEA-1 — Animate archive presentation without pacing capture

The archive is the supported output path. Newline and parser commits must
not make configured presentation disappear from that path.

### Problem

`hermes_cli/tui/services/io.py:158` only schedules the archive controller.
`transcript/window.py:426–483` paints plain Rich Text. Existing settings
reach LiveLine, which receives chunks only in the alternative IO branch.
Applying effects only to an unfinished suffix would still bypass pacing
when a newline creates an archive entry immediately.

### Fix

Keep ingestion, parser advancement, archive receipts, and durable writes
independent of presentation. In the window controller, track reveal progress
by existing session/generation, turn, source ID, and absolute UTF-8 source
offset. `TranscriptService` publishes a presentation watermark after successful
source admission: session/generation, turn, source ID, accepted end byte,
channel, order gap, close state, and the receipt covering that end. Coalesce
by source identity and greatest accepted end; retain closed watermarks until
the controller acknowledges handoff or retires the identity. Existing tail
snapshots are hints only: parser commits can remove their text before delivery.

The controller tracks admitted, loaded, revealed, and painted end offsets
separately. After the receipt succeeds, read missing bytes with
`TranscriptStore.read_source_bounded`, capped by `TranscriptPolicy.read_page_bytes`
and the watermark end. Reserve ledger capacity before loading each page;
keep one read in flight per source. Check captured identity before applying
its result. Read failures retain the last painted view and use the existing
storage-failure/retry path; they must not acknowledge missing bytes. A failed
receipt uses that same path. No presentation read delays source admission.

Feed each loaded range once, including ranges from already closed sources.
SER-2 owns ANSI decoding, incremental cluster assembly, and raw-byte mapping;
feed its finalized clusters through `CharacterPacer.feed_atomic`. SEA uses
those mappings to advance reveal offsets. A control-only range consumes no
pacing unit and advances with its preceding revealed boundary. Reuse existing
source-range metadata, not string-prefix deduplication.

Retain held preview ranges until their corresponding archive view is both
eligible and painted. Gate every proposed view revision and segment
replacement, including updates to mounted code and table entries. A revision
is eligible only when reveal covers all its consumed source ranges. Keep the
last eligible mounted revision while a replacement waits. Show only the
revealed ranges absent from that revision through LiveTail at the same order
gap. Before first mount, show only the revealed prefix there. This presentation
gate never blocks archive parsing or writes. When the entry mounts, replace
covered preview ranges in the same controller reconciliation; never show the
same source range twice or replay its effect. Preserve existing blank rows
and tool order gaps. Closed-source presentation remains until handoff finishes.

Use existing typewriter enable, speed, cursor, and burst-threshold settings
through their owner. If pending reveal exceeds `terminal.typewriter.burst_threshold`,
promote reveal to all currently admitted text, preserving the existing intent
to skip excess backlog. On ledger refusal, also promote and show plain text;
do not reserve an unbounded second source copy. Promotion advances the
watermark without loading its full source. Release optional queues and use
the existing bounded archive projection/read path for visibility. Required
archive capacity or storage failures keep their current recovery UI; plain
promotion does not claim synchronous paint when that path cannot run.
Charge any retained preview
payload and metadata through the transcript ledger. Use existing
`TranscriptPolicy` limits without copying their values into a new policy.

Apply effects only to assistant presentation, after reveal. Reasoning,
status, tool content, and already displayed historical entries keep current
styling. A cursor is presentation-only and occupies no source offset.
On flush, cancellation, policy denial, or scrolling away from the live tail,
promote accepted text immediately and release decoration and pacing work.
Cancellation preserves accepted source plus the existing interruption marker.
On session/turn replacement or unmount, discard stale presentation callbacks
by captured identity and release reservations; never display old text in
the new turn. Normal completion does not wait for decorative settling.

### Proposed motion ownership

The window controller owns one optional motion group for its current live
tail. Reuse `Channel.CURSOR` and `Tier.EXPRESSIVE` for pacing, cursor blink,
and effect decoration; these activities share one policy registration.
Pacing delays presentation only; required capture and projection stay outside
this group. This proposal adds no channel or tier and needs the motion-concept
amendment recorded under Open decisions before adoption.

| Activity | Start condition | Release condition |
| --- | --- | --- |
| Pacing | Finalized clusters await reveal | Queue drains or presentation promotes |
| Cursor blink | Current source is open and cursor is configured | Source closes or cursor is disabled |
| Effect decoration | Effect is enabled, including input-only styling | Finite effect settles, or continuous owner closes |

Before the first activity, call `should_animate(Channel.CURSOR,
Tier.EXPRESSIVE)` and, on success, `register` immediately before scheduling.
Keep one registration while any activity remains. Release with `unregister`
in a cleanup path when the last activity ends, on denial, hidden ownership,
scroll-away, cancellation, replacement, failure, or unmount. Denial promotes
text and disables all three activities for that source. Re-entry can request
a new registration for a still-open source; it never replays promoted text.
A second source uses the same controller registration. No other owner can
release it; existing CURSOR callers only query policy. Tests must assert one
budget entry across overlapping sources and no entry after cleanup.

| Condition | Visible presentation | Archive and copied text |
| --- | --- | --- |
| Typewriter off; effect `none` | Current immediate rendering | Exact current source |
| Typewriter on; effect enabled | Paced, styled assistant preview | Immediate canonical capture |
| Complete line arrives | Revealed prefix until entry is eligible | Entry can already exist |
| Entry mounts or advances revision | Covered preview disappears without replay; retain prior eligible revision while waiting | Existing entry/revision, unchanged |
| Reduced motion or denied decoration | Immediate plain assistant text | Exact current source |
| Burst threshold or ledger refusal | Immediate plain promotion | No truncation or blocked producer |
| Flush or interruption | Accepted text visible without pacing delay | Source preserved; existing marker on interruption |
| New generation or turn | Only current identity can paint | Existing archive transition rules |

### Acceptance criteria

SEA-1-AC1: Through real `IOService.write_output` in a mounted `HermesApp`,
begin a turn and deliver `first\nsecond` in fragmented chunks with archive
capture enabled. Exercise typewriter off/on, one styled effect, and `none`.
Before full reveal, assert durable source already contains all accepted text,
the assistant preview has the expected style, and no entry exposes unrevealed
text. Include complete lines parsed before the first controller delivery,
coalesced notifications, closed sources, and a delayed receipt. Grow already
mounted code and table entries across several revisions. Before each reveal,
assert their mounted revisions expose no newer range. After handoff, assert
each source range is visible once, archive/copy
text equals the synthetic source, and no effect replays. Repeat with a code
fence, a table, multiple complete lines, and a tool boundary. Verify with
the tests below; record source ranges and mounted views in
`stream-effects-verification/archive.md`.

SEA-1-AC2: Through flush, abort, motion-policy change, scroll, session
replacement, and widget removal, exercise a partially revealed source.
Assert the behavior table, unchanged composer focus, released subscriptions,
and ledger charges returning to the pre-effect baseline. Assert the motion
registration protocol above, including overlap and budget denial. Inject ledger
refusal and exceed the configured burst threshold. Assert immediate source
visibility, no extra writer, no source loss, and no stale-generation paint.
Use mounted tests and fake time; record the same evidence. Real input/paint
latency remains subject to SEA-3.

### Tests (6)

These tests start capture after a user turn, keeping PTC's gap separate.

- `test_sea_archive_settings_style_and_pace_before_handoff` — checks active wiring.
- `test_sea_newline_entries_wait_for_reveal_without_delaying_capture` — checks
  multiline, coalesced/closed-source admission, and growing code/table revisions.
- `test_sea_handoff_preserves_source_ranges_and_tool_order` — prevents replay,
  duplicate ranges, gaps, and placement movement.
- `test_sea_flush_abort_and_motion_policy_preserve_accepted_source` — checks
  prompt completion and source-based copy.
- `test_sea_replacement_scroll_and_unmount_retire_presentation` — prevents stale paints.
- `test_sea_capacity_and_burst_fallback_preserve_output` — proves bounded fallback.

## SEA-2 — Align legacy effect state with the remaining live suffix

Legacy consumers retain their existing commit path. Their effect state must
refer only to text that remains in the live buffer.

### Problem and fix

At `hermes_cli/tui/widgets/renderers.py:746` and line 757, append and paced
reveal commit complete lines before registering the entire new chunk.
For `first\nsecond`, the buffer holds `second`, but settled GlitchMorph
can render `first\n`.

Use one line-boundary intake routine for `append` and paced reveal. Use SER-2
input assembly before pacing or registration. Register only finalized clusters
belonging to the current live line, commit the completed
line through the existing engine using its unchanged raw input, clear its effect
state, then register the next decoded suffix. Preserve ANSI token boundaries and the current pre-engine
buffer. Do not add output deduplication or a second commit owner.

### Acceptance criteria

SEA-2-AC1: Through LiveLine `append` and `feed`, send a partial prefix,
then several lines in one chunk, including an ANSI sequence split across
feeds. Flush pacing. Assert each completed line reaches the existing engine
once and settled effect text equals the exact remaining suffix. Exercise
GlitchMorph plus the registry's no-effect path. Verify with the three tests
below and record command/revision in `stream-effects-verification/archive.md`.

### Tests (3)

These tests exercise both intake routes and their shared line boundary.

- `test_sea_legacy_multiline_append_keeps_effect_on_suffix` — prevents stale text.
- `test_sea_legacy_paced_flush_commits_each_line_once` — preserves line delivery.
- `test_sea_legacy_partial_and_ansi_boundaries_keep_effect_offsets` — preserves
  escape and source alignment.

## SEA-3 — Verify combined live-terminal performance

The audit measures isolated renderers. This criterion measures Textual
layout, terminal paint, input latency, and concurrent animation together.

### Procedure and proposed targets

Use the supported `HermesCLI.run()` to `HermesApp` dispatch. Check that
dispatch before running; do not use the inherited Ink launcher. Run a real
pseudo-terminal (PTY), using tmux where available, at 80×24 and 160×48.
Record OS, terminal emulator and `$TERM`, multiplexer version, host CPU,
Python/Textual/Rich versions, revision, worktree changes, and UTC RFC 3339
timestamps. Use monotonic clocks for all latency intervals.

Run the Cartesian product of two sizes, default/mono skins, and
normal/reduced motion. For each of these eight cells, run effect `none`
and every enabled registry effect. Stream a deterministic corpus containing
80-, 1,024-, and 8,192-character lines, one-character tokens, bursts, CJK,
combining accents, emoji, prose, and code. Include thinking-label and
nameplate motion plus concurrent synthetic tool output. Use synthetic data
and no model provider. Script scroll, resize, hide/show, flush, and abort.
Keep source-based copy checks independent of decorated frames.

Capture callback, render, layout, compositor, and terminal-write durations
separately. Include whole-frame wall time and GC overlap. Record process
CPU time, terminal bytes, input-to-display latency, source-to-display delay,
spans, active metadata, retained allocation, and peak allocation. A cheap
callback does not stand in for the later `render_tui` cost. Record intended
pacer delay separately from scheduling delay.

SEA-3-AC1: For each cell, collect three paired 60-second runs with the
same corpus. The pair compares final effect-enabled output with final
effect `none`; also compare unchanged short-label paths with the pre-change
revision on the same host. Require input-to-display P95 at most 100 ms
and no more than 20 ms above the paired no-effect control. Require
whole-frame P95 at most one `FRAME_POLICY` period and P99 at most two.
After all sources settle and visible motion owners stop, require no
effect-owned subscription and no effect callbacks during a five-second
idle observation. Effect-enabled CPU seconds must be at most 1.25 times
the paired control. Terminal bytes must be at most twice the control.
All source/copy, geometry, and lifecycle assertions must pass in every run.
Record failures without deleting samples or averaging away failed cells.

These are proposed acceptance targets, not current measurements. If a
control already misses an absolute target, record the criterion as failed
and classify the cause before proposing a target change. SET's bounded
cancellation checks remain separate requirements, linked from the report.

### Test (1 harness)

The terminal harness is an opt-in acceptance tool, not an ordinary CI timing
assertion. Add its exact invocation to the evidence before marking it passed.

- `test_sea_live_terminal_matrix_preserves_output_and_frame_budget` — runs
  the matrix, collects samples, and checks every target above.

## Implementation order

Use [STE-T5 and STE-T8](2026-10-16-streaming-text-effects-plan.md#execution-plan).
Run the existing archive integration and stream wiring baseline, then add
the proposed file for the final bounded pass. Confirm test filenames through
discovery before running, and record actual selected paths.

```bash
scripts/run_tests.sh tests/tui/test_transcript_panel_integration.py tests/tui/test_se_stream_effects_wire.py tests/tui/test_timer_pacer_lifecycle.py -q
```

Run new tests individually with
`scripts/run_tests.sh tests/tui/test_archive_stream_effects.py::TEST_NAME -q`,
substituting a listed name. Include that file in the final bounded command.
The terminal harness runs separately and records its own evidence.

## Verification evidence

All runtime criteria remain unverified until implementation and execution.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SEA-1-AC1 | unverified | Not implemented | Mounted archive-enabled app | Six SEA-1 tests through IO | `stream-effects-verification/archive.md`, not created | Verify immediate capture and paced projection |
| SEA-1-AC2 | unverified | Not implemented | Mounted app, fake time, capacity refusal | SEA-1 lifecycle and fallback cases | Same planned evidence | Verify ledger and subscription release |
| SEA-2-AC1 | unverified | Not implemented | Legacy LiveLine and actual engine entry point | Three SEA-2 tests | Same planned evidence | Verify suffix and commit alignment |
| SEA-3-AC1 | unverified | Not implemented | Real PTY; full recorded matrix | SEA-3 procedure and harness | `stream-effects-verification/live-terminal.md`, not created | Live smoothness, CPU, and cancellation remain unmeasured |

## Rollout and recovery

No durable-data format changes. First verify capture and source snapshots
with effects disabled, then enable pacing and one effect for acceptance.
On duplicate source ranges, a blocked capture, or stale-generation paint,
stop rollout and restore plain immediate projection by reverting the archive
adapter. Revert view-eligibility gating and preview changes together.
Preserve stored sources; no archive deletion or rewrite is a recovery step.

## Open decisions

Recommend approval of the source-offset presentation gate and plain promotion
on scroll/policy denial. Recommend an authorized update to the motion
concept's STREAM owner table and M-2/M-6 application: name archive admission,
revision gating, SER-2 input assembly, and the CURSOR/EXPRESSIVE group above.
The current table names only LiveLine. Keep SEA DRAFT until this ownership
proposal receives explicit approval; review alone does not grant it.
Approve SEA-3 targets before interpreting performance acceptance. This
draft supplies proposed behavior, not authority to amend concepts.

## Change control

Follow the [index change control](2026-10-16-streaming-text-effects-plan.md#hygiene-and-change-control).
SER owns rendering, SEP owns pacing, and SEC owns parameter normalization.
