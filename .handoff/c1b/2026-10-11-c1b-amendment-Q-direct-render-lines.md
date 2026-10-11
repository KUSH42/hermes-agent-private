# C1b amendment Q — serve prepared lines without the styles cache

**Status:** DRAFT
**Implementation:** complete (prepared mode only)
**Acceptance:** partial: the P-2 publication benchmark passed on the user's
host (all seven fixtures, `2026-10-11T19:28:30Z`); paint (I7), live CPU, and
input latency are unmeasured
**Parent:** `2026-10-11-textual-animation-workers-spec-C1b.md`, amendment P
(P-1 "Overlay", P-2 interval I6r, decision 7)
**Source revision:** `c0d23acb32f`
**Test file:** `tests/tui/test_animation_worker_publication.py`
**Estimated tests:** 1

This draft has had no review loop. It was written and implemented in one
cloud session at the user's request, so it stays DRAFT until a reviewer
reports zero issues and the user approves it. It changes prepared mode only.
Production keeps `publication="rows"` and all 28 adapters stay disabled.
Motion policy stays owned by `docs/motion-concept.md`; this amendment
changes no motion gate, channel, tier, or frame owner.

## Q-1 — Direct `render_lines` for prepared frames

### Problem

Amendment P's direct gate (p95 of I6 + I6r at most 2 ms) fails for six of
seven fixtures on the user's host, with I6r at 2.5 ms to 10.3 ms p95 and I6
at most 0.562 ms. Decision 7 named this risk.

Profile of I6r at `c0d23acb32f` (cProfile around `overlay.render_lines`,
direct procedure, 240 × 80 cells, cloud VM):

| Fixture | Segments per frame | Dominant cost |
| --- | ---: | --- |
| dense-single, dense-gradient | 80 | Per-line work of `StylesCache.render_line`: style property reads (`styles.border`, `outline`, `padding`, `gutter`), two `Strip` constructions, the line-filter call |
| dense-multicolor, exact-policy | 19,200 | `ANSIToTruecolor.apply` (`textual/filter.py:264-288`): a list comprehension that builds a new `Segment` for every segment; about 85 % of profiled time |

Causes, in Textual 8.2.8:

1. `Widget.render_lines` (`textual/widget.py:4271-4286`) calls
   `StylesCache.render_widget`. For each dirty line, `StylesCache.render_line`
   (`textual/_styles_cache.py:267-523`) calls the overlay's `render_line`,
   then `adjust_cell_length` (`:456`), and wraps the result in a new
   `Strip(post(line), width)` (`:520`).
2. `StylesCache.render` applies every app line filter to that new strip
   (`:240-241`). `Strip.apply_filter` caches per strip object
   (`textual/strip.py:454-469`), but the strip is new for every new frame, so
   the cache never hits. The app's default filter list is
   `[ANSIToTruecolor]` (`textual/app.py:610-612`).
3. `ANSIToTruecolor.truecolor_style` returns its input style unchanged when
   the style has no `dim` and every color has an RGB triplet
   (`textual/filter.py:231-262`). Prepared strips meet that condition for the
   default skin: each segment style is `base_style + Style(color="#rrggbb")`.
   The filter therefore rebuilds 19,200 equal segments per frame and changes
   nothing.

So I6r measures work that is an identity on prepared frames.

### Fix

`DrawbrailleOverlay` (`hermes_cli/tui/drawbraille_overlay.py`) gains a
`render_lines(crop)` override and two helpers. `render_line(y)` stays as
amendment P defines it and serves the styles-cache path.

**`_truecolor_fixed(style)`**, module function: returns true when
`style.dim` is false, and `style.color` and `style.bgcolor` are each `None`
or hold an RGB triplet. When it is true for `base_style`, it is true for
`base_style + Style(color="#rrggbb")`, because the sum takes its color from
the hex value and its `bgcolor` and `dim` from `base_style`.

**`_worker_direct_fill(style)`**, overlay method: returns the styles cache's
fill style, `self._styles_cache.get_inner_outer(*self.background_colors)[0]
.rich_style`, when every row of the table below says "identity". Otherwise it
returns `None`.

