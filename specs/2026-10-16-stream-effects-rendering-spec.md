# Streaming effects: bounded rendering, geometry, and time

**Status:** DRAFT
**Implementation:** not started
**Acceptance:** unverified
**Date:** 2026-10-16
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `5a098579d6c`
**Concept owners:** `docs/streaming-concept.md`, I-1 and I-2;
`docs/motion-concept.md`, M-1 through M-3, M-6, M-7 (DRAFT)
**Addresses:** audit F5, F6, F7
**Test file:** `tests/tui/test_stream_effect_rendering_contract.py` (proposed)
**Estimated tests:** 12

## Summary

Render effects from bounded state, preserve terminal geometry, and advance
animation from elapsed time. Retire settled work without losing characters
that await a future animation step.

## Scope and owners

`StreamEffectRenderer` and its registry in `hermes_cli/stream_effects.py`
own effect state and rendering. This spec covers their Textual API.
Live-line and thinking-label adapters consume that API; SEA adds the archive
adapter. Keep classic terminal output compatible and test it separately.
The [config spec](2026-10-16-stream-effects-config-spec.md) owns parameter
values. This spec owns their time interpretation and rendering policy.
The [index](2026-10-16-streaming-text-effects-plan.md) owns execution.

## SER-1 — Compact settled state and style runs

The audit measures span and metadata growth that persists after animation.
The proposed optimization removes repeated decoration work before changing
numeric math or adding dependencies.

### Problem

At `hermes_cli/stream_effects.py:274`, GlowSettle restyles every historical
token. Its 8,192 one-character tokens retain 8,192 spans after settling.
GlitchMorph, Cascade, Nier, Zalgo, Cosmic, and Generator similarly traverse
settled character records. Shimmer at line 421 styles the entire buffer
one character at a time.

### Fix

Define a `STREAM_EFFECT_POLICY` owner in `stream_effects.py` for the proposed
active-state bound: at most 256 grapheme clusters per effect instance.
Keep canonical text separate from decoration metadata. Retain only active
tail records; promote older or settled records to source text in the base
style. A large arrival immediately settles its prefix beyond this bound.
This is a presentation change, never source truncation. Compact token ranges
when their style and lifetime match. Keep no random-choice record for a
settled cluster.

Build the stable prefix as one base-style run. Add only active style runs,
merging adjacent equal styles. A fully settled plain input has at most one
explicit span, independent of token count. Shimmer keeps its existing moving
window, with one base style and only window spans. Breathe uses one whole-text
style. Both continuous effects release work when their owner becomes inactive.

Cache only the current palette and current prepared result per instance.
Key invalidation by input revision, effect parameters, sampled animation
state, and actual accent/text colors plus theme revision when available.
Append source incrementally; do not memoize every prefix or frame. Use
`animation.py` color helpers, with no second interpolator or sine-table owner.
Copies of mutable Rich Text must not alter a cached prepared result.

### Acceptance criteria

SER-1-AC1: Feed 80, 1,024, and 8,192 source characters through the real
effect API, both as one token and one-character tokens. For each finite
effect, advance beyond its last deadline. Rendered plain text equals source,
active records equal zero, and explicit spans number at most one. During
arrival, records never exceed the policy bound. Shimmer span count stays
within its window plus two boundary runs. Verify through the four tests
below; record counts in `stream-effects-verification/rendering.md`.

SER-1-AC2: Run the audit probe unchanged for comparable legacy cases, plus
a companion benchmark for compacted state. Use the same host, interpreter,
GC setting, input, warm-up, and 30-sample method for before and after.
For settled 8,192-character fragmented GlowSettle and settled character
effects, require median at most 25% and P95 at most 50% of each paired
baseline. For fresh 80-character cases, require P95 no greater than baseline
plus 0.5 ms. Record all 13 registered effects, including static/continuous
cases; mark nonapplicable settled cases explicitly. Record render, tick,
span, active-state, allocation peak, and retained allocation separately.
Fail a timing criterion when its paired baseline or samples are missing.
These proposed targets do not claim measured gains.

### Tests (4)

These checks preserve correctness while proving reduced work.

- `test_ser_settled_effects_release_character_and_token_metadata` — checks
  every finite effect and both token shapes.
- `test_ser_active_tail_bounds_large_arrivals_without_text_loss` — checks
  the policy bound during a large burst.
- `test_ser_continuous_effects_bound_spans_and_retire` — checks Shimmer
  and Breathe without calling them settled.
- `test_ser_theme_change_invalidates_prepared_content` — prevents stale
  colors and mutable-result corruption.

