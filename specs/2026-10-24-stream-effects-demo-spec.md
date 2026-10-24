# Stream-effects demo: production presentation and completion

**Status:** IMPLEMENTED
**Implementation:** complete
**Acceptance:** passed
**Date:** 2026-10-24
**Branch base:** `dev`
**Source revision:** `cd516847074606482e3a15345056440dccc5eb17`
**Concept owners:** [Motion](../docs/motion-concept.md), M-1 through M-3,
M-6, M-8, M-9, and STREAM owners;
[streaming](../docs/streaming-concept.md), I-1 stream preview
**Addresses:** SDE-1, SDE-2, SDE-3; missing pacing/cursor and completion bugs
**Test file:** `tests/tui/test_demo_stream_effects.py` (new)
**Estimated tests:** 10 pytest functions and one real-terminal procedure

## Summary

Make the demo show Hermes's typewriter reveal, cursor, and buffered pacing.
Distinguish arrivals from visible reveal. Finish `flash` and `gradient_tail`
with readable final text, and keep continuous previews from restarting
during a sweep. Reuse production presentation behavior through the
[internal library](2026-10-24-stream-presentation-library-spec.md).

## Scope and owners

Change `scripts/demo_stream_effects.py` and its targeted tests after approval.
The library child owns shared coordination and archive migration. This child
owns demo input, controls, lifecycle, export, and terminal acceptance.
It adds no model/provider connection, archive, history window, Markdown
renderer, tool block, skin picker, or scroll-smoothing engine.

The [CHROME demo index](2026-10-24-chrome-motion-demo-spec.md) links separate
specs for optional nameplate/spinner/status and thinking previews in this
same demo app. CMD-1 owns the opt-in mode's real-time control exception;
SDE-1's virtual-time pause/scale contract applies without CHROME enabled.
SDE-2/SDE-3 retain STREAM completion and export in both modes. CHROME review,
host dependencies, and acceptance remain separate from this child's review.

"Smooth streaming" here means buffered reveal using the existing
`CharacterPacer` and `AnimationClock`, with SEP-1's bounded catch-up.
The demo must label its output as a text-presentation preview. It must not
claim complete Hermes transcript or performance parity.

The [rendering spec](2026-10-16-stream-effects-rendering-spec.md),
SER-3-AC3 through SER-3-AC5, retains the shimmer arrival-jump fix.
This draft references that work and does not duplicate its algorithm or tasks.
That spec's SER-4 owns the multi-frame gradient finish API and timing.
The [archive spec](2026-10-16-stream-effects-archive-spec.md), SEA-3,
retains combined production performance acceptance.

## SDE-1 — Separate arrival controls from production reveal controls

### Problem

At the source revision, `scripts/demo_stream_effects.py:251–258` appends
every arrival directly to the renderer. Lines 352–358 expose arrivals and
clock scaling, but no typewriter or cursor controls. Lines 385–386 install
an independent 30-Hz frame timer. Lines 416–423 export only effect settings.
The demo cannot show buffered reveal or its relationship to arrivals.

### Fix

Give each pane one `StreamPresentationInput` and one shared-library
coordinator. Each pane uses its own input decoder and bounded ledger.
Use the existing ledger defaults and capacity exception; add no new capacity
constant. Keep decoded units, source styles, and raw source offsets intact.
Call `finish()` when arrivals end, before waiting for queued reveal. This
releases the provisional final grapheme and any final control-only range.
Never split or reassemble ANSI with a demo-local parser.

