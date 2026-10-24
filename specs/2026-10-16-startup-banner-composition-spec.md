# Startup banner — prepare static strips once

**Status:** APPROVED
**Implementation:** partial
**Acceptance:** partial
**Date:** 2026-10-16
**Branch base:** `dev`
**Source revision:** `28aa05f02738`
**Concept owners:** `docs/motion-concept.md`: BANNER, M-3, M-5, M-7,
D-10, and FM-M-3
**Addresses:** repeated full-banner composition; STT-3-AC3 failure
**Test file:** `tests/tui/test_startup_tte_pipeline.py` (extend)
**Estimated tests:** 12 named cases, with fixture parameters

## Summary

Prepare the static banner once per startup playback. Compose each animation
frame from those prepared strips and the changing hero and logo regions.
Preserve TerminalTextEffects (TTE), rendering, pacing, and cache behavior.
Select the production change only after a scratch candidate proves equivalent
output and lower composition cost.

## Scope and owners

The [execution index](2026-10-16-startup-optimization-plan.md) owns task order.
The [timing spec](2026-10-16-startup-tte-timing-spec.md) owns rates, stop checks,
post-fade, raw-frame caching, and STT-3-AC3. This spec supersedes no requirement.
The [performance summary](startup-tte-performance-verification/SUMMARY.md)
owns the measured composition totals and the sampled-profile prerequisite.

In source terminology, the hero is caduceus or skin artwork. The logo is the
text banner. Both producers use `tte_runner.iter_frames`. This spec changes
their integration with banner composition, not their effects or gradients.

`HermesCLI._play_tte_in_output_panel` owns composition integration in `cli.py`.
Its caller is `_play_startup_text_effect`, reached through
`show_banner_with_startup_effect(tui=True)`. `_build_startup_banner_template`
owns template geometry. `_splice_startup_banner_frame` is the comparison
reference. `StartupBannerWidget.set_frame` consumes the resulting visual.
`_tte_cache.py` remains the owner of raw-frame keys and storage.

The BANNER clauses M-3 and D-10 retain current producer and consumer pacing.
M-5 retains skin selection; M-7 retains interpolation ownership. FM-M-3 governs
stale rendering risks. No concept amendment is required for playback-local
prepared strips. Do not persist Textual widgets, Content objects, or strips.
The launch-delay child owns behavior before terminal takeover. Engine
replacement, scheduler changes, producer retirement, dependency updates, and
gateway changes are excluded.

## SBC-1 — Reuse static strip content across animation frames

### Problem

At `cli.py:5968-6020`, `_splice_startup_banner_frame` copies static lines and
slices styled `Text` while assembling every frame. At `cli.py:6452-6463` and
`cli.py:6558-6581`, startup converts the whole banner to `Content`, formats all
lines, and constructs strips. Prelaunch adoption repeats that conversion at
`cli.py:6737-6748`. The existing `_CachedStripsVisual` avoids repeating work
during playback, but does not avoid rebuilding static content during production.

The performance summary records large composition totals. It does not prove
that garbage collection causes callback stalls or that TTE generation is the
main CPU cost. Removing prepared strips can move work onto the event loop.
That is not an acceptable optimization.

The streaming precedent is bounded work, not a shared rendering API.
`hermes_cli/stream_effects.py::_render_records` avoids repeated styled-text
slices. Startup must retain its rectangular layout and its own TTE ownership.

### Fix and selection gate

First collect the sampled profile required by the performance summary: three
TTE 0.14.0 starts, empty caches, all startup threads, timestamped garbage
collection events, unchanged pacing, and existing completion logs. Separate
CPU samples from scheduler waits and intentional TTE sleep. Record sampler
coverage and overhead against unprofiled controls. If relevant threads lack
coverage, stop selection and repair the measurement.

Then build the candidate outside production, using captured raw hero/logo
frames as fixed input. Put candidate code and benchmark evidence under
`specs/startup-composition-verification/`. Use the same ordered inputs for the
current reference and candidate. Selection requires SBC-1-AC2; a failed gate
requires a revised spec, not an unmeasured engine replacement.

The proposed production owner is
`hermes_cli/tui/startup_compositor.py::PreparedStartupBanner`. Use these bounded
responsibilities after selection:

1. Prepare one playback-local instance after template and render width resolve.
   Convert the static template once using the current base style and formatting
   options. Retain static row strips, insertion geometry, and fixed prefix and
   suffix strips around each animated rectangle.
2. Compose a frame from background-stripped hero ANSI and the logo ANSI selected
   by the existing caller. Parse and convert only the animated row content.
   Use Rich cell widths and Textual `Strip.crop`, `adjust_cell_length`, and
   `Strip.join` for cell-safe clipping, padding, and row assembly. Never use
   Python character offsets to crop terminal cells.
3. Reuse strips for unchanged rows. On animated rows, join prepared static
   fragments with the current animated strip. Once the logo settles, reuse its
   last converted rows until the selected logo ANSI changes. Retain one such
   logo value, not an unbounded memo of all animation frames.
