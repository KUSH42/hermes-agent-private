# Streaming effects: bounded rendering, geometry, and time

**Status:** DRAFT
**SER-4 status:** IMPLEMENTED
**SER-4 acceptance:** passed
**Implementation:** partial
**Acceptance:** failed
**Date:** 2026-10-16
**Amended:** 2026-10-24
**Amendment base:** `dev` at `d788649aa8bb276244f07ea3fdd400c4965731a8`
**Branch base:** `feat/order-2-tool-identity`
**Source revision:** `5a098579d6c`
**Concept owners:** `docs/streaming-concept.md`, I-1 and I-2;
`docs/motion-concept.md`, M-1 through M-3, M-6 through M-8 (DRAFT v0.2)
**Addresses:** audit F5, F6, F7
**Test file:** `tests/tui/test_stream_effect_rendering_contract.py`
**Estimated tests:** 18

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

The 2026-10-24 SER-3 amendment covers shimmer position during appended input.
It follows `docs/motion-concept.md` M-6 and M-8: decoration preserves
source text, advances with elapsed time, and renders sampled state without
mutation. No concept change is required. Demo restart policy, new effect
parameters, and classic ANSI behavior remain outside this amendment.

The separate SER-4 amendment covers elapsed-time gradient completion and
proposes extending an existing parameter's applicability. Demo lifecycle
and classic ANSI behavior remain outside SER-4. The existing configuration
spec retains parameter values; SER-4 owns finish behavior.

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
tail records; promote older or settled records to decoded source text with its source
styles. A large arrival immediately settles its prefix beyond this bound.
This is a presentation change, never source truncation. Compact token ranges
when their style and lifetime match. Keep no random-choice record for a
settled cluster.

Preserve decoded source-style runs, including colors and links. Merge
adjacent runs only when their source styles match. Add bounded effect runs
separately, and merge adjacent equal effect styles. A fully settled unstyled
input has at most one explicit span, independent of token count. Styled input
retains its canonical runs and has no remaining effect runs after settlement.
The active-record bound excludes canonical source-style runs; charge those
runs as source presentation payload through the input owner's budget.
Shimmer keeps its existing moving window and adds only window effect runs.
Breathe applies one whole-text effect overlay. Effect styles override source
styles only while active; settlement restores the source styles. Both
continuous effects release work when their owner becomes inactive.

Cache only the current palette and current prepared result per instance.
Key invalidation by input revision, effect parameters, sampled animation
state, and actual accent/text colors plus theme revision when available.
Append source incrementally; do not memoize every prefix or frame. Use
`animation.py` color helpers, with no second interpolator or sine-table owner.
Copies of mutable Rich Text must not alter a cached prepared result.

### Acceptance criteria

SER-1-AC1: Feed 80, 1,024, and 8,192 source characters through the real
effect API, both as one token and one-character tokens. For each finite
effect, advance beyond its last deadline. Rendered plain text equals SER-2
decoded visible source,
active effect records equal zero, and unstyled input has at most one
explicit span. Also feed fragmented multi-color SGR and OSC-link source;
after settlement, assert exact decoded colors/links and no effect-only spans.
During arrival, effect records never exceed the policy bound. Shimmer's
additional effect-span count stays within its window plus two boundary runs;
canonical ANSI style runs are counted separately. Verify through the four tests
below; record counts in `stream-effects-verification/rendering.md`.

SER-1-AC2: Keep the unchanged audit probe as diagnostic evidence only;
its tight tick loops cannot settle elapsed-time effects. Acceptance uses one
paired benchmark driver with revision-specific progression adapters. Feed
identical finalized SER-2 input and advance the old renderer by nominal ticks;
advance the new renderer's injected monotonic time past the last completion
deadline. Assert exact visible text, no pending work, and no active records
before sampling settled render cost. Timed advancement samples use fresh
active instances and the same elapsed schedule, outside setup/settlement.
Record render and advancement timings separately; the relative speed targets
below apply only to settled `render_tui` calls on unstyled source. Record styled-source costs
separately; canonical style complexity is not an effect regression.
Use the same host, interpreter,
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
  every finite effect, both token shapes, and fragmented multi-style ANSI.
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