The immutable selected source and an accepted raw-character prefix watermark
own required content. Accept each complete scheduled arrival before optional
assembly; the watermark includes a chunk whose optional assembly later fails.
Use a dedicated required-content ledger with the existing production defaults
for source, canonical workspace, and decoder headroom; optional panes retain
their separate bounded ledgers. Before accepting a source replacement, validate
the complete source through `StreamPresentationInput` with that required
workspace reserved. Release validation units and close its input. If source
reservation or validation refuses capacity, reject the replacement visibly
before acceptance and retain the previous source. Keep required workspace
reserved so optional work cannot consume canonical reconstruction capacity.
Optional decoder or presentation refusal must not discard accepted source.
Close the affected input and coordinator, release their optional reservations,
and rebuild the accepted prefix with a fresh `StreamPresentationInput` in the
reserved required workspace. Feed the raw prefix, collect returned units, call
`finish()`, join their styled text, then close the input and release temporary
units. The validated source and reserved headroom make this independent of
optional capacity refusal. Preserve final newlines and suppress incomplete
controls exactly as this owner does. This fallback owns no parser or effect.
Later arrivals
advance the same watermark and repaint the canonical accepted prefix without
restarting optional work. Normal completion builds canonical output from
retained units; refusal uses the authoritative raw prefix because a failed
`feed()` can have consumed units it never returned. Control the fixture's ANSI
input and require exact source styles through refusal and later arrivals.

Initialize typewriter settings through the same `_typewriter_*` readers
that production uses. Keep effect normalization through SEC-1's owner.
Add local controls for `terminal.typewriter.enabled`, `speed`,
`burst_threshold`, and `cursor`. These controls affect every comparison pane.
Use production integer resolution: accept nonnegative finite speed and resolve
it with `int(round(speed))`, as the archive adapter does. A resolved zero
means immediate reveal; a resolved positive value means paced reveal. Export
the resolved value. The burst threshold is an integer of at least one.
Reject negative/nonfinite speed and invalid thresholds without changing the
last accepted setting. Preserve existing valid CLI options and effect controls.

Keep token arrivals per second independent of typewriter characters per
second. Keep the existing effect `speed` setting and explain that it controls
terminal-mode arrival delay, with no TUI reveal-rate effect. Remove its
current arrival multiplier from the TUI demonstration. TUI arrival interval
is `1 / tps` in virtual time. Export `speed` under `stream_effect` only as
that existing setting; never use it as the typewriter speed.

Use one app-owned `AnimationClock` under `FRAME_POLICY`; attach it as
`_anim_clock` so the real pacer uses it. One tracked app timer calls the
clock's `frame()` method. Admit due arrivals immediately before calling `clock.frame()` in that driver.
Pacing and effect callbacks subscribe to the shared clock. Do not copy its
frequency into a literal or replay missed frames. Admission precedes even
projection work deferred from the previous frame. Coalesce paint after
`clock.frame()` so all panes see the same arrival history and sampled time.

Retain the demo's monotonic virtual clock. Clock scale applies to arrivals,
pacer deadlines, effects, and loop holds together. Pause freezes that clock
and suppresses all three forms of progress. Remove the `min(0.1, delta)`
time discard; account for elapsed time, then let the existing pacer and
renderer owners handle late samples. Resume rebases the wall-clock sample
so paused time creates no overdue credit. Never read time inside rendering.

Expose arrived raw units, revealed clusters, pending clusters, and lifecycle
state in the status display. Label counts by unit; do not call tokens
characters. All comparison panes receive the same source chunks and times.

Use one demo-owned `MotionService` CURSOR registration across all panes.
Route the reduced-motion control through `set_reduced_motion`; do not read
reduced-motion environment variables separately. For initial admission, query M-2's `CURSOR`/`EXPRESSIVE` gate before
registering. Once this demo owns the registration, retain that admission
instead of re-querying against its own budget entry. Follow the archive
adapter's `ArchivePresentation._allowed` rule: check reduced motion and
mounted visibility before every feed, reveal, and sample; retained ownership
satisfies the budget admission check. Release ownership on completion or
retirement. New runs query admission again. On denial, reveal accepted text immediately without decoration
or cursor, stop optional subscriptions, and release the group. Turning motion
back on affects a new run; it never replays the promoted run. The arrival
scheduler remains active because source delivery is required work.

### Acceptance criteria

