# Streaming presentation: shared reveal library

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `cd516847074606482e3a15345056440dccc5eb17`
**Concept owners:** [Motion](../docs/motion-concept.md), STREAM owners,
M-1 through M-3, M-6, M-8, and M-9;
[streaming](../docs/streaming-concept.md), I-1 archive path and stream preview
**Addresses:** SPL-1, SPL-2; shared behavior for the stream-effects demo
**Test files:** `tests/tui/test_stream_presentation.py` (new),
`tests/tui/test_transcript_panel_integration.py`
**Estimated tests:** 10 new functions

## Summary

Extract the existing paced reveal and effect coordination into an internal
Python module. Hermes and the demo use that module so the demo exercises
production behavior. Keep durable capture and archive coordination in Hermes.
The library is internal, with no separate distribution.

## Scope and owners

The shared module is `hermes_cli/tui/stream_presentation.py`.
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

### Shared contract

The user approves the owner extension on 2026-10-24.
`docs/motion-concept.md` v0.7 names the planned coordinator under STREAM and
distinguishes reveal coordination from host policy and archive duties.
M-2, M-3, M-6, and M-8 retain their meaning. The zero-finding library review
and this owner approval close the library's approval gates. Implementation
still requires explicit authority.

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
monotonic clock, and host callbacks `before_reveal`, `on_reveal`, and
`on_failure`. The reveal callback receives the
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
| `needs_frame` | Report pending reveal, renderer demand, or cursor eligibility under `append_cursor`. A false visible-change return does not end demand. |
| `continuous` | Expose the renderer's existing `continuous_tui` value. |
| `set_open(value)` | Control cursor eligibility only. Closing the cursor does not discard pending reveal or stop an expressly retained continuous preview. |
| `begin_finish(now)` | Forward `begin_finish_tui(now)` after the last unit is revealed. Preserve renderer frame demand throughout SER-4's gradient fade. Never start finish on an arrival gap. |
| `render(buf, accent, text)` | Accept decoded visible text, without ANSI controls or a cursor. Return the renderer's sampled Rich text with its retained source styles, without cursor insertion. Preserve the renderer's pure-render contract. |
| `append_cursor(content)` | Return cursor-decorated content only when pacing and cursor are enabled and the source is open. Reuse the existing `▌` and Rich `blink` style. Never change a source offset. |
| `drop_prefix(count)` | Count decoded Python characters, as Rich `Text` does, rather than raw bytes or graphemes. Delegate retirement of already painted source to the renderer. Keep remaining reveal order and phase. |
| `close()` | Invalidate delivery, stop the pacer, discard its queue and pending references, clear effect state, and suppress the cursor. Repeated calls have no further effect. |

Expose no pacer or renderer private fields to either adapter. Add only the
read-only state required by this table. The library starts no second effect
timer. Hosts sample effects through their existing shared-clock callback;
the pacer retains its own subscription to that same clock.

Each host checks motion policy before feeding or advancing optional work.
Before every immediate or paced release, call `before_reveal()`. This host
callback checks current identity, policy, and ownership before effect
registration, visible-unit transfer, or watermark changes. On denial, the
host promotes canonical accepted content through its existing path and
returns false. The coordinator closes and returns without reveal or effect
registration. On success, the callback returns true; recheck retirement
before registering effects and calling `on_reveal`. This gate covers pacer
callbacks that run independently of host feed and effect sampling.

The host owns the single CURSOR registration. Closing a coordinator never
unregisters another source. Generation retirement invalidates queued callbacks
before releasing their handles. If the host closes during `on_reveal`, the
coordinator performs no later mutation or repaint for that retired source.
On the first exception from `before_reveal` or `on_reveal`, log the traceback,
close the coordinator, then notify `on_failure(error)` exactly once. The host
failure callback promotes accepted canonical content and releases its source
reservations and optional group through existing cleanup paths. This path
must not depend on `CharacterPacer`'s three-failure stop. If the failure
callback raises, log its traceback and re-raise; the coordinator stays closed.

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
With pacing disabled, cursor configured, source open, effect `none`, and
no pending units, require false frame demand, cursor-free output, and no
optional subscription.

SPL-1-AC3: Queue text, then close, replace, and unmount the owner. Deliver an
already queued pacer callback in each case. Require no retired callback,
pending unit, subscription leak, or reference retained by the coordinator.
Repeat close and close from `on_reveal`. Verify a mounted owner uses the
shared clock without a fallback timer. Record the targeted test command and
resource/subscription counts here. Deny motion between feed and the next
pacer callback. Require canonical promotion before any effect registration
or decorated paint, with no remaining optional subscription. Raise from
`on_reveal` after effect registration. Require exactly one failure notification,
canonical accepted content, no later reveal, and baseline reservations and
subscriptions. Also exercise failure in `before_reveal` and `on_failure`;
require traceback logs and a closed coordinator in each case.