| Styles-cache step | Identity when |
| --- | --- |
| Border and padding (gutter) | `styles.gutter` is all zero |
| Outline | every edge type of `styles.outline` is empty |
| Hatch (`line_post`) | no `hatch` rule, or `hatch` is `"none"` |
| Tint and opacity (`post`) | `styles.tint.a` is 0 and `self.opacity` is 1.0 |
| Text opacity | `styles.text_opacity` is 1.0 |
| Line filters | every enabled filter is exactly `ANSIToTruecolor`, and `_truecolor_fixed` holds for the base style and the fill style |
| Hover link restyle | always: prepared segments carry no link id, so `Strip.style_links` returns the strip (`textual/strip.py:483-484`) |

An empty filter list (native ANSI color) also gives identity.

**`render_lines(crop)`**:

1. With no displayed frame, return `super().render_lines(crop)`.
2. Read `style = self.visual_style.rich_style` and
   `fill = self._worker_direct_fill(style)`. If `fill` is `None`, return
   `super().render_lines(crop)`; the styles cache then calls `render_line`
   per line as amendment P defines.
3. If `style` differs from the frame's `base_style`, call
   `_restyle_worker_frame` once for the call (amendment P, "Overlay"). If it
   returns `None`, return `super().render_lines(crop)`.
4. For each `y` in `crop.line_range`: strip `y` of the frame, passed through
   `adjust_cell_length(self.size.width, fill)`; or `Strip.blank(width, style)`
   when `y` is at or beyond the strip count. These are the lines that the
   styles cache builds for this widget when the table holds.
5. If `crop.column_span` is not `(0, width)`, crop each line to it, as
   `StylesCache.render` does (`textual/_styles_cache.py:251-253`).

When a frame row is exactly the content width, step 4 returns the prepared
strip object itself. The direct path does not touch the styles cache, so its
dirty lines stay dirty. A later fallback to `super().render_lines` therefore
renders every line that changed since the styles cache last ran.

Thread rules do not change: `render_lines` runs on the event loop, outside
the decoration callback, and reads no controller state except through
`restyle`.

### Behavior table

| Condition | Expected |
| --- | --- |
| Displayed frame, default skin and filters, no gutter, outline, hatch, tint, opacity, or text opacity | Direct path; `StylesCache.render_widget` not called; lines equal the styles-cache lines segment for segment |
| Same, row width equals the content width | The returned line is the prepared strip object |
| Same, partial crop | Lines cropped to `crop.column_span`, equal to the styles-cache result |
| `y` beyond the strip count | Blank strip of the content width in the base style |
| Padding or border, outline, hatch, tint, opacity below 1, text opacity below 1 | Styles-cache path through `render_line` |
| A `dim` base style, or an ANSI (non-triplet) base background | Styles-cache path |
| Any enabled filter other than `ANSIToTruecolor` (for example `Monochrome` under `NO_COLOR`, or `DimFilter`) | Styles-cache path |
| Base style changed while a frame is displayed | One rebuild per displayed frame, as amendment P; on the direct path the check runs once per `render_lines` call |
| `restyle` returns `False` or the rebuild raises | Displayed frame cleared; `Static` content through the styles cache |
| No displayed frame, or rows mode | Unchanged `Static` path |

### Tests (1)

- `test_prepared_render_lines_bypasses_styles_cache_only_when_identity` —
  mounted prepared overlay with `StylesCache.render_widget` wrapped to record
  calls.
  - For three crops (full region, `Region(1, 0, 3, 3)`, and
    `Region(0, 2, width, 4)`, which reaches beyond the strip count) the direct
    path records no `render_widget` call, and its `(cell_length, segments)`
    list equals `Static.render_lines` after `_styles_cache.clear()`.
  - A frame whose row fills the content width returns the prepared strip
    object (`is`).
  - Each of padding, border, outline, tint, opacity, text opacity, hatch,
    `dim` text style, an `ansi_red` background, and an appended `Monochrome`
    filter makes `_worker_direct_fill` return `None`, records exactly one
    `render_widget` call, and returns lines equal to the styles-cache lines.
    Undoing each condition restores the direct path.
  - Mutation record: removing any one identity check (gutter and outline,
    opacity, hatch, filter type, base-style truecolor, `dim`), serving blank
    lines in the fill style, skipping the column crop, or skipping
    `adjust_cell_length` makes this test fail. Nine mutations, nine failures.

The existing amendment P tests cover the restyle path through
`render_lines`: `test_prepared_frame_follows_overlay_lifecycle` and
`test_prepared_strips_render_same_cells_as_static_text` read cells through
`widget.render_lines` and now run on the direct path.