SDE-1-AC1: Through the mounted demo, feed the same timestamped chunk schedule
to `none`, one finite effect, and shimmer. Toggle typewriter and cursor,
then run at 30 and 120 cps with arrivals faster and slower than reveal.
Include projection work deferred from the preceding frame and assert that
all due arrivals reach every pane before any pacer callback runs.
Require identical accepted source across panes, SEP-1's ordered reveal,
independent arrival and reveal rates, and cursor behavior through the shared
library. Inspect public counters and rendered output. Record the targeted
command and Python/Textual versions here.

SDE-1-AC2: Feed split SGR, OSC links, combining accents, and emoji sequences
through the mounted demo, including a final single grapheme without newline.
End arrivals and drain reveal. Require no missing suffix, visible escape,
split cluster, or changed source style. Pause with pending text, advance wall
time by one second, and resume. Require unchanged paused output and no
paused-time catch-up. Vary scale and require all deadlines to use virtual
time. Record exact clock schedules and observed output here.

SDE-1-AC3: Through demo controls, deny motion with pending text and then
re-enable it. At budget one, pace multiple panes before denial; require continued reveal
and exactly one registration. Then deny through reduced motion. Require
immediate canonical presentation, no cursor or effect demand, one registration
at most across panes, and no replay on re-enable. Force an optional decoder
capacity failure after that chunk has emitted units internally, then admit
another chunk. Require exact styled canonical output for the complete accepted
prefix and later arrival, with released optional reservations. Include an
accepted prefix ending in a newline, refusal during split SGR/OSC controls,
and subsequent control continuation; preserve line boundaries and styles
without visible escape fragments.
Rebuild, restart, and quit repeatedly. Require closed inputs, retired
callbacks, stopped timers, and baseline ledger/group counts. Record counts
and failures here.

### Tests (4)

Add these mounted tests to `tests/tui/test_demo_stream_effects.py`:

- `test_sde_arrival_rate_does_not_set_reveal_rate` — proves pacing independence.
- `test_sde_final_input_keeps_clusters_and_ansi_complete` — protects the suffix.
- `test_sde_pause_and_scale_share_one_virtual_clock` — prevents pause jumps.
- `test_sde_policy_and_rebuild_retire_optional_work` — prevents leaks and replay.

## SDE-2 — Finalize input-only effects and retain continuous previews

### Problem

At `scripts/demo_stream_effects.py:563–576`, the demo treats an empty finite
work queue as completion and restarts after 2.5 seconds. Continuous effects
are excluded from `busy`, so looping can cut off shimmer or breathe.

`hermes_cli/stream_effects.py:276–281` styles the latest token for `flash`
and the last `length` characters for `gradient_tail`. Both are input-only:
`needs_frame_tui()` is false. `settle_tui()` at line 246 clears finite
records but retains those styles. The demo never performs a final canonical
repaint, leaving the last highlight visible while reporting `settled`.

### Fix

Use the lifecycle table below as this child's sole completion policy.
"Canonical" means decoded source text with its source styles, including
ANSI styles, without effect spans or the cursor. The text color remains the
base foreground. Build normal canonical output from retained input units;
SDE-1 owns canonical reconstruction after optional capacity refusal. Never blank the pane to remove decoration.

Keep the coordinator's effect active while reveal is pending. For `flash`,
paint the last released unit with its effect for the current frame, then
force canonical output on the next shared frame after the queue drains.

For `gradient_tail`, call the coordinator's `begin_finish(now)` after the
final assembled unit is revealed. Keep advancing and painting the existing
tail through SER-4's elapsed-time fade. The existing `settle_frames` field,
extended to this effect by SER-4, controls that finish duration. Expose and
export it through the schema. Do not replace this fade with one canonical
repaint or start the loop hold during the fade. At its endpoint, force the
exact canonical repaint, close the coordinator, and release optional work.
Pause and clock scale affect the finish deadline through the same virtual
clock as reveal. Policy denial completes without optional fade.

