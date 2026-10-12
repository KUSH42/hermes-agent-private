# C1b amendment Q — serve prepared lines without the styles cache

**Status:** IMPLEMENTED
**Implementation:** complete (prepared mode only)
**Acceptance:** partial: the P-2 publication benchmark passed on the user's
host (all seven fixtures, `2026-10-11T19:28:30Z`); paint (I7), live CPU, and
input latency are unmeasured
**Parent:** `2026-10-11-textual-animation-workers-spec-C1b.md`, amendment P
(P-1 "Overlay", P-2 interval I6r, decision 7)
**Source revision:** `c0d23acb32f`
**Test file:** `tests/tui/test_animation_worker_publication.py`
**Estimated tests:** 4

It was written and implemented in one cloud session at the user's request.
The user approved it on 2026-10-12 after 18 review passes and marked it
IMPLEMENTED the same day; see "Review record". It changes prepared-mode rendering. Rows mode
keeps amendment P's `update` order (release after `Static.update`); a test
pins that.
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
| dense-multicolor, exact-policy | 19,200 | `ANSIToTruecolor.apply` (`textual/filter.py:264-288`): a list comprehension that builds a new `Segment` for every segment; about 88 % of profiled time |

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
`render_lines(crop)` override (`:1048`), a `_set_dirty` override (`:1008`),
and three helpers: `_truecolor_fixed` (`:398`), `_served_worker_frame`
(`:1014`), and `_worker_direct_fill` (`:1078`). `render_line` (`:1038`),
`_restyle_worker_frame` (`:1101`), `_release_displayed_worker_text`
(`:997`), `update` (`:1121`), and `on_unmount` (`:619`) are amendment P's. Q
changes `render_line` to read the served frame (below), changes
`_restyle_worker_frame`, `_release_displayed_worker_text`, `update`, and
`on_unmount` as the served-frame table states, and moves `render_line`'s
local `from textual.strip import Strip` to module level. `render_line(y)` serves
the styles-cache path.

**Served frame.** The overlay keeps a second attribute, `_worker_served`,
beside amendment P's displayed frame `_worker_frame`. `render_line` and
`render_lines` draw `_worker_served` only; it is the frame of the last full
repaint. `_worker_frame` stays the frame that the controller's ledger holds.

| Event | `_worker_served` becomes |
| --- | --- |
| `_set_dirty()` with no region (`:1008`): `Widget.refresh()` with no region outside a clock callback, the clock's dirty flush, a size change (`Widget._size_updated`), a style reset | `_worker_frame`, which can be `None` |
| `_set_dirty(*regions)` with regions | unchanged |
| A refresh inside a clock callback (swap, release, style change): `FrameRefreshMixin.refresh` only marks the overlay dirty | unchanged until the flush |
| `_release_displayed_worker_text()` (`:997`) | unchanged; `_worker_frame` becomes `None` |
| `update(...)` (`:1121`), prepared mode | releases first, then `Static.update` refreshes: `None` at that full repaint |
| `update(...)`, prepared mode, `Static.update` raises | The exception propagates; `controller.replaced` was called once; `_worker_frame` is `None`; `_worker_served` is unchanged and uncharged until the next full repaint (the declared uncharged frame). Test: `test_prepared_update_releases_first_when_static_update_raises` |
| `update(...)`, rows mode or before the worker starts | amendment P's order: `Static.update`, then release; a raising `Static.update` keeps the charge |
| `_restyle_worker_frame` keeps a rebuilt frame | the rebuilt frame |
| `_restyle_worker_frame` fails (`restyle` returns `False` or the build raises) | `None` at once; `Static` content shows |
| A display-only rebuild of a stale served frame (below) | the rebuilt copy; `None` if the build raises |
| `on_unmount` (`:619`) | `None`; the styles cache is cleared, because a remount at the same size calls no `_set_dirty()`. Test: `test_prepared_unmount_drops_served_frame_and_styles_cache` |

`_served_worker_frame(style)` (`:1014`), first matching row:

| Condition | Result |
| --- | --- |
| `_worker_served` is `None` | `None`; the caller shows `Static` content |
| `_worker_served.base_style == style` | `_worker_served` |
| `_worker_served is _worker_frame` | `_restyle_worker_frame(_worker_served, style)` (amendment P; controller `restyle`) |
| otherwise (a stale served frame: a swap or release is pending) | a display-only copy `replace(served, strips=build_palette_strips(served.rows, style), base_style=style)`, stored as `_worker_served`; no controller call and no ledger change. A raising build logs with `_log.exception` and gives `None` |