4. Return a prepared visual with complete strips. `_tick` only submits it;
   painting must not perform ANSI parsing, Rich conversion, or strip formatting.
   Keep `StartupBannerWidget.set_frame` layout behavior, including final height.
5. Route fresh production, adopted prelaunch frames, cached raw replay, settle,
   and post-fade through the same composition owner. Keep each caller's current
   frame ordering and source selection. Remove repeated production conversion
   blocks only when parity tests cover their paths.
6. Keep `.plain` available without constructing a whole styled `Content` per
   frame. Retain unformatted plain row fragments separately from display strips.
   Assemble them on demand using the reference row order, splice results, and
   newline rule. Display strips contain width-dependent folding, tab expansion,
   and padding; they cannot reconstruct the reference's original plain text.
   Verify tabs, trailing spaces, blank rows, folding, and final newlines.

The constructor takes the resolved template, positive render width, and current
Textual base style. Its `compose(hero_ansi, logo_ansi=None)` returns a visual.
The caller remains the owner of `_strip_ansi_bg`, logo selection, TTE iteration,
stop checks, cache collection, and buffer append. The compositor owns no clock,
worker, cache file, skin lookup, or application query.

The instance lives for one playback and its frames. Do not add process-global
reuse or a second persistent cache key. Build a fresh instance for a later
startup or changed template, width, or style. During an active playback, retain
the existing resize behavior; general animation reflow is excluded.

Reference template offsets index Rich text characters, while strips index
terminal cells. Map each reference slice boundary to its cell position using
that row's text before splitting strips. If geometry is invalid, unavailable,
overlapping on a row, or has no equivalent safe cell boundary, use the current
reference composition for that frame. This includes boundaries inside wide
glyphs or combining clusters and formatting that the candidate cannot reproduce.
Preserve the current hero-row precedence in overlapping rectangles. The fallback
also prepares complete strips off the event loop. Log unexpected compositor
failures with a traceback and use the reference for that frame. If the reference
also fails, preserve the existing producer error path. Do not swallow errors.

### Behavior table

These cases apply to the same raw frame sequence and resolved template.

| Input or state | Expected behavior |
| --- | --- |
| Hero and logo both change | Recompose their regions; reuse all other strips. |
| Logo unchanged or settled | Reuse its converted rows; keep the selected last TTE frame. |
| Logo disabled or absent from layout | Preserve the static template logo; insert no placeholder. |
| Short, empty, or oversized animated row | Match reference clipping, padding, and blank-row output. |
| Wide glyph, combining cluster, or styled space | Preserve terminal cells and styles; use the reference if the split is unsafe. |
| Fresh, prelaunch, or raw-cache frame | Produce equivalent strips through one owner. |
| Settle or post-fade | Preserve existing colors, counts, ordering, and final banner height. |
| Unsupported geometry or compositor failure | Use the reference off-loop; retain existing stop and error behavior. |

### Acceptance criteria

Each gate uses the real startup entry point where behavior crosses the caller.
The isolated paired benchmark proves composition cost only.

- **SBC-1-AC1 — Attribution.** With three empty-cache locked-version starts,
  launch the public Textual dispatcher through the external harness. Record
  all-thread samples, garbage collection, completion logs, and controls in
  `specs/startup-composition-verification/SUMMARY.md`. Identify covered owners
  for strip construction and callback gaps, or explicitly leave each cause
  unresolved. Missing relevant-thread coverage fails this gate; absence of a
  causal conclusion alone does not establish or disprove the candidate.
- **SBC-1-AC2 — Equivalent output and lower cost.** With identical captured
  raw inputs, compare reference and candidate, then exercise the candidate
  through `show_banner_with_startup_effect(tui=True)` in the startup harness.
  Compare row count, cell widths, glyphs, foreground/background colors, text
  attributes, links, `.plain`, and final height. Normalize adjacent equivalent
  segments for comparison; do not compare Rich object identity. Include
  narrow, wide, short-terminal, logo-disabled, wide-glyph, and combining-mark
  fixtures. After one warmup, perform five alternating-order paired trials
  without TTE sleep or terminal IO. Each trial starts before fresh reference
  or candidate preparation and ends after composing the complete ordered raw
  sequence. Include static preparation, fallback work, and all frame conversion;
  retain the resulting visuals until the trial ends, as playback buffering does.
  Reuse no prepared instance or converted frame between trials. Keep captured
  inputs and parity inspection outside timing. Candidate median composition
  wall time must be at most 70% of reference; median process CPU time and peak
  traced allocation must not increase. Measure timing without allocation tracing;
  trace allocation in a separate paired pass over the same preparation,
  composition, and retained-visual lifetime. Record actual inputs, counts,
  widths, versions, trial values, and environment in the same evidence folder.
  The 30% reduction is a proposed selection target, not an observed result.