| Condition | State and visible result | Automatic restart |
| --- | --- | --- |
| Arrivals remain | `receiving`; reveal may also be pending | Never |
| Arrivals end; decoded units remain queued | `revealing`; continue the configured pacer and effects | Never |
| Reveal drains; effect `none` | `complete`; canonical text, no cursor | If looping is enabled, after the existing 2.5-second hold |
| Reveal drains; `flash` | `finalizing` for the last decorated frame, then `complete` with canonical text | Only after canonical repaint and the hold |
| Reveal drains; `gradient_tail` | `finishing`; sample and repaint SER-4's fade until its deadline, then `complete` with canonical text | Only after the entire fade, canonical repaint, and the hold |
| Reveal drains; finite timed effect reports demand | `settling`; cursor off, retain the sampled effect | Never while demand remains |
| Finite timed effect settles | Force canonical repaint; `complete` | If enabled, after the hold |
| Reveal drains; continuous effect with nonempty source | `previewing`; cursor off, keep continuous motion until explicit restart, config rebuild, policy denial, or quit | Never, including in mixed comparison grids |
| Empty source | `complete`; empty canonical pane, no motion or cursor | Disable automatic repeat for this run to avoid empty restart cycles |
| Policy denial or capacity refusal | `complete`; canonical accepted text, visible reason, no optional work | Use the hold only after arrivals end; motion stays disabled for this run |

In a mixed grid, start the loop hold only when every pane is `complete`.
A continuous pane prevents automatic restart for the whole comparison.
Show a hint explaining that continuous previews need explicit restart.
Do not infer completion from `advance_tui()` returning false or from registry
membership alone. Use queue state, explicit input end, and renderer demand.

Burst queues all remaining source arrivals immediately; it does not disable
typewriter pacing. If that input crosses the configured threshold, use the
existing immediate canonical promotion behavior and report the reason.
Config changes rebuild and restart all panes together. Changes to target
selection or colors repaint without restarting. Every restart closes the
old input and coordinator before creating new ones; reset loop deadlines.

### Acceptance criteria

SDE-2-AC1: In the mounted demo with looping disabled, finish a nonempty reply
with `flash` and `gradient_tail`, both with pacing off and on. For flash,
inspect the last reveal frame and next frame. For gradient tail with positive
finish duration, inspect the last reveal frame, at least three intermediate
samples, and the endpoint. Require the SER-4 fade, retained frame demand
during it, and no loop/restart before it ends. Pause halfway and require no
fade progress until resume. Both effects finish with exact canonical
text/styles, cursor removal, `complete`, and zero optional frame demand.
Advance ten seconds with looping disabled and require stable output. Repeat
with ANSI-colored source and zero finish duration. Record times, frame
samples, and test results here.

SDE-2-AC2: Run a finite timed effect, shimmer, and breathe separately and in
a mixed grid with looping enabled. Require no restart before finite settling;
finite-only grids restart after the hold. Continuous and mixed grids remain
`previewing` for at least two existing renderer cycles and never restart
automatically. Record source index and run generation across those samples.
Use the renderer owner's cycle definition; add no duplicate period constant.
The shimmer owner's SER-3 criteria must pass before claiming its visual motion
is corrected. Record its independent result here by reference.

SDE-2-AC3: Through demo actions, exercise empty source, final newline, burst
below/above threshold, explicit restart, repeated config rebuild, and quit.
Require the table's state/output, one finalization per run, no queued old-run
paint, and no retained optional subscriptions or reservations. Record the
exact fixtures and lifecycle observations here.

### Tests (4)

Add these functions to the demo test file:

- `test_sde_input_only_effects_finish_with_source_styles` — removes stale highlights.
- `test_sde_finite_effects_settle_before_loop_hold` — prevents early restart.
- `test_sde_continuous_grid_requires_explicit_restart` — preserves full sweeps.
- `test_sde_run_retirement_cannot_paint_old_text` — covers burst and run lifetime.

## SDE-3 — Export usable settings and verify the visible demonstration

### Problem

The existing YAML at `scripts/demo_stream_effects.py:416–423` omits typewriter
settings. A user cannot reproduce a combined reveal/cursor/effect preview
from its export. Headless frames cannot prove cursor blink or terminal
appearance during streaming.

### Fix