Reason: `_tick` step 10 swaps a frame and calls `refresh()`
(`drawbraille_overlay.py:1268`). Inside a clock callback,
`FrameRefreshMixin.refresh` (`animation.py:698-708`) only marks the overlay
dirty; the real `Widget.refresh` runs at the clock's dirty flush
(`animation.py:685`), which the frame budget can delay by event-loop turns.
Until then the styles cache keeps the previous frame's lines. A partial
compositor render in that window, for example when a widget under the
overlay repaints, would otherwise draw the new frame for the crop only and
the old frame elsewhere. The same holds for a release or a style change in a
callback. Promoting only at the full repaint keeps every path on one frame.
Two exceptions show `Static` content at once: a failed controller restyle,
as amendment P defines (a raising build logs with `_log.exception`; `restyle`
returning `False` is silent), and a display-only rebuild that raises, which
logs with `_log.exception`. The three transitions of `_worker_served` to `None` outside `_set_dirty`
clear the styles cache. The two failure branches do it because inside a
clock callback the cache can still hold the dropped frame's rows.
`on_unmount` does it because Textual keeps `Widget._size` across removal, so
a remount at the same size calls no `_set_dirty()`.
The failure can be reached from `render_lines` or from a direct
`render_line` call, such as the compositor's hit test
(`textual/_compositor.py:930`). `render_lines` resolves the served frame
before it draws any line (step 2 below), so every line it returns is
`Static` content. That does not cover the
terminal: a partial compositor update writes only its dirty rows
(`textual/_compositor.py:1165-1186`), so inside a clock callback the terminal
can keep rows of the dropped frame beside `Static` content until the
overlay's update after the clock's flush. This declared exception covers
these two failure paths.

Independently of Q, after `_set_dirty()` promotes a frame and before the screen
handles the overlay's `messages.Update` (`textual/widget.py:4564-4567`), a
partial compositor update for another widget writes the new frame only in
its own dirty spans, so the terminal can show rows of two frames
until the screen composites the overlay's own `messages.Update` (normally
the next screen update), on every path. This is Textual's refresh latency;
amendment P has it too, and Q does not close it.

Ledger: `swap` and `_release_displayed_worker_text` remove the previous
displayed frame from the controller's ledger at once. Until the next full
repaint the overlay can still hold that frame, or a display-only copy of it,
as `_worker_served`, uncharged. That is at most one frame per overlay, and it
can outlive its owner's release until the repaint. This is a declared
difference from amendment P's ledger and from the parent's "Peak storage
outside the ledger" (P-3), which count every frame the overlay holds.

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
| `BLANK` short cut (`textual/widget.py:4280-4283`) | always: `DrawbrailleOverlay.BLANK` is the `Widget` default, false |

An empty filter list (native ANSI color) also gives identity.

**`render_lines(crop)`**:

1. With no served frame (`_worker_served` is `None`), return
   `super().render_lines(crop)`.
2. Read `style = self.visual_style.rich_style` and
   `frame = self._served_worker_frame(style)`, once for the call. If it is
   `None`, return `super().render_lines(crop)`; a failed restyle or
   display-only rebuild has already cleared the styles cache.
3. `fill = self._worker_direct_fill(style)`. If `fill` is `None`, return
   `super().render_lines(crop)`; the styles cache then calls `render_line`
   per line, which reads the frame resolved in step 2.
4. For each `y` in `crop.line_range`, with `(width, height) = self.size`,
   the first matching row gives the line:

   | Row | Line | Styles-cache source |
   | --- | --- | --- |
   | `y >= height` | `Strip.blank(width, fill)` | below the content (`textual/_styles_cache.py:457-458`) |
   | `y < len(frame.strips)` | `frame.strips[y].adjust_cell_length(width, fill)` | `render_line(y)` then `:456` |
   | otherwise | `Strip.blank(width, style)` | `render_line(y)` past the frame |

   These are the lines that the styles cache builds for this widget when the
   identity table holds. A frame can hold more rows than `height` after the
   overlay shrinks and before the next frame.
5. If `crop.column_span` is not `(0, width)`, crop each line to it, as
   `StylesCache.render` does (`textual/_styles_cache.py:251-253`).

When a frame row is exactly the content width, step 4 returns the prepared
strip object itself. `Widget._set_dirty()` with no region clears the styles
cache (`textual/widget.py:2699-2702`) at the same moment that the served
frame is promoted, so the direct path and the styles cache always draw the
same frame. The direct path adds no cache entries.

Thread rules do not change: `render_lines` runs on the event loop, outside
the decoration callback, and reads no controller state except through
`restyle`.

### Behavior table