`hermes_cli/tui/ansi.py` owns one proposed `StreamPresentationInput` adapter
for LiveLine, archive presentation, and thinking labels. It owns incremental
control/cluster assembly and mappings from visible clusters to half-open raw
UTF-8 source ranges. Existing transcript projection maps remain owned by
`transcript/parser.py:map_projection_to_source`; those maps describe parsed
Markdown, not this unparsed presentation input. Do not substitute one map for
the other. Neither effects nor `CharacterPacer` implement another decoder.

Retain an incomplete ANSI token and the last provisional grapheme across
feeds. Use the canonical ANSI utilities and Rich `AnsiDecoder` for complete
controls; do not add another escape regex. Decode before segmenting. Emit
only clusters whose following boundary is known. A later combining mark,
variation selector, or joiner extends the provisional cluster and its source
range; it never becomes a new revealed unit. Use Rich segmentation again on
that suffix plus the new decoded input. Newline establishes a boundary and
retains the raw newline for the existing line-commit owner. `feed_atomic`
counts each finalized cluster as one pacing unit; direct `feed` retains SEP's
code-point semantics for other callers.

On source close or flush, finalize the provisional cluster. Discard an
unfinished escape from visible presentation, but include its bytes in the
consumed raw range. Complete controls have no visible cells or pacing cost;
Rich decodes their styles, which form the base before effect styling. Escape
bytes never enter substitution or appear as text. Preserve existing supported
ANSI interpretation; this change adds no terminal-control execution.
Effect APIs receive decoded visible text only. Settled plain equality means
that decoded text; archive and copy keep the exact original raw source.
Raw line commits retain their original controls through the existing engine.

Charge pending raw input, mappings, and decoder state to the owning ledger
before retaining them. When that reservation fails, retire optional assembly
and promote through SEA's bounded plain fallback; legacy owners use their
existing immediate plain path. Never retain an unbounded combining sequence
or unterminated control. Complete thinking labels and direct test fixtures
finalize input at registration; network token boundaries do not finalize it.

Use Rich's existing `split_graphemes` and `cell_len` primitives for cluster
boundaries and width; do not create a second Unicode segmentation algorithm.
Preserve whitespace, including tabs and newlines, exactly. Preserve source
clusters that contain combining characters, variation selectors, or a
zero-width joiner. Preserve all non-ASCII clusters during substitution.
For standalone printable ASCII, select only one-cell ASCII replacements or
replacements from the effect's `_SCRAMBLE_CHARSETS` entry. SED-3
(`2026-10-16-stream-effects-residue-spec.md`) owns that table and its glyph
rule (SED-3-AC1).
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
| `e` plus combining acute accent | Hold provisional suffix until boundary; original cluster, with color only | Exact decoded source |
| Repeated render, same sampled state | Identical plain text and spans | Identical output |

### Acceptance criteria

SER-2-AC1: Through the factory and registered renderers, render ASCII,
spaces, tabs, CJK, combining accents, and emoji sequences at every animation
stage. Repeat each render without advancing time. Plain output and spans
remain identical; each substituted cluster has the source width, and
whitespace remains exact. Wrap at 20 and 80 cells and compare row count
and following-text position with undecorated source. Run headless assertions
below, then verify Nier and Zalgo visually in SEA-3's real terminal matrix.
For every registry effect, also split SGR and OSC-link tokens across feeds.
Assert no visible escape bytes, preserved decoded styles, and exact raw copy.
Record synthetic source/copy equality and screenshots in
`stream-effects-verification/rendering.md`. Headless width equality alone
does not verify terminal combining-mark appearance.

### Tests (4)

These tests detect repaint-driven mutation and text displacement.

- `test_ser_same_sample_renders_identical_text_and_styles` — covers random effects.
- `test_ser_scramble_preserves_whitespace_and_cluster_width` — covers the corpus.
- `test_ser_cluster_boundaries_survive_fragmented_feeds` — splits accents,
  joined emoji, and ANSI controls across clock-separated feeds; checks every
  intermediate frame, atomic pacing, EOF, and bounded-capacity fallback.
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

At amendment base `d788649aa8bb`, shimmer at
`hermes_cli/stream_effects.py:228-229` takes total elapsed travel modulo the
current source length plus its margins. Appending text changes that divisor
and moves the wave backward. An injected-clock reproduction with 20 ASCII
characters moves from position `13.600` at 4.00 s to `12.744` after one
character arrives at 4.01 s. Two more characters at 4.08 s produce `11.752`.

### Fix