Export the selected effect under `terminal.stream_effect` and all four
resolved typewriter controls under `terminal.typewriter`. Retain schema-owned
effect keys only. Omit demo arrival rate, virtual clock scale, pause, presets,
loop state, reduced-motion overrides, and experimental policy constants.
Label policy controls as experiments and identify changes that are not
exported. Never write the user's config file. Clipboard export remains an
explicit action.

Document the two rates, continuous preview behavior, completion states, and
keyboard controls in the script's help/docstring. Existing pause, restart,
burst, selection, and copy bindings remain available outside focused inputs.
Keep keyboard editing in inputs functional. Treat copy as config export,
not a claim about production raw-source copy or transcript persistence.

### Acceptance criteria

SDE-3-AC1: Set every typewriter control and effect parameters through mounted
controls, including negative/nonfinite speed and invalid threshold. Include speeds
`0.25`, `0.75`, and `30.5`; require resolved rates `0`, `1`, and `30`
respectively, with immediate reveal at zero. Copy YAML, parse it,
and normalize the effect through SEC-1. Require the last valid settings,
correct nesting, and no demo-only keys or persistent config writes. Load the
exported terminal settings through the production readers in an isolated
test configuration. Require equal resolved options, with environment overrides
controlled by the fixture. Record the test command here.

SDE-3-AC2: In a real PTY, run the demo with `none`, `flash`, `gradient_tail`,
one finite timed effect, shimmer, and breathe. Exercise pacing off/on,
cursor off/on, a line burst, pause/resume, Unicode, resize, loop, and quit.
Require readable output, visible blink only while reveal is open, stable
completed input-only effects, uncut continuous previews, and restored terminal
input after exit. Record OS, terminal, Textual version, dimensions before
and after resize, settings, commands, and recordings. Mark each unobserved
case unverified. This check does not replace SEA-3 or prove performance.

### Tests (3)

Use the following checks; the terminal procedure is separate from pytest:

- `test_sde_export_resolves_to_preview_settings` — makes copied config usable.
- `test_sde_invalid_reveal_controls_keep_last_valid_values` — prevents bad rates.
- `verify_sde_terminal_presentation_matrix` — records real cursor, resize,
  continuous motion, and clean exit through the criterion above.

## Implementation order

This table owns demo execution. Drafting authorizes no implementation.
The library's tasks remain in its own spec. The shimmer amendment retains
its existing STE-SH tasks in the original series plan.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| SDE-T1 | SDE-1-AC1 through SDE-1-AC3 | SPL-T2; approval and implementation authority | Connect production input/reveal, clock, policy, and controls. | complete | Four mounted tests prove rates, input completeness, pause, and cleanup. | [STREAM evidence](stream-demo-verification/SUMMARY.md): baseline 324; combined final 346; strengthened focused cases pass. Real-terminal matrix and cleanup pass. |
| SDE-T2 | SDE-2-AC1 through SDE-2-AC3 | SDE-T1, STE-GF-T1 | Add gradient finish-phase integration, final canonical repaint, and explicit continuous-preview lifecycle. | complete | Four lifecycle tests satisfy the completion table, including intermediate fade frames. | [STREAM evidence](stream-demo-verification/SUMMARY.md): baseline 324; combined final 346; strengthened focused cases pass. Real-terminal matrix and cleanup pass. |
| SDE-T3 | SDE-3-AC1 | SDE-T1 | Export resolved typewriter settings and document controls. | complete | Export and invalid-input tests pass through production readers. | [STREAM evidence](stream-demo-verification/SUMMARY.md): baseline 324; combined final 346; strengthened focused cases pass. Real-terminal matrix and cleanup pass. |
| SDE-T4 | SDE-3-AC2; integration of all child criteria | SDE-T2, SDE-T3; STE-SH-T1 for corrected shimmer | Run targeted final verification and the terminal matrix. | complete | Named tests and observed terminal cases pass, with every gap explicit. | [STREAM evidence](stream-demo-verification/SUMMARY.md): baseline 324; combined final 346; strengthened focused cases pass. Real-terminal matrix and cleanup pass. |