## SER-2 — Preserve geometry and render the same sampled state

Glyph replacement must preserve the source's whitespace and occupied cells.
Render calls must not generate a new animation state.

### Problem

Nier at `hermes_cli/stream_effects.py:637` replaces single-cell ASCII with
two-cell Katakana. Decrypt, GlitchMorph, and Cascade can replace spaces.
Decrypt, GlitchMorph, Nier, Zalgo, and Cosmic choose random glyphs in
`render_tui`, so repeated same-tick paints differ.

### Fix

Use Rich's existing `split_graphemes` and `cell_len` primitives for cluster
boundaries and width; do not create a second Unicode segmentation algorithm.
Preserve whitespace, including tabs and newlines, exactly. Preserve source
clusters that contain combining characters, variation selectors, or a
zero-width joiner. Preserve all non-ASCII clusters during substitution.
For standalone printable ASCII, select only one-cell ASCII replacements.
This keeps Nier's color/reveal sequence while changing its scramble alphabet.
Zalgo can add its configured combining marks only to standalone printable
ASCII clusters; it must not attach marks to whitespace or existing clusters.
If the terminal check shows cell or row displacement, use color-only styling
for Zalgo on that supported terminal before accepting the change.

Choose replacement glyphs and added marks during registration or animation
advance, using bounded records. Keep `render_tui` free of random draws,
clock reads, aging, and state mutation. A theme change can change styles
without choosing new glyphs. Copy and archive reads always use source text.

| Source | During substitution | After settling |
| --- | --- | --- |
| `a b\tc` | Whitespace unchanged; printable ASCII stays one cell | Exact source |
| `界` and emoji sequences | Original clusters, with color only | Exact source |
| `e` plus combining acute accent | Original cluster, with color only | Exact source |
| Repeated render, same sampled state | Identical plain text and spans | Identical output |

### Acceptance criteria

SER-2-AC1: Through the factory and registered renderers, render ASCII,
spaces, tabs, CJK, combining accents, and emoji sequences at every animation
stage. Repeat each render without advancing time. Plain output and spans
remain identical; each substituted cluster has the source width, and
whitespace remains exact. Wrap at 20 and 80 cells and compare row count
and following-text position with undecorated source. Run headless assertions
below, then verify Nier and Zalgo visually in SEA-3's real terminal matrix.
Record synthetic source/copy equality and screenshots in
`stream-effects-verification/rendering.md`. Headless width equality alone
does not verify terminal combining-mark appearance.

### Tests (4)

These tests detect repaint-driven mutation and text displacement.

- `test_ser_same_sample_renders_identical_text_and_styles` — covers random effects.
- `test_ser_scramble_preserves_whitespace_and_cluster_width` — covers the corpus.
- `test_ser_cluster_boundaries_survive_fragmented_feeds` — splits accents
  and emoji across token arrivals, then checks the reconstructed clusters.
- `test_ser_wrap_geometry_and_copy_use_canonical_source` — checks both widths
  and source-based copy, including Zalgo decoration.

## SER-3 — Separate elapsed time, visible change, and future work

Elapsed time determines effect progress. A tick with no visible change does
not prove that all scheduled work has finished.

### Problem

Breathe at `hermes_cli/stream_effects.py:439` reads time only when rendering
and inherits a False tick result. Cascade at line 538 uses absolute line
indices, making late arrivals settle immediately and long lines reveal slowly.
Generator at line 790 can return False before a later stagger deadline.
LiveLine's `_se_tick` at `widgets/renderers.py:777` conflates change with
future work. Thinking-label adapters also use `tick_tui` results.

### Fix

Add `advance_tui(now)` and `needs_frame_tui()` to `StreamEffectRenderer`.
The first samples a supplied monotonic timestamp and returns visible change.
The second reports pending future work, including staggered arrivals.
Keep `tick_tui()` as a compatibility adapter through the same advance
implementation while external/classic callers still use it. Inject time
for tests; registration captures the arrival time through that same source.

Interpret legacy frame/step counts at a nominal 12-Hz reference, defined
once in `STREAM_EFFECT_POLICY`. Preserve stage ordering. Cascade's existing
eight-step sequence and Generator's chosen step count start relative to
the arrival batch, with cluster position counted within that batch.
Clamp each finite cluster's completion deadline to two seconds after its
arrival, including stagger. This proposed duration cap belongs to the same
policy owner. Idle time before arrival never advances new text.