| Condition | Expected |
| --- | --- |
| Displayed frame, default skin and filters, no gutter, outline, hatch, tint, opacity, or text opacity | Direct path; `StylesCache.render_widget` not called; lines equal the styles-cache lines segment for segment |
| Same, row width equals the content width | The returned line is the prepared strip object |
| Same, partial crop | Lines cropped to `crop.column_span`, equal to the styles-cache result |
| `y` beyond the strip count, inside the content height | Blank strip of the content width in the base style |
| `y` at or beyond the content height, including frame rows after a shrink | Blank strip of the content width in the fill style |
| Padding or border, outline, hatch, tint, opacity below 1, text opacity below 1 | Styles-cache path through `render_line` |
| A `dim` base style, or an ANSI (non-triplet) base foreground or background | Styles-cache path |
| A truecolor base style over an ANSI ancestor background (non-triplet fill) | Styles-cache path |
| Any enabled filter other than `ANSIToTruecolor` (for example `Monochrome` under `NO_COLOR`, or `DimFilter`) | Styles-cache path |
| `app.ansi_color = True` (no enabled filter) | Direct path; lines equal the styles-cache lines |
| Base style changed while a frame is displayed | One rebuild per displayed frame, as amendment P; on the direct path the check runs once per `render_lines` call |
| `restyle` returns `False` or the rebuild raises | Displayed frame cleared; styles cache cleared; `Static` content in every rendered line |
| Either failure inside a clock callback, during a partial compositor update | Declared exception: the terminal shows `Static` content in the dirty rows and keeps the dropped frame's other rows until the overlay's update after the flush |
| Any promotion (swap, release, style change, `update`), before the screen handles the overlay's `messages.Update` | Textual refresh latency, not Q's: a partial update for another widget writes the new frame only in its dirty spans, until the screen composites the overlay's own `messages.Update` (normally the next screen update) |
| Restyle failure reached through a direct `render_line` call inside a clock callback (compositor hit test) | Styles cache cleared in the failure branch; the next `render_lines` returns `Static` content in every line |
| Frame swapped inside a clock callback, before the clock's dirty flush | Every render, full or partial, direct or styles-cache, draws the previously served frame; the new frame shows after the flush's full repaint |
| Base style changed inside a clock callback while a swap is pending | The served frame is rebuilt in the new style for display only, with no ledger change; after the flush the new frame is restyled once through the controller |
| Display-only rebuild raises while a swap is pending | `_log.exception`; `_worker_served` is `None`; styles cache cleared; `Static` content in every rendered line, on both paths, with neither the served nor the pending frame's glyphs; the pending frame shows after the flush |
| Display-only rebuild raises while only a release is pending | `_log.exception`; `_worker_served` is `None`; styles cache cleared; `Static` content in every rendered line, and still after the flush. Test: the release-only raising step |
| Release inside a clock callback, with or without a new swap, before the flush | Every render draws the previously served frame; after the flush the new frame, or `Static` content when none was swapped |
| `update(...)` outside a clock callback | `Static` content at once |
| Rows mode, `Static.update` raises inside `update(...)` | The exception propagates; `controller.replaced` is not called; `_worker_display_owner` is unchanged |
| No displayed frame, or rows mode | Unchanged `Static` path |

### Tests (4)

- `test_prepared_render_lines_bypasses_styles_cache_only_when_identity` —
  mounted prepared overlay with `StylesCache.render_widget` wrapped to record
  calls.
  - For four crops (full region, `Region(1, 0, 3, 3)`,
    `Region(0, 2, width, 4)`, which reaches beyond the strip count, and
    `Region(0, height - 1, width, 2)`, which reaches below the content) the
    direct path records no `render_widget` call, and its
    `(cell_length, segments)` list equals `Static.render_lines` after
    `_styles_cache.clear()`.
  - A frame whose row fills the content width returns the prepared strip
    object (`is`).
  - With `app._anim_clock.in_callback` true, a second frame is swapped:
    `_worker_frame` is the new frame, but a partial direct crop shows the
    old frame's glyphs and `render_line(0)` is the old frame's strip. After
    `widget.refresh()` outside the callback, both return the new frame's
    strip. Serving `_worker_frame` without promotion fails this step.
  - Inside that callback, a region refresh (`widget.refresh(Region(0, 0,
    width, 1))`) passes through `FrameRefreshMixin`; `render_line(0)` is
    still the served frame's strip and a partial crop shows its glyphs.
    Promoting on a region refresh fails this step.
  - Inside the callback, a third frame is swapped and the background is
    set to `#202020`: a partial crop and `render_line(0)` show the second
    frame's glyphs on a `#202020` background, `_worker_frame` is the
    unrestyled third frame, and the controller's displayed slot holds it.
    After `widget.refresh()` both paths show the third frame, restyled.
  - Inside the callback, a fourth frame is swapped while `build_palette_strips`
    raises and the background changes: neither path shows the served or the
    pending frame's glyphs, `_worker_served` is `None`, and the log holds
    "animation served frame restyle failed". After `widget.refresh()` the
    fourth frame shows.
  - The same failure on the styles-cache path with a warm cache: a
    three-row frame is drawn with a `red 50%` tint, then inside the
    callback a new frame is swapped, the rebuild raises, the background
    changes, `render_line(1)` runs as the compositor's hit test would, and a
    row-0 region refresh runs. No row of a full
    `render_lines` holds either frame's glyphs. This checks the returned
    lines only; what a partial compositor update writes is the declared
    exception above. After the flush the new frame shows.
  - The controller-restyle failure through `render_line`: a three-row
    frame drawn with the tint and a warm cache; inside the callback
    `controller.restyle` returns `False`, the background changes,
    `render_line(1)` and a row-0 region refresh run. `_worker_served` and
    `_worker_frame` are `None`, and no row of a full `render_lines` holds
    the frame's glyphs. After the flush the glyphs stay gone.
  - Inside the callback, a release alone keeps the served glyphs on the
    direct path with no `render_widget` call; after `widget.refresh()`,
    `_worker_served` is `None` and the glyphs are gone.
  - Inside the callback, a release alone, then a raising
    `build_palette_strips` and a background change: no frame glyph shows,
    `_worker_served` is `None`, and the log holds "animation served frame
    restyle failed"; after `widget.refresh()` still no frame glyph.
  - Inside the callback, a release and a fifth swap keep the served glyphs,
    also with a `red 50%` tint that forces the styles-cache path; after
    `widget.refresh()` the fifth frame shows.
  - Each of padding, border, outline, tint, opacity, text opacity, hatch,
    `dim` text style, an `ansi_red` foreground, an `ansi_red` background, an
    `ansi_blue` screen background under the overlay's default background, and
    an appended `Monochrome` filter makes `_worker_direct_fill` return
    `None`, records exactly one `render_widget` call, and returns lines equal
    to the styles-cache lines. Undoing each condition restores the direct
    path.
  - With `app.ansi_color = True`, `app.get_line_filters()` is empty,
    `_worker_direct_fill` returns a fill style, and the direct lines record
    no `render_widget` call and equal the styles-cache lines.
  - After a six-row frame and a shrink below six rows, a crop from the last
    content row past the content records no `render_widget` call and equals
    the styles-cache lines.
  - Mutation record, each applied alone: dropping the gutter check, the
    outline check, the tint check, the text-opacity check, the opacity check,
    the hatch check, the filter-type check, the base-style `_truecolor_fixed`
    call, the `dim` clause, the foreground-triplet clause, or the
    background-triplet clause; serving blanks past the frame in the fill
    style; serving blanks below the content in the base style; serving frame
    rows below the content; skipping the column crop; or skipping
    `adjust_cell_length`; returning `None` for an empty filter list; or
    dropping the fill-style `_truecolor_fixed` call; or removing the
    served-frame promotion (drawing `_worker_frame` directly); restyling the
    newest frame through the controller while the served frame is stale;
    clearing `_worker_served` on release; gating `render_lines` on
    `_worker_frame`; promoting on a region refresh; drawing a stale served
    frame unrestyled; letting a raising display-only rebuild propagate; not
    logging that failure; returning the pending frame after that failure;
    skipping the styles-cache clear in the display-only rebuild's failure
    branch; skipping it in the controller restyle's failure branch; or
    keeping the stale served frame when its display-only rebuild raises
    while only a release is pending. Thirty mutations, thirty failures. Three more
    are caught by `test_prepared_frame_follows_overlay_lifecycle`: releasing
    after `Static.update` in prepared-mode `update` (also caught by
    `test_prepared_update_releases_first_when_static_update_raises`), and keeping the served frame when the
    controller restyle fails; and by
    `test_rows_update_keeps_charge_when_static_update_raises`: releasing
    first in rows mode. Two more are caught by
    `test_prepared_unmount_drops_served_frame_and_styles_cache`: dropping
    the served-frame reset in `on_unmount`, and dropping its cache clear.