Before changes, run the existing relevant library/renderer/pacer checks named
in the library child and record a demo completion baseline. After changes,
include this command in the final targeted pass. Run each new test alone
between baseline and final passes using its full node ID. Apply repository
resource limits, record effective limits, and keep one worker. The new demo
test file has no unchanged-code baseline because it does not exist yet.

```bash
scripts/run_tests.sh tests/tui/test_demo_stream_effects.py -q
```

## Implementation preparation — 2026-10-24

The user first requests a single review, then explicitly requests a review
loop until zero issues before implementation on 2026-10-24.
CHROME host task CMD-T1 remains blocked on SDE-T4. Review changes only this
specification and its tracking records; runtime acceptance remains unverified.

| Task ID | Owner | Depends on | Bounded change | State | Verification | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| SDE-R1 | SDE-1 through SDE-3 and shared integration contracts | User request on 2026-10-24 | Review with fresh reviewers; fix findings in severity order. | complete | Fix all findings; apply the user's no-HIGH/MEDIUM stop instruction after pass 5. | Pass 5 finds 0 HIGH, 0 MEDIUM, and 1 LOW issue. Remove the duplicated finding count; approve with no unresolved issue. No pass 6. |

### Review loop record

At `e08a94363b6`, the fresh reviewer finds one HIGH rate mismatch and one
MEDIUM scheduling ambiguity. The fixes define production integer rate
resolution and move required admission before the shared frame call.
SDE-3-AC1 covers fractional inputs; SDE-1-AC1 covers deferred projections.
Source checks confirm the archive adapter uses `int(round(1 / delay))`
and the clock runs projection work before decoration. Both findings are
fixed; none is rejected. The user then requests a loop. Pass 2 finds one HIGH partial-feed capacity
gap and one MEDIUM self-budget denial. SDE-1 now owns the raw accepted prefix,
canonical fallback after partial failure, and existing-owner admission rules.
SDE-1-AC3 verifies subsequent arrivals and budget-one multi-pane pacing.
No finding is rejected. Pass 1 has 2 issues; pass 2 has 2 issues. Both passes
cover the same bounded demo owner; splitting would separate its admission
from required-content fallback. Keep that boundary together. The spec stays
DRAFT for pass 4. Pass 3 finds one HIGH fallback decoder mismatch: Rich's
shortcut drops a final newline and exposes an incomplete CSI prefix. The fix
uses the production assembler for validated required-content reconstruction,
with reserved headroom independent of optional pane ledgers. SDE-1-AC3 adds
split-control continuation and newline refusal cases. No finding is rejected.
The issue count falls from 2 to 1; the existing scope remains reviewable.
Pass 4 finds one LOW stale tracking entry. SDE-R1 now records the current
pass. No finding is rejected. The issue count remains 1 and concerns only
tracking; no scope split resolves that stale reference. Pass 5 checks the
current contract. Pass 5 finds 0 HIGH, 0 MEDIUM, and 1 LOW issue: a duplicated
finding count is stale. Remove that count instead of maintaining another
copy. The user directs approval after fixing LOW issues when no HIGH or
MEDIUM issue remains and prohibits pass 6. All findings are fixed; none is
rejected. The spec is APPROVED. Runtime acceptance remains unverified.

## Verification evidence

Draft inspection identifies the missing paths; it does not prove acceptance.
The baseline below confirms retained decoration after `settle_tui`.
Runtime corrections, proposed tests, review, and terminal appearance remain
unverified. Docs-only drafting skips baseline/final pytest runs.