- **SBC-1-AC3 — Integrated acceptance.** On the selected production candidate,
  run the named focused tests and the bounded STT-3-T3 regression set, with
  before/after results. Repeat STT-3-AC3 unchanged through the public dispatcher
  without profiling or probe hooks. Perform three empty-cache first/second
  pairs with TTE 0.14.0, then three with local 0.14.2; record versions and
  loaded module paths without changing tracked dependencies. Each pair must
  satisfy STT-3-AC3 and prove separate hero/logo lookup outcomes plus hero cache
  write completion before the second start. A second hero miss fails cached
  acceptance. Record OS, terminal type, dimensions, captures, and logs.
  Use captures for the existing visual gate, not a terminal paint-rate claim.

### Tests (12)

Extend the existing startup harness. Invoke the public startup entry point,
substitute deterministic raw frame iterators, wait for producers and cache
writers, and inspect submitted prepared visuals. Add these named cases:

- `test_prepared_static_rows_match_reference_to_preserve_banner` — compare cells, styles, and original `.plain` across layout fixtures, including tabs, trailing spaces, blank rows, and folded lines.
- `test_prepared_dynamic_rows_match_reference_to_preserve_tte` — compare every selected hero/logo frame.
- `test_static_rows_convert_once_to_bound_startup_work` — count conversion work outside animated rectangles.
- `test_settled_logo_reuses_strips_to_avoid_repeated_conversion` — repeat one logo with changing hero frames.
- `test_cell_crops_preserve_wide_and_combining_text` — verify reference offsets after wide or combining text and fallback at unsafe boundaries.
- `test_disabled_logo_preserves_static_wordmark` — verify no placeholder escapes.
- `test_adopted_prelaunch_frames_keep_order_with_prepared_composition` — preserve all adopted frames.
- `test_cached_raw_frames_use_prepared_composition_without_generation` — assert the raw-cache path bypasses TTE generation.
- `test_post_fade_keeps_colors_and_final_height` — preserve the final frame and layout update.
- `test_unsupported_geometry_uses_reference_without_visible_corruption` — include overlapping and missing rectangles.
- `test_compositor_failure_logs_traceback_and_preserves_error_recovery` — inject failure and verify fallback and double-failure handling.
- `test_playback_submits_prepared_frames_without_conversion` — fail if parsing or formatting runs in the playback callback.

## Implementation order

Use [SOP-T1 through SOP-T3 and SOP-T6](2026-10-16-startup-optimization-plan.md#implementation-order).
Run the bounded regression set once before production edits and once after.
Between those runs, use individual test node IDs for failures and added cases.
Follow the repository test wrapper and report pre-existing failures and skips.
The full TUI directory is excluded by project instructions.

## Verification evidence

Execution begins after user authorization on 2026-10-16. The
[composition report](startup-composition-verification/SUMMARY.md) owns current
measurements, selection, and pending verification.

| Criterion | Result | Tested revision and worktree changes | Environment | Command or procedure | Evidence location and observed result | Skipped checks and next action |
| --- | --- | --- | --- | --- | --- | --- |
| SBC-1-AC1 | passed | `bbb25f9289c` plus external harness | Python 3.11.13; Textual 8.2.8; TTE 0.14.0 | Three all-thread profiles and controls | [Composition evidence](startup-composition-verification/SUMMARY.md): required owners covered; callback cause unresolved. | No causal claim from inclusive weights. |
| SBC-1-AC2 | passed | `bbb25f9289c` plus scratch candidate | Same locked-version environment | 1,054 fixture comparisons; 309 public-entry comparisons; five timed pairs; separate allocation pair | [Composition evidence](startup-composition-verification/SUMMARY.md): exact output; 74.2% lower median composition time; lower CPU and allocation. | Production acceptance remains separate. |
| SBC-1-AC3 | unverified | `bbb25f9289c` plus production integration | Same machine; local TTE for regression | Individual tests, bounded regression baseline/final, interrupted tmux batch | [Composition evidence](startup-composition-verification/SUMMARY.md): 17 new cases pass; two changed failure IDs fixed and pass individually; one terminal first start passes. | Third bounded run awaits WR-009 approval. Remaining terminal trials and same-process version proof are unverified. |

## Rollout and recovery

Keep the optimization in one reversible production commit. Retain the reference
path for unsupported geometry. Revert that commit if parity, cache, completion,
or responsiveness regresses. Do not clear user caches or rewrite raw entries.
Verify reference startup after rollback with a scratch profile and both cache
states. Scratch benchmark data is the only new durable data in this scope.

## Open decisions

The candidate passes SBC-1-AC1 and SBC-1-AC2. Production integration is present;
SBC-1-AC3 remains unverified pending final regression and terminal evidence. Document approval
covers the candidate contract and selection procedure, not a production
selection or permission to run measurements or write code. If the proposed 30%
target or exact output parity cannot pass, revise this spec before selecting
another implementation. Callback-stall causation and terminal paint rate stay
unverified until direct evidence resolves them. No concept change is requested.

## Change control

Use the [template change-control rules](../docs/spec-template.md#change-control).
Approval and an explicit implementation instruction are separate gates.