### Tests (7)

Add these functions in `tests/tui/test_stream_presentation.py`:

- `test_spl_pacing_preserves_atomic_units_under_jitter` — prevents split units,
  order loss, and a second rate model.
- `test_spl_pacing_off_reveals_units_without_delay` — preserves immediate mode.
- `test_spl_paint_observes_registered_effect_state` — prevents stale paint.
- `test_spl_cursor_never_changes_source_offsets` — protects canonical content.
- `test_spl_retirement_rejects_stale_delivery` — prevents stale text and leaks.
- `test_spl_policy_denial_precedes_paced_release` — prevents optional work
  after policy or ownership changes between feed and delivery.
- `test_spl_first_callback_failure_promotes_canonical_text` — prevents lost
  content and retained subscriptions after a host callback fails.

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
Build `render`'s `buf` by joining retained visible units' `text.plain` in
source order. For retired units, pass `sum(len(unit.text) for unit in retired)`
to `drop_prefix`. Keep the raw `end_byte` watermark independent of these
decoded-character counts. Add no retained text copy or renderer-private read.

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
retirement preserves the remaining effect phase and source styles. Retire
a prefix with ANSI controls and a multi-codepoint grapheme; assert the exact
remaining decoded text and spans at the same sampled phase. Raw byte and
grapheme counts must fail this assertion.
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
The user requests the library-first review loop on 2026-10-24, including
the planned demo behavior. Review authorizes no implementation. Before
implementation, obtain explicit implementation authority. The owner amendment
and this spec are approved; SER-4 remains a separate dependency.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPL-R1 | SPL-1 and SPL-2; demo SDE-1 through SDE-3 compatibility | None | Review and fix the library contract against its owners and planned demo callers. | complete | Fresh reviewers return findings only; resolve findings within the project pass limit and check document consistency. | Pass 3 returns zero findings; see the review record below. The user approves the concept owner extension on 2026-10-24. |
| SPL-C1 | Shared contract owner extension | SPL-R1; user authorization on 2026-10-24 | Name the coordinator in motion concept STREAM owners and close the library approval gate. | complete | Check owner links, unchanged M-2/M-3/M-6/M-8 clauses, lifecycle headers, and catalog status. | Motion v0.7; all nine invariant clauses unchanged. Document checks pass; see the owner extension record. No fresh concept review or code change. |
| SPL-C2 | Shared contract owner extension | SPL-C1; focused review request on 2026-10-24 | Review the v0.7 extension and library boundary; fix review findings. | complete | Check host ownership against SPL-1/SPL-2, SEA-1, and demo SDE-1/SDE-2; preserve all nine motion invariants. | One LOW scope ambiguity fixed; see the focused review record below. No runtime acceptance claim. |
| SPL-T1 | SPL-1-AC1 through SPL-1-AC3 | SPL-R1, SPL-C1, STE-GF-T1; user authorization on 2026-10-24 | Extract the coordinator and its seven focused tests. | complete | Public API tests pass; SEP-1 and SER-3 contracts remain unchanged; gradient completion forwards SER-4. | [Implementation evidence](#implementation-evidence-2026-10-24): 25 shared-library cases and 13 SER-4 cases pass. The final combined run passes 479 tests without skips. |
| SPL-T2 | SPL-2-AC1, SPL-2-AC2 | SPL-T1 | Migrate the archive adapter and add its three regression tests. | complete | Mounted archive tests pass without changed source, capture, or resource semantics. | Baseline: 429 passes; final: 479 passes. All 93 mounted archive cases pass, including twelve new cases. See the implementation record and source hashes. |

Use the following targeted set once before and once after the change. Omit
the new file from the baseline because it does not exist yet. Between those
runs, run each changed test alone with its complete pytest node ID.
Apply repository resource limits before mounted test runs and record them.
Do not run the whole TUI directory.

```bash
scripts/run_tests.sh tests/tui/test_stream_presentation.py tests/tui/test_character_pacer.py tests/tui/test_timer_pacer_lifecycle.py tests/tui/test_stream_effect_rendering_contract.py tests/tui/test_transcript_panel_integration.py -q
```

## Verification evidence

The original document review established ownership without runtime acceptance.
The implementation record below supplies passing headless evidence for all
five criteria. The demo retains terminal cursor-blink acceptance.

| Criterion | Result | Tested revision and changes | Environment | Procedure | Evidence and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SPL-1-AC1 | passed | `a6afdd70d1f` plus implementation; [source hashes](stream-presentation-library-verification/results.json) | Python 3.11.13; Textual 8.2.8; Linux; injected monotonic time and real AnimationClock | Named pacing functions, individually and in the final set | Nine rate/schedule cases plus immediate mode preserve the same cluster objects, styles, raw offsets, and order; exact SEP-1 deadlines and stall bounds pass | No headless gap. |
| SPL-1-AC2 | passed | Same tested source hashes | Same environment | Named effect and cursor functions | Six effect cases prove registration before paint, pure repeated render, gradient finish demand, and continuous demand after an unchanged sample. Both cursor settings preserve raw offsets; disabled pacing retains no idle work | Actual blink remains the demo child's terminal criterion. |
| SPL-1-AC3 | passed | Same tested source hashes | Real mounted owner and shared clock | Named retirement, policy, and failure functions | Close/replacement/unmount reject queued delivery; cluster weak references expire and subscriptions return to zero. Reentrant close, first callback failure, traceback logging, failure-callback re-raise, and policy denial pass | No fallback timer in the mounted cases. |
| SPL-2-AC1 | passed | Same tested source hashes | Mounted transcript service; pacing off/on | Named capture and prefix functions | Both capture cases preserve full raw storage, completed receipts, raw-copy snapshots, archive order, and immediate flush promotion. ANSI plus combining-grapheme prefix retirement preserves exact remaining text/spans at the same sampled phase and releases its byte charge | No headless gap. |
| SPL-2-AC2 | passed | Same tested source hashes | Two overlapping admitted sources; mounted archive entry points | Named retirement matrix | Nine cases cover completion, flush, cancellation closure, scroll-away, reduced motion between feed and callback, capacity refusal, replacement, real panel unmount, and callback failure. One CURSOR registration spans both sources; retirement releases charges and optional work without losing raw source | Full repository and terminal demo checks are excluded below. |

## Rollout and recovery

This change adds no deployment or durable-data migration. Migrate the archive
in a separate commit from the coordinator. If archive checks regress, revert
the adapter migration and retain the prior archive path. Do not replace it
with the demo or alter capture deadlines. A later demo migration must remain
independently reversible.

## Open decisions

None for this library. The review ends with zero findings, and the user
approves the motion concept owner extension on 2026-10-24. This spec is
APPROVED; implementation is not started and acceptance remains unverified.
A separate published library is excluded. Existing defaults and fallback
differences retain their current owners; cleanup needs a separate decision.

## Change control

Review findings and implementation evidence update this spec. Approval does
not authorize implementation. Relevant implementation changes invalidate
the corresponding criterion evidence until its checks run again.

## Review record

The 2026-10-24 request starts a library-first review loop against base
`deafaf3dc59`. Each pass uses a fresh reviewer without conversation history.
Reviewers return findings only. The current session fixes HIGH, then MEDIUM,
then LOW findings. The initial allowance is ten passes across this scope.

The review includes the demo's planned input, pacing, cursor, virtual clock,
completion, continuous preview, and export contracts. SER-4 remains the
gradient fade owner. The demo and rendering drafts are read-only dependencies
in this loop. No concept, production code, or test edits are authorized.
All runtime criteria remain unverified. Baseline, focused, final pytest,
and real-terminal checks are excluded from this document-only review.

| Pass | Reviewed revision | Findings and disposition | Library line count | Next action |
| --- | --- | --- | --- | --- |
| 1 | `deafaf3dc59`, contract before review tracking | 1 HIGH, 2 MEDIUM, 0 LOW; all fixed, none rejected | 283 reviewed; 340 after fixes | Fresh pass 2 checks the revised contract and planned demo compatibility. |
| 2 | `deafaf3dc59` plus pass 1 library fixes and tracking | 1 HIGH, 0 MEDIUM, 0 LOW; fixed, none rejected | 340 reviewed; 348 after fixes | Fresh pass 3 checks cursor demand and the shared contracts. |
| 3 | `deafaf3dc59` plus pass 2 library fixes and tracking | 0 HIGH, 0 MEDIUM, 0 LOW; no fixes | 348 reviewed | Loop ends; concept amendment approval remains separate. |

Pass 1 fixes add a host pre-release policy gate, define decoded geometry
for render and prefix retirement, and provide first-failure host notification.
The tests cover denial between admission and pacing, ANSI/grapheme prefix
retirement, and callback failure cleanup. No concept or dependency changes.

Pass 2 makes cursor frame demand reference `append_cursor` eligibility.
The cursor test also checks pacing disabled with cursor configuration still
enabled, so an open source cannot retain idle work without a visible cursor.

The finding counts fall from 3 to 1 to 0; no split or further pass is needed.
The library covers planned demo behavior without taking ownership of demo
controls, arrival scheduling, pause/scale, completion policy, loop holds,
configuration export, or terminal acceptance. The demo and SER-4 still need
their own reviews. Passing library review does not approve those drafts.

Document verification at `2026-10-24T04:00:51Z` uses Python 3.13.11 on Linux
against `deafaf3dc59` plus the library review diff. A `pathlib`/`re` check
resolves seven local Markdown links, matches all five criterion/evidence
pairs, counts ten unique test names, and checks three unique task-ID cells.
The check confirms DRAFT, not-started implementation, and unverified
acceptance. `git diff --check --` for this spec passes. Final tracking edits
change no reviewed behavior. Runtime baseline, individual, final pytest, and
terminal checks are skipped because this task changes only the spec.

Pre-commit hygiene: skill updates are skipped because this review implements
no API or TUI behavior. Project memory is skipped because the spec and git
history retain all decisions. Feedback, user, and reference memory updates
are skipped because the review adds no lasting correction, preference, or
external pointer. No dependency, concept, code, or test file changes.

## Owner extension record

On 2026-10-24 the user instructs "extend" after the library review.
Motion concept v0.7 names the planned coordinator and preserves the reviewed
library boundary. This approval closes the owner gate and makes the library
APPROVED. Implementation remains not started; all acceptance remains
unverified. The demo and SER-4 retain their separate review requirements.

At extension time, the concept lacked a fresh review. A focused review of the
extension and library boundary was recommended. That request started no review loop.
The existing three-pass library review remains valid because the extension
changes no library requirement or existing motion invariant.

Document checks at `2026-10-24T04:06:03Z`, using Python 3.13.11 on Linux,
compare all nine invariant clauses with `93a54fee4f0` and find no change.
`pathlib`/`re` checks resolve ten local links across the concept and library,
match five criterion/evidence pairs, and count ten test names. A heading
search verifies the new SEA-1 anchor; the catalog row matches APPROVED.
The concept retains its historical `DRAFT (REVIEWED)` status and labels the
new owner as planned. `git diff --check --` for the three changed files passes.
Final tracking edits record this evidence without changing the contract.

Runtime baseline, individual tests, final tests, and terminal checks are
skipped for this document-only extension. Skill updates are skipped because
no API or TUI behavior is implemented. Memory updates are skipped because
the concept, spec, and git history contain the decisions and evidence.

### Focused concept review (2026-10-24)

The user requests one focused review, then instructs the session to fix its
remarks. This pass reviews motion v0.7 at `aa88b1b6c1d`: the STREAM owner
row, shared coordinator extension, archive group boundary, and changelog.
It checks compatibility with M-1 through M-9, SPL-1/SPL-2, SEA-1, and demo
SDE-1/SDE-2. It starts no review loop and reviews no other motion amendment.

Findings: 0 HIGH, 0 MEDIUM, 1 LOW. The LOW finding concerns
`docs/motion-concept.md:91`: "other CURSOR callers only query policy" does
not state the application boundary. Demo SDE-1 defines a separate demo-owned
policy service and registration. The fix scopes the archive rule to the
Hermes app's policy service and cites SDE-1 for the separate demo group.
No finding is rejected; no finding remains unresolved. The correction
changes no library requirement, motion invariant, or approval state.
The concept has 206 lines before the fix and 210 lines after the fix.

Document verification on 2026-10-24 uses Python 3.13.11 on Linux against
`aa88b1b6c1d` plus this review diff. The first check stopped because its task
count assertion expected six IDs; inspection found five unique IDs. After
correcting that expectation, the final check verifies all nine invariant clauses
are unchanged, ten local links and anchors resolve, five criteria retain
unverified evidence, ten test names remain, and five task IDs are unique.
`git diff --check` passes for both changed documents.

Runtime baseline, individual tests, final tests, and terminal checks are
skipped because this review changes only documentation. All five library
acceptance criteria remain unverified. Skill updates are skipped because
no API or TUI behavior is implemented. Memory updates are skipped because
the documents and git history retain the finding, decision, and evidence.

## Implementation evidence (2026-10-24)

The user authorizes implementation after the SER-4 review loop. The new
`StreamPresentation` coordinates finalized cluster delivery, effect sampling,
cursor output, and retirement. `ArchivePresentation` keeps capture, receipts,
source watermarks, eligibility, visible units, and resource reservations.
It constructs the coordinator with the existing setting readers and promotes
immediately on the existing archive boundaries. No dependency or durable-data
migration is added. Revert the coordinator and adapter migration together
to recover the previous presentation path; archive source data needs no change.

The tested base is `a6afdd70d1f` plus the implementation diff. The
[result manifest](stream-presentation-library-verification/results.json)
records exact Git blob hashes for all changed Python sources and tests,
environment, limits, per-file counts, and excluded checks. Python 3.11.13
and Textual 8.2.8 run on Linux. The baseline passes 429 tests across nine
files. The final run passes 479 tests across ten files, with zero failures
and zero skips. The new file contributes 25 cases, SER-4 contributes 13,
and the archive contributes twelve. The final mounted archive file passes
93 cases in 217.80 seconds.

Both runs execute the union of this spec's and SER-4's bounded targets.
Each file runs serially through `scripts/run_tests.sh` with
`HERMES_TEST_WORKERS=1`, `-q`, and a stage/file-specific `--junitxml` path
under `specs/stream-presentation-library-verification/`. The new library
test file is absent from the baseline only. Before the final run, each of
the thirteen new test functions runs alone with its full pytest node ID;
the changed SEC-1 forwarding function also runs alone.

The cgroup uses `CPUQuota=100%`, `MemoryMax=4G`, `MemorySwapMax=0`,
`Nice=15`, `IOWeight=10`, and `TasksMax=96`. Preflight reads verify
`cpu.max=100000 100000`, `memory.max=4294967296`, and `memory.swap.max=0`.
Live baseline/final reads report zero cgroup swap usage. Desktop capacity
checks find 28 CPUs and 12,635 MiB available RAM before the run. Existing
pytest timeouts stay at 30 seconds. Limits establish the test process bounds;
they do not prove desktop responsiveness or a runtime improvement.

The pacing schedule matrix uses 30, 60, and 120 cps with regular 1/30-second
frames, repeating 20/40/40-ms jitter, and a schedule containing a one-second
stall. The deadline model matches every release count; stall batches obey
SEP-1's bound. Units include split combining accents, joined emoji, split SGR,
OSC links, and a control-only final range. The same objects reach the host.

Mounted retirement creates two admitted sources with real writer receipts
and presents them through `set_live_tail`. Completion, flush, and
cancellation exercise their shared closed-source boundary; the separate
capture cases exercise real `flush_output`. Reduced motion changes before
queued pacer delivery. Capacity pressure fills the ledger before admitting
each extra byte to optional presentation. Replacement changes the turn
identity; actual panel removal exercises unmount. Callback failure logs a
traceback, promotes both sources, and retains their raw storage.
Painted-prefix verification invokes
the mounted adapter's handoff with ANSI bytes and a combining grapheme;
byte or grapheme counts cannot satisfy the exact decoded suffix assertion.

Initial launcher attempts run no tests because systemd changes the working
directory and expands shell variables. The corrected launcher sets the
repository directory and `--expand-environment=no`. Focused test corrections
remove invalid assumptions about Rich span segmentation, scramble glyphs,
the first continuous-effect sample, and projected-only copy. Corrected
individual tests and the final run pass. Failed logs remain local; the
committed manifest contains no host paths, hostnames, credentials, or raw logs.

The default full suite is not run because the repository requires targeted
Textual checks. Terminal cursor blink and demo visuals remain child-owned
and unverified here. The demo and legacy consumers are not migrated.
SER-4's original SER-3/SEC-1 contracts pass their affected bounded tests;
unrelated shimmer and SER-2 amendments retain their own approval states.

Pre-commit hygiene updates the canonical `tui-development` skill with the
new API, ownership, failure, prefix-retirement, and test-launch details.
`agents-links check` passes. Motion owner labels and the library catalog
status receive factual updates; the motion invariant clauses do not change.
Project, feedback, user, and reference memory updates are skipped because
the code, specs, skill, and Git history retain all new facts and decisions.
No new fact needs a memory index or mirror update. The existing silent
catch in `stream_effects.py::_get_accent_hex` remains outside this change.

Final document checks resolve 49 local link paths, match all five SPL and
both SER-4 criteria with passing evidence, and verify the completed task
states. All nine motion invariant clauses match `a6afdd70d1f` exactly.
`git diff --check` passes. Source and test changes stop before the final
test run; later changes update documentation and evidence only.