| Criterion | Result | Tested revision and changes | Environment | Procedure | Evidence and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SDE-1-AC1 | unverified | No implementation | Not run | Mounted rate/cursor matrix | No runtime evidence | Implement after approval. |
| SDE-1-AC2 | unverified | No implementation | Not run | Split-input and virtual-clock tests | No runtime evidence | Record exact schedules. |
| SDE-1-AC3 | unverified | No implementation | Not run | Policy/rebuild retirement | No runtime evidence | Record resource counts. |
| SDE-2-AC1 | unverified | Baseline `cd516847074`; code unchanged | Python 3.11.13; injected time | Baseline command below | `flash`: 1 span before/after settle; `gradient_tail`: 14 before/after; both report no frame demand | Verify demo final repaint after implementation. |
| SDE-2-AC2 | unverified | No implementation | Not run | Finite/continuous/mixed lifecycle | Source inspection only | Run lifecycle tests and reference SER-3 evidence. |
| SDE-2-AC3 | unverified | No implementation | Not run | Retirement event matrix | No runtime evidence | Record every event result. |
| SDE-3-AC1 | unverified | No implementation | Not run | Export through production readers | No runtime evidence | Run isolated config tests. |
| SDE-3-AC2 | unverified | No implementation | Not run | Real PTY matrix | No terminal evidence | Record every required case. |

Run this baseline from the repository root:

```bash
PYTHONDONTWRITEBYTECODE=1 venv/bin/python - <<'PY'
from hermes_cli.stream_effects import make_stream_effect
for kind in ('flash', 'gradient_tail'):
    effect = make_stream_effect({'enabled': kind}, clock=lambda: 0.0)
    effect.register_token_tui('Finished reply')
    before = effect.render_tui('Finished reply', '#ff0000', '#cccccc')
    effect.settle_tui()
    after = effect.render_tui('Finished reply', '#ff0000', '#cccccc')
    print(kind, effect.needs_frame_tui(), len(before.spans), len(after.spans))
PY
```

## Rollout and recovery

This developer demo changes no durable data or deployment. Keep library,
production adapter, and demo changes independently reversible. If demo checks
fail, retain the prior demo while preserving accepted production behavior.
Do not write persistent settings or relax production performance thresholds.

## Open decisions

The proposed reading of "do not finish properly" is retained highlighting
after the source finishes. SDE-2 defines canonical final output for that case.
The user corrects the initial one-repaint gradient proposal on 2026-10-24.
Gradient completion now references SER-4's multi-frame fade; flash retains
next-frame canonical completion. The review confirms the duration owner and the continuous-preview restart
contract; later passes verify the revised fallback and admission boundary.

The shared-library owner amendment requires approval under the library spec.
No concept document changes during drafting. The user requests a review loop and implementation after approval on
2026-10-24. The review findings are resolved; the user authorizes approval after pass 5
without another pass when no HIGH or MEDIUM issue remains.

## Change control

Keep requirement and task ownership in these two children. Reference the
existing shimmer and performance owners. Record changed criteria and stale
evidence after later edits; approval and implementation remain separate.

## Implementation evidence — 2026-10-24

The user resumes with “continue handover”. SDE-T1 through SDE-T4 are complete.
The [verification report](stream-demo-verification/SUMMARY.md) maps all eight
criteria to passing evidence and states the terminal font exclusion.
The result manifest owns source hashes, environment, limits, and test counts.
CHROME and thinking acceptance remain outside this result.

### SDE-F1 — Pane replacement readiness

The user reports `AttributeError: 'NoneType' object has no attribute 'resize'`
from `EffectPane.feed` on 2026-10-24. The frame driver can admit arrivals
after `rebuild` replaces the pane list but before deferred `restart` creates
their inputs and reservations. Earlier scoped acceptance misses this interval.

| Task ID | Criterion | Depends on | Bounded change | State | Verification and expected result | Evidence or next action |
| --- | --- | --- | --- | --- | --- | --- |
| SDE-F1 | SDE-1-AC3; SDE-2-AC3 | User error report and fix instruction | Gate arrival admission until every replacement pane is mounted and initialized. | complete | The new mounted regression reproduces the reported exception before the fix and passes afterward. Renew the bounded selection and run the reported CLI. | [Repair evidence](stream-demo-verification/rebuild-fix/SUMMARY.md): 348 final passes; the reported CLI survives rebuilds and exits cleanly. Stop before CHROME implementation. |