### Evidence (cloud VM, relative only)

These timings come from a shared cloud VM (Python 3.11, Textual 8.2.8,
Rich 14.3.3). They are not comparable with the user's i7-14700K table and
are not acceptance evidence. The user reruns
`scripts/benchmark_animation_publication.py` locally. Direct procedure, 30
warm-ups and 200 samples, p95 in ms, same VM, `c0d23acb32f` against this
change:

| Fixture | I6r before | I6r after | I6 + I6r before | I6 + I6r after | Gate before | Gate after |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| dense-single 200 × 60 | 3.473 | 0.109 | 4.117 | 0.367 | fail | pass |
| dense-single 240 × 80 | 1.979 | 0.134 | 2.386 | 0.410 | fail | pass |
| dense-gradient 200 × 60 | 2.071 | 0.101 | 2.362 | 0.345 | fail | pass |
| dense-gradient 240 × 80 | 2.869 | 0.107 | 3.318 | 0.360 | fail | pass |
| dense-multicolor 200 × 60 | 24.696 | 0.123 | 25.296 | 0.477 | fail | pass |
| dense-multicolor 240 × 80 | 36.345 | 0.126 | 37.063 | 0.486 | fail | pass |
| exact-policy 240 × 80 | 24.666 | 0.160 | 25.394 | 0.528 | fail | pass |

Read the ratios only. This VM is slower than the user's host: dense-single
200 × 60 fails here before the change and passes there. I6r p95 falls by a
factor of 15 to 32 for the 80-segment fixtures and 150 to 290 for the
19,200-segment fixtures. I6 p95 also falls (for example 0.994 ms to 0.372 ms
for dense-multicolor 240 × 80); inference: the event loop no longer
allocates about 20,000 segments per frame, so fewer collector passes land in
I6. Not verified.

A full run of the unchanged benchmark script on this change, same VM, gives
`accepted: true` for all seven fixtures. Every ordinary-subscriber run
returns `(True, "passed")` with 230 applications and no suspension; its I6
p95 is 0.396 ms to 0.577 ms and its ungated I6r p95 is 0.169 ms to
0.207 ms. The raw record is `.handoff/c1b/benchmark-cloud-amendment-Q.json`.
It is cloud evidence only and does not replace the user's local run.

### Evidence (user's host)

The unchanged benchmark script at `fe33f02c3c6` on the user's
i7-14700K reports top-level `accepted: true` at `2026-10-11T19:28:30Z`. The
direct I6 + I6r p95 is 0.146 ms to 0.569 ms for the seven fixtures, against
1.634 ms to 10.876 ms before this change. Every ordinary run passes with 230
applications and no suspension. Table: `docs/animation-workers-c1b.md`,
"Amendment Q". Raw record: `.handoff/c1b/benchmark-pc-amendment-Q.json`.

## Implementation order

One step: the helpers, the override, then the test. It depends only on
amendment P.

## Scope and rollback

Scope: `hermes_cli/tui/drawbraille_overlay.py`,
`tests/tui/test_animation_worker_publication.py`, this file, the cloud
benchmark record, and the `tui-development` skill files. The
benchmark script does not change: I6r still times `overlay.render_lines` on
the full content region.

Rollback: delete `render_lines`, `_worker_direct_fill`, `_truecolor_fixed`,
the two new imports (`ANSIToTruecolor`, `Strip`), and the test. Amendment P
then serves every line through the styles cache again.

## What this does not settle

- I7 (paint) stays unmeasured. The compositor still turns every segment into
  terminal output; this change only removes the styles-cache work before
  that. The live run of Frame B, §FS-3 owns I7.
- Under `NO_COLOR`, `TEXTUAL_FILTERS=dim`, a dim or ANSI-colored skin, or an
  overlay with padding, border, outline, tint, or opacity, the overlay takes
  the styles-cache path and keeps amendment P's I6r cost. The benchmark
  fixtures use the default filters and a fill overlay without a border.
- This draft depends on Textual internals: `Widget._styles_cache`,
  `StylesCache.get_inner_outer`, and the identity of `ANSIToTruecolor` for
  truecolor styles. A Textual upgrade must rerun the test above.
- Enabling adapters still needs C1a's full acceptance gate on the user's
  host, and the later change that removes rows mode.