Breathe samples its configured period during advance and requests frames
while its active owner has text. Shimmer behaves similarly. Flash and
GradientTail update on input and request no periodic effect subscription.
For finite effects, stop decoration only when `needs_frame_tui()` is False.
If a frame is late, compute the current stage directly; do not replay ticks.
Use the shared clock cadence, avoiding the drifting 12-Hz interval chain.
Request a refresh only when content or sampled appearance changes.

Update LiveLine, thinking labels, and SEA's adapter to use both answers.
On reduced motion, hidden-owner suspension, or policy denial, stop
decorative callbacks and show canonical text. On re-entry, finite effects
use elapsed time rather than replaying missed frames. On turn end, clear
state and subscriptions. Required content projection continues independently.

### Acceptance criteria

SER-3-AC1: Feed a character after 100 idle nominal ticks. For Cascade
and Generator, assert that arrival begins a fresh sequence. Compare equal
elapsed times under regular and jittered shared-clock schedules: stages
match, and every finite cluster finishes within the policy duration plus
one shared frame. A False advance with pending Generator stagger retains
the subscription. Verify through the tests below and record fake schedules
in `stream-effects-verification/rendering.md`.

SER-3-AC2: Through mounted LiveLine and thinking-label owners, exercise
Breathe, Shimmer, Flash, and GradientTail. Breathe changes without unrelated
paints; input-only effects add no periodic decoration subscription. Reduced
motion, hidden ownership, turn completion, and unmount leave required text
visible and release decorative subscriptions. Resume uses current elapsed
state. Assert clock subscription counts return to baseline. Record headless
results; SEA-3 owns live CPU and input-latency evidence.

### Tests (4)

These tests separate scheduling liveness from a changed frame.

- `test_ser_idle_arrival_has_bounded_relative_reveal` — covers Cascade and Generator.
- `test_ser_equal_elapsed_time_survives_jitter` — prevents frame-count drift.
- `test_ser_pending_generator_survives_unchanged_advance` — prevents premature retirement.
- `test_ser_consumers_follow_frame_demand_and_motion_policy` — checks both
  mounted consumers and lifecycle subscription counts.

## Implementation order

Use [STE-T4 and STE-T6](2026-10-16-streaming-text-effects-plan.md#execution-plan).
Establish SER-2 and SER-3 behavior before optimizing SER-1. Run this bounded
baseline and final set; add the proposed file after creating it. Run each
changed test individually between passes. Before adding the file, exclude
only that nonexistent path from the baseline command and record the omission.

```bash
scripts/run_tests.sh tests/tui/test_stream_effects.py tests/tui/test_se_stream_effects_wire.py tests/tui/test_thinking_widget_anim.py tests/tui/test_thinking_widget_v2.py tests/tui/test_stream_effect_rendering_contract.py -q
```

The existing thinking-effect tests live in `test_thinking_widget_anim.py`
and `test_thinking_widget_v2.py`. Extend mounted consumer coverage in the
proposed contract file; do not claim an existing isolated effect test proves
the `_tick_label` lifecycle.

## Verification evidence

The audit probe is baseline evidence, not acceptance of this draft.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SER-1-AC1 | unverified | Not implemented | Registry effects; synthetic corpus | Four compaction tests | `stream-effects-verification/rendering.md`, not created | Assert bounded metadata and spans |
| SER-1-AC2 | unverified | Not implemented | Same-host paired benchmark | Audit probe plus companion matrix | Same planned evidence | Measure render, tick, and allocation separately |
| SER-2-AC1 | unverified | Not implemented | Headless plus SEA terminal matrix | Corpus, wrapping, copy, screenshots | Same planned evidence | Verify Zalgo terminal appearance |
| SER-3-AC1 | unverified | Not implemented | Fake monotonic time | Arrival, jitter, and future-work cases | Same planned evidence | Implement elapsed-time contract |
| SER-3-AC2 | unverified | Not implemented | Mounted Textual consumers | Policy and subscription checks | Same planned evidence | Verify both existing adapters |

## Rollout and recovery

There is no durable-data migration. Keep source text available for plain
fallback if decoration fails; log unexpected failures with tracebacks.
Revert adapter and renderer API changes together. Do not enable deferred
animation-worker adapters as a performance workaround.

## Open decisions

Recommend approval of the active-state and two-second duration policies,
Nier's width-safe alphabet, and Zalgo's terminal fallback. These are proposed
behavior changes. Recommend an authorized motion-concept update naming the
elapsed-time and frame-demand contract; its DRAFT status supplies no approval.

## Change control

Follow the [index change control](2026-10-16-streaming-text-effects-plan.md#hygiene-and-change-control).
Other children cite this API and policy rather than redefining them.