Add `advance_tui(now)` and `needs_frame_tui()` to `StreamEffectRenderer`.
The first samples a supplied monotonic timestamp and returns visible change.
The second reports pending future work, including staggered arrivals.
Keep `tick_tui()` as a signature-compatible adapter that calls
`advance_tui` with the same monotonic source and returns visible change.
Repeated calls without elapsed time do not synthesize animation progress.
Classic ANSI output keeps its separate terminal methods and current behavior.
Inject time for tests; registration captures arrival through that same source.
Add `settle_tui()` to finalize the current input without emitting content
or changing source text. For finite effects, it restores decoded source
styles, clears active metadata and future work, and makes `needs_frame_tui()`
False. For continuous effects, it clears transient input/reveal state while
retaining the current sampled appearance and continuous frame demand.
Their `needs_frame_tui()` stays True while an eligible active owner has text;
owner retirement or policy denial releases that subscription.
Replace `_LabelLine._feed_effect`'s forced tick loop with this method for
changed labels on the same effect. Preserve its initial reveal and the rule
that a changing label does not restart an active initial reveal. After that
reveal ends, show the latest complete label settled. A new effect instance
can play its initial reveal. Continuous effects keep advancing with time;
settlement does not stop their ongoing appearance changes.

Interpret legacy frame/step counts at a nominal 12-Hz reference, defined
once in `STREAM_EFFECT_POLICY`. Preserve stage ordering. Cascade's existing
eight-step sequence and Generator's chosen step count start relative to
the arrival batch, with cluster position counted within that batch.
Clamp each finite cluster's completion deadline to two seconds after its
arrival, including stagger. This proposed duration cap belongs to the same
policy owner. Idle time before arrival never advances new text.

Breathe samples its configured period during advance and requests frames
while its active owner has text. Shimmer behaves similarly. Flash and
GradientTail update on input and request no periodic effect subscription
before explicit finish. SER-4 owns GradientTail's frame demand during finish.
For finite effects, stop decoration only when `needs_frame_tui()` is False.
If a frame is late, compute the current stage directly; do not replay ticks.
Use the shared clock cadence, avoiding the drifting 12-Hz interval chain.
Request a refresh only when content or sampled appearance changes.

#### Shimmer continuity during appended input

Between source changes, advance shimmer by elapsed time at the existing
rate from `STREAM_EFFECT_POLICY.nominal_hz` and
`_SHIMMER_ADVANCE_PER_TICK`. Keep the current `_window`, minimum sweep
length, and source-index units. Define the left boundary as `-_window` and
the right boundary as `max(len(_source), 20) + _window`, matching the existing
sweep range. Start a fresh sweep at the left boundary at its reset origin.

Before `register_token_tui` appends text, advance the existing wave to the
arrival timestamp using the preceding source length. Then append without
changing that position. New text extends the current right boundary; it
does not recompute completed cycles. A repeated sample at the arrival
timestamp adds no motion. Empty tokens add no motion beyond elapsed travel.
For an initially empty source, account for elapsed time from the reset
origin using the minimum sweep length before the first append.

Wrap when forward travel reaches the current right boundary. Continue at
the left boundary with the remaining elapsed travel. Compute missed cycles
directly rather than replaying frames. An arrival exactly at a wrap time
follows the wrap under the preceding length, then extends the next sweep.
With the same reset, policy, arrival timestamps, and token sequence, equal
sample times produce equal positions and styles regardless of frame samples.
`render_tui` remains a pure read of sampled state.

Keep the existing `clear_tui(preserve_phase=True)` and `drop_prefix_tui`
contracts. Before either changes source length, account for elapsed travel
under the preceding length. Preserve the sampled position across the source
change; ordinary `clear_tui()` resets the origin and sweep. If a preserved
position lies beyond a shorter source's right boundary, keep it at that
timestamp and normalize into the new sweep range on the next positive
elapsed advance, retaining residual travel. No frame demand exists while
the source is empty. `settle_tui()` retains continuous motion.

The following fixture uses the existing default rate and window. It starts
with 20 ASCII characters registered at 0 s and appends one character at
4.01 s and two characters at 4.08 s. Compare positions within `1e-9`.