- `test_rows_update_keeps_charge_when_static_update_raises` — mounted
  rows-mode overlay with one published frame; `Static.update` patched to
  raise. `widget.update('x')` raises, `controller.replaced` has no call, and
  `_worker_display_owner` is still `(controller, owner_id)`.
- `test_prepared_update_releases_first_when_static_update_raises` — mounted
  prepared overlay with one applied and repainted frame; `Static.update`
  patched to raise. `widget.update('x')` raises, `controller.replaced` has
  one call, `_worker_frame` is `None`, and `_worker_served` is still the
  served frame; after `widget.refresh()` it is `None`.
- `test_prepared_unmount_drops_served_frame_and_styles_cache` — mounted
  prepared overlay with one frame drawn through the styles cache (`red 50%`
  tint); after `await widget.remove()`, `_worker_served` is `None` and
  `_styles_cache._cache` is empty.

The existing amendment P tests cover the restyle path through
`render_lines`: `test_prepared_frame_follows_overlay_lifecycle` and
`test_prepared_strips_render_same_cells_as_static_text` read cells through
`widget.render_lines` and now run on the direct path. Removing the restyle
step from `render_lines` makes `test_prepared_frame_follows_overlay_lifecycle`
fail.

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
factor of 15 to 32 for the single-color-per-row fixtures (60 or 80
segments per frame) and 150 to 290 for the multicolor fixtures (about 12,000
or 19,200 segments per frame). I6 p95 also falls (for example 0.994 ms to 0.372 ms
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

Both benchmark records measure `fe33f02c3c6`, before the review passes. Pass
2 changed `render_lines` to serve fill blanks for `y >= height`; that adds
one integer comparison per line and changes no benchmark fixture's output,
because the fixtures fill the content exactly. Passes 8 and 9 added the
`_set_dirty` override and the served-frame lookup to every render, a few
dictionary reads per call; pass 12 moved that lookup ahead of the identity
check. On the cloud VM the direct procedure after pass 12 gives I6 + I6r
p95 of 0.302 ms to 0.567 ms for the seven fixtures, all passing
(`.handoff/c1b/benchmark-cloud-amendment-Q-direct-review.json`, p95 summary
only, direct procedure only). Inference, not measured on the user's host:
the cost change is negligible. The user reruns
`scripts/benchmark_animation_publication.py` on the commit that contains the
review fixes to confirm.

## Implementation order

One step: the helpers, the override, then the tests. It depends only on
amendment P.

## Scope and rollback

Scope: `hermes_cli/tui/drawbraille_overlay.py`,
`tests/tui/test_animation_worker_publication.py`, this file, the cloud and
PC benchmark records in `.handoff/c1b/` (including
`benchmark-pc-amendment-Q.md` and
`benchmark-cloud-amendment-Q-direct-review.json`), the five amendment Q
pointers of the parent snapshot (P-1 release bullet, P-1 `render_line`
paragraph, P-1 lifecycle row for `self.update(...)`, P-2 I6r row, P-3 "Peak
storage outside the ledger")
`.handoff/c1b/2026-10-11-textual-animation-workers-spec-C1b.md`,
`docs/animation-workers-c1b.md`, and the `tui-development` skill files
(`SKILL.md`, `references/frame-scheduling.md`, `references/changelog.md`). The
benchmark script does not change: I6r still times `overlay.render_lines` on
the full content region.

Q changes the "Included work" of I6r in amendment P-2's interval table (parent
spec, P-2 "Fix"): when `_worker_direct_fill` returns a fill style, I6r is the
direct `render_lines` path of this amendment; otherwise it stays "`render_line`
for each row and the styles-cache work". The parent's design-evidence remark
that a full `render_lines` call runs the styles cache and the line filters
holds only for the fallback. The repo snapshot of the parent spec carries a
pointer to this amendment at that row.

Rollback: delete `render_lines`, `_set_dirty`, `_served_worker_frame`,
`_worker_direct_fill`, `_truecolor_fixed`, the `_worker_served` writes, the
`ANSIToTruecolor` import, the `_styles_cache.clear()` calls in both failure
branches and in `on_unmount`,
`test_prepared_render_lines_bypasses_styles_cache_only_when_identity`,
`test_prepared_update_releases_first_when_static_update_raises`, and
`test_prepared_unmount_drops_served_frame_and_styles_cache`.
Keep `test_rows_update_keeps_charge_when_static_update_raises`, which passes
under amendment P's order. Return `render_line` to read
`_worker_frame` and restyle it as amendment P defines, and return `update` to
release after `Static.update`. Keep the module-level `Strip` import, which
`render_line` (`:1045`) now uses. Remove four of the five amendment Q pointers
from the parent snapshot: the P-1 "Overlay" release bullet, the P-1
`render_line` paragraph, the P-1 lifecycle row for `self.update(...)`, and
P-3 "Peak storage outside the ledger". Revert the fifth, the P-2 I6r row,
to "`render_line` for each row and the
styles-cache work", mark the "Amendment Q" section of
`docs/animation-workers-c1b.md` as rolled back and rewrite its opening
paragraph (lines 4-7) to say that the prepared-mode benchmark fails on I6r
under amendment P and that amendment Q's pass was rolled back, and remove the `render_lines`
bullet from `skills/tui-development/SKILL.md` and the "Prepared-mode
`render_lines`" section from
`skills/tui-development/references/frame-scheduling.md`. Add a
`references/changelog.md` entry that records the rollback, and keep the
original entry as history. Amendment P
then serves every line through the styles cache again.

## What this does not settle

- I7 (paint) stays unmeasured. The compositor still turns every segment into
  terminal output; this change only removes the styles-cache work before
  that. The live run of Frame B, §FS-3 owns I7.
- The overlay takes the styles-cache path, and keeps amendment P's I6r cost,
  under any of: padding or border, outline, hatch, tint, opacity, or text
  opacity on the overlay; any enabled filter other than `ANSIToTruecolor` (for
  example under `NO_COLOR` or `TEXTUAL_FILTERS=dim`); a dim base style; or a
  non-triplet base or fill color, such as an ANSI-colored skin or an ANSI
  ancestor background. The benchmark fixtures use the default filters and a
  fill overlay without a border.
- This draft depends on Textual internals: `Widget._styles_cache`,
  `StylesCache.get_inner_outer`, and the identity of `ANSIToTruecolor` for
  truecolor styles. A Textual upgrade must rerun the test above.
- Enabling adapters still needs C1a's full acceptance gate on the user's
  host, and the later change that removes rows mode.

## Review record

### Pass 1 — author self-review

Found 0 HIGH, 1 MEDIUM, 4 LOW; all fixed.

- MEDIUM: a crop line at or below the content height got the base style; the
  styles cache gives the fill style there. Fixed in code and test (fourth
  crop).
- LOW: the profile share was 88 %, not 85 %.
- LOW: the `BLANK` short cut of `Widget.render_lines` was not listed.
- LOW: no test showed that the restyle step on the direct path is covered;
  the mutation record now names the lifecycle test.
- LOW: the scope omitted the PC record and the evidence document.

### Pass 2 — fresh reviewer

Found 0 HIGH, 1 MEDIUM, 3 LOW; all fixed.

- MEDIUM: no test case gave the base style a non-triplet foreground, and the
  mutation record overstated coverage. Added the `ansi_red` foreground case,
  reran every mutation, and rewrote the record.
- LOW: frame rows at or below the content height were served as frame rows;
  the styles cache serves fill blanks there. Code now tests `y >= height`
  first; the test adds a shrink case.
- LOW: the `tui-development` skill reference still described the old blank
  rule. Updated.
- LOW: the dirty-line explanation named the wrong mechanism; `refresh()`
  clears the styles cache. Reworded.

### Pass 3 — fresh reviewer

Found 0 HIGH, 0 MEDIUM, 5 LOW; all fixed. The reviewer traced the direct
path against Textual 8.2.8 and probed 17 further style configurations; every
configuration that takes the direct path matched the styles cache.

- LOW: the refresh citation named `StylesCache.set_dirty`; the real path is
  `Widget._set_dirty` (`textual/widget.py:2699-2702`). Added line numbers for
  the new code.
- LOW: `docs/animation-workers-c1b.md` still said nine mutations. Updated.
- LOW: the evidence did not say that both benchmark records predate the
  pass-2 change. Added.
- LOW: the empty-filter-list identity had no table row and no test. Added
  both, and the mutation that would break it.
- LOW: amendment P-2's I6r definition did not point to this amendment.
  Stated the change here and added a pointer in the parent snapshot.

### Pass 4 — fresh reviewer

Found 0 HIGH, 1 MEDIUM, 2 LOW; all fixed. The reviewer re-applied all 17
mutations, probed 15 further style configurations, and confirmed every line
citation and benchmark number.

- MEDIUM: the rollback deleted the module-level `Strip` import, which
  amendment P's `render_line` now uses. Rollback keeps it; Fix states the
  move.
- LOW: the refresh mechanism held only outside a clock callback; inside one,
  `FrameRefreshMixin` defers the real refresh. Reworded.
- LOW: the scope omitted the parent snapshot and the PC benchmark note.
  Added.

### Pass 5 — fresh reviewer

Found 0 HIGH, 1 MEDIUM, 2 LOW; all fixed. The reviewer probed 11 further
style configurations and checked that the rollback leaves the other 75 tests
of the publication file passing.

- MEDIUM: the fill-style `_truecolor_fixed` check is reachable (an ANSI
  ancestor background under the overlay's default background gives a
  triplet base style and a non-triplet fill), and the spec's reason for its
  surviving mutation was false. Added the test case and table row; the
  mutation now fails; eighteen mutations in the record.
- LOW: the fallback set was described three different ways. The spec and
  the evidence document now list the full set.
- LOW: the rollback left the parent pointer, the evidence section, and the
  skill notes describing removed code. The rollback now covers them.

### Pass 6 — fresh reviewer

Found 0 HIGH, 0 MEDIUM, 1 LOW; fixed. The reviewer confirmed the direct path
against Textual 8.2.8, probed 11 further configurations, spot-checked the
mutations, and found every citation and benchmark number correct.

- LOW: the skill changelog entry listed an incomplete fallback set and was
  missing from the scope and the rollback. Fixed in all three places.

### Pass 7 — fresh reviewer

Found 0 HIGH, 0 MEDIUM, 1 LOW; fixed. The reviewer confirmed the direct path
against Textual 8.2.8 with a further probe and found every citation, number,
rollback step, and fallback list consistent.

- LOW: the skill changelog put the whole I6r cost on the filter; for the
  80-segment fixtures the per-line styles-cache work dominates. Reworded.

### Pass 8 — fresh reviewer

Found 0 HIGH, 1 MEDIUM, 2 LOW; all fixed.

- MEDIUM: a frame swapped inside a clock callback defers the real refresh;
  a partial render in that window drew the new frame on the direct path
  while the styles cache held the old one, a torn frame. Added the served
  frame, promoted at every full repaint, for both `render_line` and
  `render_lines`, with its ledger note, table rows, test step, and mutation.
  The cloud direct gate still passes for all seven fixtures with the change
  (I6 + I6r p95 0.336 ms to 0.623 ms).
- LOW: the rollback left the evidence document's opening paragraph claiming
  a pass. The rollback now rewrites it.
- LOW: the segment counts held only at 240 × 80. Reworded by fixture kind.

### Pass 9 — fresh reviewer

Found 0 HIGH, 2 MEDIUM, 2 LOW; all fixed.

- MEDIUM: a style change inside a clock callback while a swap was pending
  restyled the newest frame and drew it, a torn frame. A stale served frame
  is now rebuilt for display only.
- MEDIUM: a release inside a callback cleared the served frame at once, so a
  partial render drew `Static` content on the direct path and cached frame
  lines on the styles-cache path. The served frame now stays until the full
  repaint; `update` releases before `Static.update`; `on_unmount` and a
  failed controller restyle clear it.
- LOW: the parent snapshot had no pointer at P-1 "Overlay" and P-3 "Peak
  storage outside the ledger". Added both.
- LOW: the evidence named only pass 2 as a change after the records. Added
  passes 8 and 9 with a cloud direct summary.

### Pass 10 — fresh reviewer

Found 0 HIGH, 0 MEDIUM, 3 LOW; all fixed. The reviewer confirmed both main
questions: every render draws one consistent frame, and the direct path
matches the styles cache. It checked every Textual caller of `_set_dirty`,
the clock flush, hide and show, resize, unmount, release and re-swap, and
rows mode.

- LOW: the mutation record listed 22 mutations while claiming 23. The
  region-refresh mutation below makes it 23; the evidence document's 25
  adds the two lifecycle-test mutations.
- LOW: the parent's P-1 release bullet and `self.update(...)` lifecycle row
  contradicted the served frame without a pointer. Added both pointers, and
  both to the scope and the rollback.
- LOW: no test covered "region refresh promotes nothing". Added the step and
  the mutation.

The loop reached 10 passes. Per-pass counts (HIGH/MEDIUM/LOW): 0/1/4,
0/1/3, 0/0/5, 0/1/2, 0/1/2, 0/0/1, 0/0/1, 0/1/2, 0/2/2, 0/0/3. No pass has
reported zero findings, so the amendment stays DRAFT.

### Pass 11 — fresh reviewer

Found 0 HIGH, 1 MEDIUM, 2 LOW; all fixed.

- MEDIUM: the pending-swap step did not assert the `#202020` background on
  the direct path, so drawing a stale served frame unrestyled survived.
  Added the assertion and the mutation.
- LOW: a raising display-only rebuild showed `Static` content at once, an
  exception the Fix section did not declare. Declared it, added the behavior
  row, the test step, and two mutations.
- LOW: the rollback said "the two amendment Q pointers" and listed four,
  with the I6r row "reverted above". It now names all five pointers.

Per-pass counts after pass 11: 0/1/4, 0/1/3, 0/0/5, 0/1/2, 0/1/2, 0/0/1,
0/0/1, 0/1/2, 0/2/2, 0/0/3, 0/1/2.

### Pass 12 — fresh reviewer

Found 0 HIGH, 2 MEDIUM, 1 LOW; all fixed. The reviewer confirmed line by
line that the direct path matches the styles cache where
`_worker_direct_fill` returns a fill style, and that every citation and
the five parent pointers match.

- MEDIUM: on the styles-cache path inside a clock callback, a failed
  restyle or display-only rebuild set `_worker_served` to `None` from
  `render_line` while the cache still held the served frame's rows; a
  region refresh then drew `Static` content in one row and the old frame
  in the rest. `render_lines` now resolves the frame first and clears the
  cache on `None`. Added the warm-cache test step and the mutation.
- MEDIUM: the raising-rebuild step accepted a render of the pending frame.
  It now rejects both frames' glyphs on both paths. Added the mutation.
- LOW: the test description named a "fifth frame" before the "fourth
  swap". Renumbered.

Per-pass counts after pass 12: 0/1/4, 0/1/3, 0/0/5, 0/1/2, 0/1/2, 0/0/1,
0/0/1, 0/1/2, 0/2/2, 0/0/3, 0/1/2, 0/2/1.

### Pass 13 — fresh reviewer

Found 0 HIGH, 1 MEDIUM, 0 LOW; fixed. The reviewer confirmed again that
the direct path matches the styles cache, that every citation and count
matches, and that the pass-12 mutations fail.

- MEDIUM: "Neither draws a mixed frame" held for the lines `render_lines`
  returns, not for the terminal. A partial compositor update writes only
  its dirty rows, so after a failed restyle inside a clock callback the
  terminal keeps rows of the dropped frame until the flush. The reviewer
  offered two fixes: keep drawing the old frame unrestyled until the flush,
  or declare the limit. Keeping the old frame would change amendment P's
  failed-restyle behavior and needs a repaint scheduled outside the
  render, so the spec declares the limit instead: the Fix paragraph, a
  behavior row, "every rendered line" in two rows, and the test
  description. The code is unchanged.

Per-pass counts after pass 13: 0/1/4, 0/1/3, 0/0/5, 0/1/2, 0/1/2, 0/0/1,
0/0/1, 0/1/2, 0/2/2, 0/0/3, 0/1/2, 0/2/1, 0/1/0.

### Pass 14 — fresh reviewer

Found 0 HIGH, 1 MEDIUM, 3 LOW; all fixed. The reviewer confirmed the direct
path, every citation, the counts, the parent pointers, and the rollback.

- MEDIUM: promotion happens when the full repaint is requested, but the
  screen composites the overlay only when it handles `messages.Update`. A
  partial update for another widget in that window writes the new frame in
  its dirty spans only, on every path. This is Textual's refresh latency
  and amendment P has it too. Declared it in the Fix section and the
  behavior table, and qualified "cannot tear" in the evidence document, the
  skill reference, and the changelog.
- LOW: the spec called the failed controller restyle "logged"; `restyle`
  returning `False` is silent. Reworded.
- LOW: the evidence document, skill reference, and changelog declared the
  terminal limit for one failure path; the spec declares two. Named both.
- LOW: the `update` reorder also ran in rows mode, the production path, so
  a raising `Static.update` released the charge early. `update` now keeps
  amendment P's order outside prepared mode. Added
  `test_rows_update_keeps_charge_when_static_update_raises` and its
  mutation.

Per-pass counts after pass 14: 0/1/4, 0/1/3, 0/0/5, 0/1/2, 0/1/2, 0/0/1,
0/0/1, 0/1/2, 0/2/2, 0/0/3, 0/1/2, 0/2/1, 0/1/0, 0/1/3.

### Pass 15 — fresh reviewer

Found 0 HIGH, 1 MEDIUM, 4 LOW; all fixed. The reviewer confirmed the
pass-14 `update` branch with two mutations, the direct path, every
citation, and the counts.

- MEDIUM: the cache clear ran only in `render_lines`, but the compositor's
  hit test calls `render_line` directly (`textual/_compositor.py:930`). A
  failure reached that way left the cache holding the dropped frame, and
  the next `render_lines` mixed it with `Static` content. Both failure
  branches now clear the cache; `render_lines` no longer needs its own
  clear. Added two test steps and replaced one mutation with two.
- LOW: "Tests (1)", "then the test", and the rollback's "the test" were
  stale after pass 14. Fixed; the rollback names which test to delete.
- LOW: no behavior row for a raising `Static.update` in prepared mode.
  Added it, marked untested.
- LOW: the evidence document and changelog said a failed controller
  restyle shows `Static` content "until the flush"; it stays until the next
  swap. Reworded.
- LOW: "up to one screen update period" is not a bound Textual guarantees.
  Replaced with "until the screen composites the overlay's own
  `messages.Update`" everywhere.

Per-pass counts after pass 15: 0/1/4, 0/1/3, 0/0/5, 0/1/2, 0/1/2, 0/0/1,
0/0/1, 0/1/2, 0/2/2, 0/0/3, 0/1/2, 0/2/1, 0/1/0, 0/1/3, 0/1/4.

### Pass 16 — fresh reviewer

Found 0 HIGH, 0 MEDIUM, 4 LOW; all fixed. The reviewer answered both main
questions yes: every glyph change of the served frame clears the styles
cache, and the direct path matches the styles cache. It checked every
Textual caller that can reach a failure branch and the pass-15 mutations.

- LOW: `update` was cited at `:1114`; it is at `:1117`. Fixed.
- LOW: a failed display-only rebuild while only a release is pending shows
  `Static` content after the flush too, not a pending frame. Added the row
  and fixed the evidence document and changelog.
- LOW: "Every transition of `_worker_served` to `None` outside
  `_set_dirty`" missed `on_unmount`, which needs no clear. Reworded.
- LOW: the prepared-mode raising `Static.update` row was untested. Added
  `test_prepared_update_releases_first_when_static_update_raises`.

Per-pass counts after pass 16: 0/1/4, 0/1/3, 0/0/5, 0/1/2, 0/1/2, 0/0/1,
0/0/1, 0/1/2, 0/2/2, 0/0/3, 0/1/2, 0/2/1, 0/1/0, 0/1/3, 0/1/4, 0/0/4.

### Pass 17 — fresh reviewer

Found 0 HIGH, 0 MEDIUM, 3 LOW; all fixed. Both main questions came out
yes; every citation, count, parent pointer, and rollback step matched.

- LOW: the pass-16 reason for `on_unmount` was false: Textual keeps
  `Widget._size` across removal, so a same-size remount calls no
  `_set_dirty()` and could draw cached rows of the dropped frame. Production
  composes the overlay once, so this could not happen today. `on_unmount`
  now clears the styles cache; added
  `test_prepared_unmount_drops_served_frame_and_styles_cache` and two
  mutations.
- LOW: the pass-16 release-only row was untested. Added the step and its
  mutation.
- LOW: the skill changelog named one of the tests. It now names all four
  and the `Static.update` raising pattern.

Per-pass counts after pass 17: 0/1/4, 0/1/3, 0/0/5, 0/1/2, 0/1/2, 0/0/1,
0/0/1, 0/1/2, 0/2/2, 0/0/3, 0/1/2, 0/2/1, 0/1/0, 0/1/3, 0/1/4, 0/0/4,
0/0/3. Pass 17 was the last pass under the user's cap.

### Pass 18 — fresh reviewer

Found 0 HIGH, 0 MEDIUM, 1 LOW; fixed. The reviewer confirmed the pass-17
fixes (including, by probe, that a same-size remount reuses cached rows),
rechecked earlier mutations, and answered both main questions yes.

- LOW: the Fix section still called the two failure branches "the only
  transitions ... that a later render can see", beside the `on_unmount`
  sentence. It now names all three transitions and why each clears the
  styles cache. Wording only; no code or test change.

Per-pass counts after pass 18: 0/1/4, 0/1/3, 0/0/5, 0/1/2, 0/1/2, 0/0/1,
0/0/1, 0/1/2, 0/2/2, 0/0/3, 0/1/2, 0/2/1, 0/1/0, 0/1/3, 0/1/4, 0/0/4,
0/0/3, 0/0/1.

### Approval

The user capped the loop at three passes after pass 14 and approved the
amendment on 2026-10-12, after pass 18 reported one LOW wording finding
(fixed) and no reviewer had reported zero findings. Status moved from DRAFT
to APPROVED. The user then asked for IMPLEMENTED: the code and its four tests
are on `feat/textual-migration` (`8c6c800`). Acceptance stays partial until
paint (I7), live CPU, and input latency are measured.