| Sample time | Input action | Expected position | Reason |
| --- | --- | --- | --- |
| 4.00 s | None | 13.600 | Preserve the existing fixed-length sweep. |
| 4.01 s | Append one character | 13.744 | Arrival adds no backward jump. |
| 4.08 s | Append two characters | 14.752 | Arrival preserves forward motion. |
| 5.20 s | None | 30.880 | The extended sweep has not wrapped. |
| 5.25 s | None | -7.400 | Wrap after the extended right boundary. |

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
paints; input-only effects add no periodic decoration subscription before
explicit finish. SER-4 separately verifies GradientTail's finishing demand. Reduced
motion, hidden ownership, turn completion, and unmount leave required text
visible and release decorative subscriptions. Resume uses current elapsed
state. Change a thinking label during and after its initial reveal; assert
that reveal is not restarted and that the latest label then appears settled
for finite effects. Change Breathe and Shimmer labels too; assert continuous
frame demand persists, one subscription remains, and retirement releases it.
Assert repeated compatibility ticks at fixed time do not age effects and
`settle_tui()` performs no content write. Assert subscription counts return
to baseline. Record headless
results; SEA-3 owns live CPU and input-latency evidence.

SER-3-AC3: Through `make_stream_effect`, `register_token_tui`,
`advance_tui`, and `render_tui`, replay the amendment fixture with an
injected clock. Assert the arrival positions in the table, unchanged styles
on existing text when sampling before and after each append at the same
timestamp, exact source text, and continued frame demand. Include an empty
token at a fixed time. Fail on any position error above `1e-9`, source
change, arrival-induced style change, or lost frame demand. Verification:
`test_ser_shimmer_arrivals_preserve_forward_motion` in the contract file;
record results in `stream-effects-verification/rendering.md`.

SER-3-AC4: Replay the same fixture through the public effect API. Assert
both wrap positions in the table. Compare a direct late sample after several
cycles with intermediate samples over the same input history. Fail on early
wrap, lost residual travel, or different final positions or styles.
Verification: `test_ser_shimmer_wrap_follows_extended_text` in the contract
file; record results in `stream-effects-verification/rendering.md`.

SER-3-AC5: Replay identical timestamped arrivals with regular 30-Hz,
irregular, and arrival-only advances plus common final samples. Compare
positions within `1e-9` and exact rendered text and styles. Cover equal-time
arrivals at a wrap, an initially empty source, empty tokens, phase-preserving
clear with shorter replacement text, ordinary clear, and prefix removal.
Keep the existing pure-render and consumer lifecycle tests passing.
Verification: `test_ser_shimmer_arrival_history_survives_frame_jitter` in
the contract file; record each schedule and result in
`stream-effects-verification/rendering.md`. Headless checks prove sampled
continuity; real-terminal appearance remains unverified until a shimmer-only
demo check records terminal type, size, OS, arrival settings, and visible
motion through growth and a wrap. Disable the demo's automatic restart for
that check. This check makes no SEA-3 performance acceptance claim.

### Tests (7)

These tests separate scheduling liveness from a changed frame and preserve
shimmer continuity when the source grows.

- `test_ser_idle_arrival_has_bounded_relative_reveal` — covers Cascade and Generator.
- `test_ser_equal_elapsed_time_survives_jitter` — prevents frame-count drift.
- `test_ser_pending_generator_survives_unchanged_advance` — prevents premature retirement.
- `test_ser_consumers_follow_frame_demand_and_motion_policy` — checks both
  mounted consumers, changed labels, compatibility ticks, and lifecycle counts.
- `test_ser_shimmer_arrivals_preserve_forward_motion` — prevents incoming
  characters from moving the wave backward or restyling existing text.
- `test_ser_shimmer_wrap_follows_extended_text` — prevents a wrap at the old
  boundary and preserves elapsed travel after a late frame.
- `test_ser_shimmer_arrival_history_survives_frame_jitter` — keeps token
  arrival and lifecycle boundaries independent of frame sampling.

## SER-4 — Fade gradient-tail decoration when input finishes

This amendment records the user's 2026-10-24 correction: "gradient tail
needs more than one repaint for smooth animation fade to end". Completion
requires elapsed-time animation, followed by the exact source style.

### Problem

At amendment base `cd516847074`, `hermes_cli/stream_effects.py:278–281`
always paints the final gradient. `settle_tui()` clears finite records only.
Neither waiting nor settling fades the retained gradient. Replacing it with
one plain repaint creates an abrupt transition.

### Fix

Add `begin_finish_tui(now)` to the renderer API. For `gradient_tail`, start
a finish phase from the currently sampled gradient without changing source
text. Repeated calls during or after that phase do not restart its deadline.
The owner invokes this method only after the final assembled unit is revealed.
An arrival pause is not input completion.

Extend the applicability of the existing SEC-1 `settle_frames` parameter to
`gradient_tail`. This amendment proposes that applicability change only;
[SEC-1](2026-10-16-stream-effects-config-spec.md#sec-1--normalize-all-supported-parameters-once)
remains the sole owner of its type, bounds, internal key, and default.
For applicability only, this approved amendment supersedes SEC-1's glow-only
table entry. STE-GF-T1 updates that table with the schema; this spec-only
review leaves the implemented SEC-1 snapshot unchanged. The old IMPLEMENTED
header does not prove implementation of this new behavior.
The schema and normalization tests must reflect the added applicability.
The demo child owns its field labels and YAML export and depends on this
renderer change. Existing `glow_settle` behavior remains unchanged. Do not
add another duration setting or copied default.

Compute finish duration from that normalized count using SER-3's existing
nominal-frequency conversion and maximum-duration policy. At finish start,
retain progress zero. For each later `advance_tui(now)`, calculate clamped
elapsed-time progress directly. At each position in the existing tail,
interpolate the sampled gradient foreground toward that position's canonical
source foreground. Use the shared color interpolator under M-7. A source
foreground comes from the resolved source style, or the supplied base text
foreground if source style has none. Preserve all other source attributes
and whitespace throughout. Color changes resample the same progress with
the new palette; they do not restart the deadline.

At progress one, render the exact canonical source styles with no effect
span. `needs_frame_tui()` stays true while the finish phase is pending,
including a sample with no visible change, then becomes false. A zero count
finishes immediately. A late frame samples its current progress without
replaying earlier frames. `render_tui()` remains pure.

On new nonempty input, cancel the prior finish phase and resume ordinary
arrival-driven gradient styling. A subsequent finish call starts a new
deadline. Empty input does not cancel or restart completion. Both
`clear_tui()` and `clear_tui(preserve_phase=True)` discard completion state
because they discard its source. The latter retains only the existing
continuous-effect phase contract. Prefix retirement preserves the finish
deadline and each surviving character's finish-start gradient weight;
never recompute that weight against the shortened source. At an unchanged
sample and palette, surviving characters keep identical foregrounds.
`settle_tui()` during an active finish
phase completes it immediately. Before `begin_finish_tui`, its existing
input-only behavior remains unchanged. Non-gradient effects retain their
existing behavior; the new finish entry point does not add motion to them.

The archive keeps SEA-1's immediate promotion on completion, so this API
does not delay capture or archive completion. The demo opts into the fade.
Policy denial bypasses optional fade and promotes canonical text immediately.

If no decorated source remains, finishing completes immediately and reports
false frame demand. This includes an initially empty source, `length=0`,
and prefix retirement that removes the entire decorated tail.

### Acceptance criteria

SER-4-AC1: Through `make_stream_effect`, append a reply and call
`begin_finish_tui` after its final revealed unit. With positive
`settle_frames`, sample at start, one-quarter, halfway, three-quarters,
and duration end. Require unchanged initial gradient, distinct intermediate
foregrounds progressing toward source colors, and exact canonical final
styles. Require frame demand until the endpoint and none afterward.
Repeat with zero duration and source ANSI foreground/bold/underline styles.
Verify through the named injected-clock tests and record environment,
sample times, and style assertions in this spec's evidence table.

SER-4-AC2: Through the same public API, compare regular and irregular
samples at identical final timestamps, including a callback after the entire
duration. Require identical source/spans at equal times, pure repeated
render, and no tick replay. Exercise duplicate finish, empty/nonempty input,
prefix retirement, both clear forms, forced settle, and palette edits.
Partially retire the tail at a fixed sample and palette; require identical
surviving foregrounds and the original finish deadline. Exercise both clear
forms during and after finish; require discarded completion and no demand.
Finish an empty source, set `length=0`, and retire the entire decorated tail;
require immediate completion and no frame demand in each case. Verify no
unexpected restart or source loss. Test parameter forwarding through the
actual reader, factory, and constructor, with SEC-1's valid and invalid
cases. Record results and renew affected SER-3 and SEC-1 evidence.

### Tests (3)

Add these tests to `tests/tui/test_stream_effect_rendering_contract.py`:

- `test_ser_gradient_finish_fades_through_intermediate_styles` — prevents a
  single-frame snap and preserves canonical source styling.
- `test_ser_gradient_finish_uses_elapsed_time_and_survives_lifecycle` — prevents
  frame-count drift and deadline restarts.
- `test_ser_gradient_finish_receives_schema_duration` — prevents dropped
  duration settings and copied defaults across real configuration entry points.

## Implementation order

Use [STE-T4 and STE-T6](2026-10-16-streaming-text-effects-plan.md#execution-plan).
The amendment uses STE-SH-D1, STE-SH-R1, and STE-SH-T1 in that same plan;
the child keeps no second task list. Review and explicit implementation
authorization precede renderer or test changes.
STE-GF-R1 and STE-GF-T1 in the same plan own SER-4 review and implementation.
The demo finish phase depends on STE-GF-T1. Existing shimmer tasks retain
their own scope; neither amendment authorizes the other implementation.
Establish SER-2 and SER-3 behavior before optimizing SER-1. Run this bounded
baseline and final set; add the proposed file after creating it. Run each
changed test individually between passes. Before adding the file, exclude
only that nonexistent path from the baseline command and record the omission.

```bash
scripts/run_tests.sh tests/tui/test_stream_effects.py tests/tui/test_stream_effect_config.py tests/tui/test_se_stream_effects_wire.py tests/tui/test_thinking_widget_anim.py tests/tui/test_thinking_widget_v2.py tests/tui/test_stream_effect_rendering_contract.py -q
```

The existing thinking-effect tests live in `test_thinking_widget_anim.py`
and `test_thinking_widget_v2.py`. Extend mounted consumer coverage in the
proposed contract file; do not claim an existing isolated effect test proves
the `_tick_label` lifecycle.

## Verification evidence

The audit probe is baseline evidence, not acceptance of this draft.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SER-1-AC1 | passed | STE-T6 diff from `a4a2f3412de` | Real effect API; synthetic and styled corpus | Three new contract functions (51 cases) plus the STE-T4 Generator test | [Rendering evidence](stream-effects-verification/rendering.md#ste-t6-compaction): all pass; 35 cases fail on the STE-T5 renderer | None headless |
| SER-1-AC2 | passed against `5a098579d6c` | Same STE-T6 diff | Same host, Python 3.11.13, 30 samples | `rendering_probe.py` and `rendering_verdict.py` | [Rendering evidence](stream-effects-verification/rendering.md#paired-benchmark): 34/34 pass; against STE-T5 the 8 unstyled settled ratios are at parity | User decides whether the STE-T5 baseline needs a spec change |
| SER-2-AC1 | unverified | STE-T4 diff from `99d80d78f1d` | Mounted Textual and Rich | Contract tests, individually and bounded | [Rendering evidence](stream-effects-verification/rendering.md): 13 effects pass headless geometry and fragmented-input checks | Nier evidence is stale after the 2026-10-16 SER-2 amendment; SED-T3 re-runs the SER-2 contract tests for Nier. Real terminal appearance remains SEA-3 |
| SER-3-AC1 | passed | Same STE-T4 diff | Injected monotonic time | Arrival, jitter, and future-work tests | [Rendering evidence](stream-effects-verification/rendering.md): regular and jittered schedules agree; pending Generator work survives | SEA-3 owns real timing |
| SER-3-AC2 | passed | Same STE-T4 diff | Mounted LiveLine, label, and ThinkingWidget | Five-effect mounted checks and focused existing test corrections | [Rendering evidence](stream-effects-verification/rendering.md): tested label and effect handles retire | Default full suite excluded; bounded run retains four baseline IDs and four corrected failures |
| SER-3-AC3 | passed | `64efa2dd1f0` plus shimmer changes; recorded source hashes | Linux; Python 3.11.13; Textual 8.2.8 | Named tests and real-PTY procedure | [Shimmer evidence](chrome-motion-demo-verification/shimmer/SUMMARY.md): all five new cases and 364 final cases pass; truecolor captures show growth and wrap; terminal input restored | Whole-repository suite excluded by TUI workflow; no SEA-3 performance claim. |
| SER-3-AC4 | passed | `64efa2dd1f0` plus shimmer changes; recorded source hashes | Linux; Python 3.11.13; Textual 8.2.8 | Named tests and real-PTY procedure | [Shimmer evidence](chrome-motion-demo-verification/shimmer/SUMMARY.md): all five new cases and 364 final cases pass; truecolor captures show growth and wrap; terminal input restored | Whole-repository suite excluded by TUI workflow; no SEA-3 performance claim. |
| SER-3-AC5 | passed | `64efa2dd1f0` plus shimmer changes; recorded source hashes | Linux; Python 3.11.13; Textual 8.2.8 | Named tests and real-PTY procedure | [Shimmer evidence](chrome-motion-demo-verification/shimmer/SUMMARY.md): all five new cases and 364 final cases pass; truecolor captures show growth and wrap; terminal input restored | Whole-repository suite excluded by TUI workflow; no SEA-3 performance claim. |
| SER-4-AC1 | passed | `a6afdd70d1f` plus SER-4 implementation | Python 3.11.13; Textual 8.2.8; Linux | `test_ser_gradient_finish_fades_through_intermediate_styles`, individually and in the bounded set | Three cases cover 0, 12, and 120 frames; positive durations sample 0/25/50/75/100%, preserve source attributes, and restore canonical styles with no decoration | Demo terminal acceptance remains child-owned. |
| SER-4-AC2 | passed | Same implementation diff | Same environment; injected monotonic time | The other two named SER-4 functions; SEC-1 parameter regression; bounded rendering/config/consumer checks | Lifecycle and nine duration cases pass. Duplicate finish, empty input/source, both clear forms, partial/full prefix retirement, zero length, late frames, palette changes, and non-gradient compatibility pass | No shimmer correction or terminal appearance claim. |

The 2026-10-24 baseline reproduction runs from the repository root with the
existing virtual environment. Its printed positions diagnose the failure;
it does not assert acceptance or exercise the full input matrix.

```bash
PYTHONDONTWRITEBYTECODE=1 venv/bin/python - <<'PY'
from hermes_cli.stream_effects import make_stream_effect

now = [0.0]
effect = make_stream_effect({'enabled': 'shimmer'}, clock=lambda: now[0])
effect.register_token_tui('A' * 20)
for instant, token in ((4.00, ''), (4.01, 'A'), (4.08, 'AA')):
    now[0] = instant
    if token:
        effect.register_token_tui(token)
    effect.advance_tui(instant)
    print(f'{instant:.2f}s: {effect._phase:.3f}')
PY
```

## Rollout and recovery

There is no durable-data migration. Keep source text available for plain
fallback if decoration fails; log unexpected failures with tracebacks.
Revert adapter and renderer API changes together. Do not enable deferred
animation-worker adapters as a performance workaround.

## Open decisions

SER-4 is implemented after the 2026-10-24 review loop, including its use of
the existing `settle_frames` parameter. Both acceptance criteria pass the
injected-clock and configuration checks recorded below.
SEA-1 keeps immediate canonical promotion. The approval does not extend to
the unrelated SER-2 or shimmer amendments.

The user approved the active-state and two-second duration policies,
Nier's width-safe alphabet, and the Zalgo fallback rule on 2026-10-16.
Motion concept v0.2 records the SER-3 contract as M-8 and names the SER-2
input owner in the STREAM owner table.

On 2026-10-16 the user approved the SER-2 amendment from SED-3: Nier may
use non-ASCII one-cell replacements. That behavior change returns this spec
to `DRAFT` for SER-2 only; SER-1 and SER-3 evidence stays valid.

On 2026-10-24 the user authorizes drafting the shimmer continuity amendment.
SER-3-AC3 through SER-3-AC5 add requirements; implementation is pending.
Existing SER-3 evidence covers its original criteria only and cannot prove
the new requirements. Renew SER-3-AC1 and SER-3-AC2 after renderer changes.
The header remains `DRAFT`; `Implementation` is `partial`, and `Acceptance`
is `failed` because the recorded baseline fails SER-3-AC3. This amendment
does not authorize implementation or approve the earlier SER-2 amendment.

Deferred to SEA-3: whether Zalgo uses color-only styling. The SEA-3 real
terminal matrix decides it per supported terminal, as SER-2 states.
SER-1 parameter values depend on SEC-1, which group B review owns.

## Change control

Follow the [index change control](2026-10-16-streaming-text-effects-plan.md#hygiene-and-change-control).
Other children cite this API and policy rather than redefining them.

## SER-4 review loop (2026-10-24)

The user requests the SER-4 review loop before the library implementation.
This loop covers gradient completion and its configuration and caller
boundaries. It does not approve the unrelated SER-2 or shimmer amendments.
The document header stays DRAFT while those amendments remain unapproved.
All SER-4 runtime acceptance remains unverified; implementation is pending.

The review checks `docs/motion-concept.md` M-1 through M-3 and M-6 through
M-8, plus `docs/streaming-concept.md` I-1. The existing owners cover this
change; no concept amendment is required. SEC-1 retains parameter values;
SER-4 owns the proposed gradient applicability extension. The demo child
owns its labels and export; their implementation does not block the renderer
or library extraction. STE-GF-R1 in the index owns progress and dependencies.

| Pass | Findings | Resolution | Spec lines before / after |
| --- | --- | --- | --- |
| 1 | 1 HIGH, 3 MEDIUM, 0 LOW | Limit the no-periodic-frame rule to pre-finish presentation; reset completion on both clear forms; preserve surviving finish-start gradient weights; complete immediately without decorated source. No finding rejected. | 617 / 659 |
| 2 | 0 HIGH, 0 MEDIUM, 0 LOW | Fresh review validates all fixes against the named owners; SER-4 receives scoped approval. No finding rejected. | 659 / 677 |

The parent also clarifies demo labels and export as child-owned follow-up
work. This removes an accidental dependency cycle without changing their
requirements. Findings fall from four to zero; no split or further pass is
required. The loop changes no concept, code, tests, or dependency.

Document verification at `2026-10-24T04:32:32Z` uses Python 3.13.11 on Linux
against `99de78465b6` plus this review diff. Local-link, criterion/evidence,
unique task-ID, scoped approval, and whitespace checks pass. The final
checks cover 38 local link paths and the new review-record anchor. Final
lifecycle and evidence edits change no reviewed rendering requirement.

Runtime baseline, individual tests, final tests, and terminal checks are
skipped for this document-only loop. Both SER-4 criteria stay unverified.
Skill updates are skipped because the review implements no TUI behavior.
Project, feedback, user, and reference memory updates are skipped because
the versioned documents retain all findings and decisions; the review adds
no lasting correction or fact absent from source and history. No applicable
Markdown formatter is identified. STE-GF-T1 remains the next implementation
task; the library extraction still depends on it.

## SER-4 implementation evidence (2026-10-24)

The user authorizes implementation after the scoped review. GradientTail
implements `begin_finish_tui(now)`; the base entry point preserves other
effects. SEC-1 now includes gradient completion in `settle_frames` consumers.
Archive completion still promotes accepted content immediately.

The serial baseline passes 429 tests across the union of renderer and library
targets. Focused SER-4 functions pass 3, 1, and 9 cases. The changed SEC-1
forwarding function passes 11 parameter cases. The final renderer/config/
consumer targets pass 322 tests; pacing and archive results are recorded in
the library spec. The elapsed-time and mounted-consumer functions renew
SER-3-AC1/AC2 headless evidence; all 29 configuration cases renew SEC-1.
Local logs and JUnit reports are under
`specs/stream-presentation-library-verification/`.

Runs use one xdist worker and serial file execution, a one-CPU cgroup quota,
4 GiB memory limit, zero swap allowance, Nice 15, and IOWeight 10. The
preflight reads verify the cgroup limits. Existing test timeouts stay at
30 seconds. The default full suite is excluded under the repository's
targeted TUI policy. Terminal checks belong to the demo and are not run.

The first fade fixture lost its final newline through `Text.from_ansi`.
After removing that mismatch, the exact span assertion exposed equivalent
canonical span segmentation. The corrected assertion checks every resolved
source style and rejects all effect-only styles. Focused checks then pass.
The earlier failed runs remain in the local evidence directory.

The existing silent catch in `stream_effects.py::_get_accent_hex` remains
unchanged; classic terminal color lookup is outside this amendment.
Unrelated SER-2 and shimmer approval states and evidence remain unchanged.

## Shimmer amendment review — 2026-10-24

The user authorizes a review loop and implementation of SER-3-AC3 through
SER-3-AC5. Fresh pass 1 at `e08a94363b6` finds zero HIGH, MEDIUM, or LOW
issues. The loop stops; no finding needs a fix or rejection. The shimmer
amendment alone is APPROVED. Other SER status and failed acceptance remain
unchanged. Motion clauses M-2/M-3/M-6/M-8/M-9 and the streaming concept's
I-1 preview boundary remain unchanged. Runtime and terminal acceptance remain
unverified. STE-SH-R1 and STE-SH-T1 retain execution ownership in the plan.
