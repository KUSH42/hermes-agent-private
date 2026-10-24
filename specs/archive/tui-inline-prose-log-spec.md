# Inline Prose Log — Custom RichLog with True Inline Images

**Status:** Draft (rev 3 — review complete, 0 issues)  
**Priority:** P1  
**Depends on:** kitty-graphics (implemented), math-charts (implemented)  
**Required by:** custom-emoji  
**Goal:** Provide `InlineProseLog`, a `CopyableRichLog` subclass that renders prose lines composed of mixed text + image spans, with images embedded inline at correct x-offsets within the text — not mounted as separate sibling widgets below.

---

## 2. Problem

Today's prose pipeline (`MessagePanel.response_log`, `ReasoningPanel`) writes one Rich `Text` object per line into `CopyableRichLog`. Inline image rendering is impossible because:

1. `Rich.Text` only carries character + style segments — no escape-sequence pass-through for image protocols.
2. Image-bearing widgets (`InlineImage`, `MathBlockWidget`) must be mounted as **siblings** of the prose log, not embedded within a line. This forces images to appear on their own line below the referencing text, breaking the visual flow expected of inline content (emoji, math, etc.).
3. `CopyableRichLog` only accepts `Text` via `write()`. There is no API to associate an image with an x-offset inside a line.

The custom-emoji spec needs `:pepeLaugh:` to render as a tiny image **at its position in the sentence** ("That's hilarious 🎭 lol"), not on the next line. Without this widget, emoji inline rendering is impossible — the spec would fall back to "image below text" or "halfblock-only inline" both of which are inferior UX.

This widget is also the foundation for future features: inline icons, status badges, file-type icons in path renderers, anything that needs picture-in-text.

---

## 3. Goals

1. `InlineProseLog` accepts mixed-content lines: lists of `TextSpan | ImageSpan` instead of just `Rich.Text`.
2. `render_line(y)` emits image protocol sequences (TGP/Sixel) at the correct x-offset within the rendered text row.
3. Images with `cell_height=1` render correctly inline (initial scope). `cell_height > 1` is deferred (see §4 Non-Goals); the halfblock encoder covers typical emoji with 2 pixel rows per terminal cell at `cell_height=1`.
4. Halfblock images are embedded as Rich `Text` segments (no protocol needed); TGP/Sixel images use control segments.
5. Plain prose (no image spans) takes a **zero-overhead** code path identical to the parent `CopyableRichLog`.
6. Clipboard copy (`_plain_lines`) substitutes image spans with their `alt_text` (e.g. `:pepeLaugh:`).
7. Selection highlighting works across mixed lines — image regions display the selection background but don't capture text characters.
8. Scroll, focus, and CSS behaviour identical to `CopyableRichLog`.

---

## 4. Non-Goals

- Replacing all uses of `CopyableRichLog` in the codebase. Only `MessagePanel.response_log` and `ReasoningPanel.reasoning_log` opt in.
- Animated images. Each image is a single static frame.
- Image hyperlinks / click-to-open. Emoji are decorative.
- Re-flowing images on terminal resize beyond cache invalidation + paint plan rebuild. Images are re-rendered at new cell dimensions but text reflow is left to the caller; the widget does not reflow the surrounding prose.
- Drag-to-resize images.
- Word-wrap that respects image atomicity (an image in a wrapped span may visually split across rows — initial implementation accepts this; complex wrapping is out of scope).
- `cell_height > 1` multi-row images. The initial implementation supports `cell_height=1` only. `cell_height > 1` requires writing continuation placeholder logical lines to RichLog (one per extra image row) so scroll accounting stays correct — deferred to a follow-up patch. Halfblock encoding for emoji handles 2 pixel rows per terminal cell with `cell_height=1` (no continuation needed for typical emoji sizes).
- Search highlighting across image spans (the existing `find_in_history` operates on `_plain_lines` which already substitutes alt_text, so this works for free).

---

## 5. Design

### 5.1 Span model

New module `hermes_cli/tui/inline_prose.py`.

```python
from dataclasses import dataclass
from pathlib import Path
from rich.text import Text

@dataclass(frozen=True)
class TextSpan:
    text: Text                # already-styled Rich Text fragment

@dataclass(frozen=True)
class ImageSpan:
    image_path: Path          # absolute path to image file
    cell_width: int           # rendered width in terminal cells
    cell_height: int = 1      # rendered height in terminal cells (only 1 supported in initial impl; >1 deferred)
    alt_text: str = ""        # plain-text fallback for clipboard / search / no-image terminals
    cache_key: str = ""       # stable key for renderer cache (defaults to str(path) if empty)

InlineSpan = TextSpan | ImageSpan
InlineLine = list[InlineSpan]
```

### 5.2 Image renderer cache

```python
@dataclass(frozen=True)
class _RenderMode:
    """Distinct renderer choice. Cache key component."""
    cap: GraphicsCap                 # TGP | SIXEL | HALFBLOCK | NONE
    placeholders: bool = False       # True only when cap=TGP and Kitty placeholder mode confirmed
    cell_px_w: int = 0               # cell pixel width at render time (resize invalidates)
    cell_px_h: int = 0               # cell pixel height at render time

class InlineImageCache:
    """Pre-renders image spans to per-row Strip data.

    Cache key: (span.cache_key, span.cell_width, span.cell_height, mode).
    LRU-capped at 256 entries.

    On eviction (TGP/placeholder entries only): emits the Kitty
    `delete_sequence(image_id)` to free terminal-side image storage.
    """

    def get_strips(self, span: ImageSpan, mode: _RenderMode) -> list[Strip]:
        """Return one Strip per cell_height row, each width-fitted to span.cell_width."""

    def invalidate_for_resize(self) -> None:
        """Called by InlineProseLog.on_resize when cell_px changes; flushes all entries
        whose mode.cell_px_w/cell_px_h differ from current."""
```

- One module-level `InlineImageCache` instance via lazy `_get_image_cache()`.
- Cache miss → load image (PIL), resize to `(cell_width × cell_px_w, cell_height × cell_px_h)` (using fallback 8×16 per cell when `_cell_px()` returns (0,0); see §13), dispatch by mode:
  - **TGP + placeholders**: see §5.2.1 below — emits a one-shot transmit-only sequence (no display) plus per-row `Strip` of placeholder cells. Image id allocated via `KittyRenderer._alloc_id` (existing, lock-protected).
  - **TGP no placeholders**: fall through to HALFBLOCK (TGP requires cursor positioning, breaks inline text flow).
  - **SIXEL**: fall through to HALFBLOCK (sixel DCS sequences move the cursor; cannot live inside a Strip mid-line).
  - **HALFBLOCK**: call existing `render_halfblock(image, max_cols=cell_width, max_rows=cell_height)` → returns `list[Strip]` directly (verified at kitty_graphics.py:509). Pass strips through unchanged.
  - **NONE**: synthesise `[Strip([Segment(alt_text.ljust(cell_width)[:cell_width])])]` repeated `cell_height` times.
- Each returned Strip is normalised to exactly `span.cell_width` cells via `strip.adjust_cell_length(span.cell_width)`.

#### 5.2.1 Kitty unicode-placeholder protocol (load-bearing detail)

When `mode.cap == TGP` and `mode.placeholders == True`:

1. **Transmit (one shot, on cache miss):** emit `\x1b_Gf=32,t=d,a=T,U=1,i={id},s={W},v={H},q=2;{base64_rgba_chunked}\x1b\\` where:
   - `f=32` = RGBA, `t=d` = direct, `a=T` = transmit-only (no immediate display),
   - `U=1` = enable Unicode placeholder mode for this image,
   - `i={id}` = image id from `KittyRenderer._alloc_id()`,
   - `s,v` = pixel width/height,
   - `q=2` = suppress responses,
   - chunked into 4096-byte b64 chunks per existing `_chunk_b64()` helper.
   The transmit emits zero visible cells — pure side-effect on terminal image storage.

2. **Per-row Strip (every paint):** for row `r` in `0..cell_height-1`, build a Strip of `cell_width` cells. Each cell's text is `U+10EEEE` (the placeholder character). Style carries:
   - **Foreground 24-bit color** = `(image_id_high8 << 16) | (image_id_mid8 << 8) | image_id_low8` — the image-id is encoded as a fake RGB color (Kitty intercepts on placeholder cells).
   - **Combining diacriticals appended to the placeholder char**: row diacritical from Kitty's row table (index `r`), column diacritical (index `c` for cell `c`), and a fourth diacritical for the high byte of image-id when id > 65535.
   The Strip text per cell looks like: `"\U0010EEEE\u0305\u0305..."` (placeholder + row diacritical + col diacritical), with `Style(color=Color.from_rgb(...))`.

3. **Implementation helper** `build_tgp_placeholder_strips(image_id, cell_width, cell_height) -> list[Strip]` is added to `kitty_graphics.py`. Diacritical tables come from Kitty's published placement spec (256 row codes + 256 col codes from the Unicode Combining Diacriticals Supplement block, U+0305..U+036F plus extensions).

4. **Image id reuse:** the cache holds `image_id` alongside the strips. On cache hit, no transmit; just return the cached strips. On cache eviction, emit `\x1b_Ga=d,d=I,i={id},q=2\x1b\\` to free terminal storage before discarding the entry.

5. **Probe** `_supports_unicode_placeholders()` lives in `kitty_graphics.py`: returns True iff `TERM == "xterm-kitty"` AND `KITTY_WINDOW_ID` env var is set. Cached for the session.

### 5.3 InlineProseLog widget

```python
class InlineProseLog(CopyableRichLog):
    """CopyableRichLog extension supporting mixed text + image lines.

    Lines stored as either Rich Text (parent path, unchanged) or InlineLine
    (custom path, rendered via _render_inline_line).
    """

    DEFAULT_CSS = "InlineProseLog { height: auto; }"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        # Maps the *first* logical-line index of an InlineLine to its span list.
        # Sparse: only InlineLine entries have keys here; plain Text lines absent.
        self._inline_lines: dict[int, InlineLine] = {}
        # Per-InlineLine wrap plan computed on write_inline() and on resize.
        # Maps logical-line-index → list of (visual_row_index → list[_PaintOp]).
        self._inline_paint: dict[int, list[list["_PaintOp"]]] = {}
        self._image_cache = _get_image_cache()
        self._last_cell_px: tuple[int, int] = (0, 0)

    def write_inline(self, line: InlineLine) -> None:
        """Append a mixed-content line via the existing CopyableRichLog text path
        (so _plain_lines, scroll, line_count are all maintained correctly)."""
        text = self._line_to_text(line)        # Rich Text; image spans → placeholder runs of cell_width spaces
        plain = self._line_to_plain(line)      # Rich-rendered plain string with alt_text substituted
        line_index = self.line_count           # parent's next line_count value (= our key)
        self._inline_lines[line_index] = line
        # Pre-compute the wrap plan now so render_line is O(1) per visual row.
        self._inline_paint[line_index] = self._build_paint_plan(line, text)
        # Route through CopyableRichLog.write_with_source so _plain_lines is appended
        # by the canonical path (widgets.py:458-460). Do not touch _plain_lines here.
        super().write_with_source(text, plain)

    def render_line(self, y: int) -> Strip:
        """Dispatch to inline renderer only when this visual row belongs to an InlineLine."""
        scroll_x, scroll_y = self.scroll_offset
        content_y = scroll_y + y
        owner_index, row_in_line = self._owner_line_for_visual_y(content_y)
        if owner_index in self._inline_lines:
            return self._render_inline_line(owner_index, row_in_line, scroll_x, content_y)
        return super().render_line(y)

    def on_resize(self, event) -> None:
        """Cell pixel size may change with font/window changes; invalidate cache
        and rebuild paint plans."""
        from hermes_cli.tui.kitty_graphics import _cell_px
        new_px = _cell_px()
        if new_px != self._last_cell_px:
            self._last_cell_px = new_px
            self._image_cache.invalidate_for_resize()
            for idx, line in list(self._inline_lines.items()):
                # Re-render the underlying Text isn't needed (RichLog handles wrap),
                # but our paint plan must be recomputed against the new width.
                self._inline_paint[idx] = self._build_paint_plan(line, self._line_to_text(line))
        self.refresh()
```

### 5.4 Paint-plan precomputation and `_render_inline_line()`

**Wrap-aware plan.** The wrap interaction (issue #14 in review) is handled by computing a paint plan once per `write_inline` (and on resize), not at paint time:

```python
@dataclass
class _PaintOp:
    """Single paint instruction for a visual row of an InlineLine."""
    kind: Literal["text", "image"]
    text_segments: list[Segment] = field(default_factory=list)   # for kind="text"
    span_index: int = -1                                          # for kind="image"
    image_row: int = 0                                            # which row of the image (0..cell_height-1)
    width: int = 0                                                # cell width contribution

def _build_paint_plan(self, line: InlineLine, synth_text: Text) -> list[list[_PaintOp]]:
    """Render synth_text through Rich at the widget's current width to get the
    visual-row split chosen by Rich's wrapper. Walk the resulting strips and
    map each segment back to either a TextSpan range or an ImageSpan via the
    placeholder-style marker carried in synth_text.

    Returns one list[_PaintOp] per visual row.
    """
    # Implementation: each ImageSpan in _line_to_text contributes a Text fragment
    # of cell_width spaces with a sentinel Style.meta["__inline_image_idx__"] = i.
    # After Rich-rendering through the widget's console at width=W, segments carrying
    # that meta key map back to (span_index, sub_range). Sub-ranges that span row
    # boundaries (image clipped by wrap) are split per row; image_row column index
    # is computed by accumulating cells consumed within the image span on that row.
    ...
```

**Paint:**

```python
from rich.cells import cell_len
from textual.strip import Strip
from rich.segment import Segment

def _render_inline_line(
    self,
    owner_index: int,
    row_in_line: int,
    scroll_x: int,
    content_y: int,
) -> Strip:
    width = self.scrollable_content_region.width
    plan_rows = self._inline_paint.get(owner_index, [])
    if row_in_line >= len(plan_rows):
        return Strip.blank(width)

    spans = self._inline_lines[owner_index]
    mode = self._current_render_mode()
    ops = plan_rows[row_in_line]

    segments: list[Segment] = []
    for op in ops:
        if op.kind == "text":
            segments.extend(op.text_segments)
        else:
            span = spans[op.span_index]
            strips = self._image_cache.get_strips(span, mode)
            if strips and op.image_row < len(strips):
                img_strip = strips[op.image_row]
                # img_strip already adjusted to span.cell_width by cache; if this
                # paint op covers a sub-range due to wrap, crop accordingly.
                if op.width != span.cell_width:
                    img_strip = img_strip.crop(0, op.width)
                segments.extend(img_strip)
            else:
                alt = (span.alt_text or "?")
                seg_text = alt[:op.width].ljust(op.width)
                segments.append(Segment(seg_text))

    strip = Strip(segments).simplify().adjust_cell_length(width)

    # Selection highlight — mirrors CopyableRichLog.render_line (widgets.py:402-411).
    selection = self.text_selection
    if selection is not None:
        sel_span = selection.get_span(content_y)
        if sel_span is not None:
            try:
                sel_style = self.screen.get_component_rich_style("screen--selection")
                strip = _apply_span_style(strip, sel_span[0], sel_span[1], sel_style)
            except Exception:
                pass

    return strip.apply_offsets(scroll_x, content_y)
```

**Notes:**
- `cell_len` imported from `rich.cells` (verified exists).
- `Strip.adjust_cell_length(width)` clips/pads to exact width (verified — `Strip.simplify()` only merges; it does NOT clip, contrary to the prior draft).
- Variable `sel_span` does not shadow the loop's earlier use of `span`.
- `content_y` is computed once in `render_line` and passed in; no `_visual_to_content_y` helper needed (redundant with `scroll_y + y`). `_render_inline_line` does not take `visual_y` — the viewport-relative row is not needed after `content_y` is computed.
- Image-id encoded in placeholder cells via foreground color: applying selection highlight (which sets background) does not alter foreground, so the image-id encoding is preserved across selection. Verified safe.

**`_owner_line_for_visual_y(content_y)`** maps a content-row index to `(owner_logical_index, row_in_line)`:

```python
def _owner_line_for_visual_y(self, content_y: int) -> tuple[int, int]:
    """For visual row content_y in the widget, return the logical-line index that
    owns it and how many visual rows into that logical line we are.

    For plain Text lines (not in self._inline_lines), returns (-1, 0) to signal
    'parent should handle'. For InlineLines, walks the paint plan to find the
    owner that covers content_y.
    """
    cumulative = 0
    for logical_idx in range(self.line_count):
        if logical_idx in self._inline_paint:
            n_rows = len(self._inline_paint[logical_idx])
        else:
            # Plain text line — we need the visual row count Rich produced.
            # Use self.lines (RichLog's rendered visual strips list); plain Text
            # lines may wrap to N visual rows.
            n_rows = self._visual_rows_for_plain_logical(logical_idx)
        if cumulative + n_rows > content_y:
            return (logical_idx if logical_idx in self._inline_lines else -1,
                    content_y - cumulative)
        cumulative += n_rows
    return (-1, 0)
```

`_visual_rows_for_plain_logical(idx)` reads `self.lines` (RichLog's resolved visual strips, mapped back via the line→visual-strip index that RichLog already maintains). When `self.lines` is unavailable (pre-mount), conservatively returns 1.

### 5.5 Multi-row line handling and text-wrap interaction

**Initial implementation: `cell_height=1` only.** `cell_height > 1` is deferred (see §4 Non-Goals). With `cell_height=1`, each InlineLine produces exactly the same number of visual rows that Rich's wrapper produces for the synthesised Text — no scroll accounting mismatch.

`cell_height > 1` would require writing `cell_height - 1` extra synthetic continuation logical lines to RichLog (one per extra row) so that `RichLog.line_count` and the parent's scroll virtual size both account for the tall image. Without continuations, `_owner_line_for_visual_y`'s cumulative row count drifts from RichLog's actual allocation, causing incorrect dispatch for all subsequent lines. This fix is scoped to a follow-up patch.

**The `_build_paint_plan` algorithm (cell_height=1):**

1. Build `synth_text: Text` where each `ImageSpan` is replaced by `cell_width` spaces with `Style(meta={"__inline_image_idx__": span_index})`.
2. Render `synth_text` through Rich's `Console.render()` at width = `self.scrollable_content_region.width` (or fallback 80 if unmounted). This produces N visual lines following Rich's standard wrap rules.
3. For each visual line, walk segments. Group consecutive non-image segments into `_PaintOp(kind="text", text_segments=[...])`. When a segment carries the `__inline_image_idx__` meta key, emit `_PaintOp(kind="image", span_index=i, image_row=0, width=segment_cell_count)` (always `image_row=0` for `cell_height=1`).

For the common case (line fits in viewport, no wrap), each InlineLine is one visual row — no extra overhead.

**Edge case — image at end of wrapping line.** Wrap moves the image to the next visual row; paint plan records it there only. ✓

**Edge case — image wider than viewport.** Cropped on the right via `Strip.adjust_cell_length(width)` in `_render_inline_line`. Documented in §13.

### 5.6 Plain-text and selection

- `_line_to_plain(line)` joins TextSpan plain text + ImageSpan `alt_text` into a single string. Passed to `super().write_with_source(text, plain)` which appends to `_plain_lines` via the canonical path (widgets.py:460).
- Selection: spans contribute cell-widths so the selection range maps cleanly. Image regions get the selection background applied by `_apply_span_style`. Text-character extraction (`get_selection`, widgets.py:474) reads from `self.lines` which holds the rendered visual strips — for image cells, the cell text is `U+10EEEE` placeholder or halfblock chars, neither of which is meaningful for clipboard. The fallback path in `get_selection` reads from `_plain_lines` instead, so clipboard content for inline-line selection should prefer `_plain_lines`. **Action:** override `get_selection` to always prefer `_plain_lines` for any line in `self._inline_lines` (regardless of `self.lines` availability).

### 5.7 Halfblock fast path

When `mode.cap == HALFBLOCK` (or when TGP placeholder mode is unsupported, or when `cap == SIXEL`), the image is converted via `render_halfblock(image, max_cols=cell_width, max_rows=cell_height)` which already returns `list[Strip]` of styled `▀`/`▄`/`█` segments (verified at kitty_graphics.py:509–548). The cache stores those strips directly — no further wrapping or conversion needed. This path requires only truecolor and Unicode (universal in modern terminals).

For `cell_height=1` (initial implementation scope), halfblock outputs 1 strip (height = 2 pixels via `▀`/`▄` trick: top half in fg, bottom half in bg). Each strip has exactly `cell_width` cells.

### 5.8 Capability fallback table

`get_caps()` returns exactly one cap (mutual-exclusion verified at kitty_graphics.py:103–154). `_supports_unicode_placeholders()` is a separate boolean orthogonal to cap.

| `mode.cap` | `mode.placeholders` | Renderer used |
|---|---|---|
| `TGP` | True | Kitty TGP placeholder run (true inline; image data sent once, U+10EEEE cells in Strip) |
| `TGP` | False | Halfblock (TGP without placeholders cannot live in mid-line Strip) |
| `SIXEL` | — | Halfblock (sixel DCS moves cursor; cannot be embedded inside a Strip mid-line). Logged once per session. |
| `HALFBLOCK` | — | Halfblock chars (always works) |
| `NONE` | — | `alt_text` padded to `cell_width` |

The cache key includes the full `_RenderMode` (cap + placeholders + cell_px_w + cell_px_h), so resize-induced cell-pixel changes invalidate stale entries automatically.

### 5.9 Migration of existing call sites

`MessagePanel`:
```python
# widgets.py — MessagePanel.compose()
yield InlineProseLog(id="response-log")  # was CopyableRichLog
```

`ReasoningPanel`:
```python
yield InlineProseLog(id="reasoning-log")
```

`ResponseFlowEngine.write_with_source(text, prose_log)` continues to work — `InlineProseLog` inherits `write()` from `CopyableRichLog` for the plain `Text` path.

The new `write_inline(spans)` API is opt-in. The custom-emoji spec uses it; nothing else does yet.

### 5.10 Image lifecycle and cleanup

- TGP/placeholder entries hold an `image_id` (allocated via `KittyRenderer._alloc_id`, lock-protected; existing). On cache eviction (LRU at 256 entries OR resize invalidation OR explicit clear), emit `\x1b_Ga=d,d=I,i={id},q=2\x1b\\` to free terminal-side image storage. Mirrors `InlineImage.on_unmount` (widgets.py:4293).
- `InlineProseLog.on_unmount`: iterate self-owned cache entries (entries this widget caused to be transmitted) and emit deletion sequences. Tracking: each entry records the set of widget ids that have referenced it; deletion fires only when the last widget unmounts (or explicit `cache.clear()`).
- Multi-widget sharing (MessagePanel + ReasoningPanel referencing the same emoji): refcount in cache entry; transmit once, delete when refcount drops to zero.
- Halfblock/NONE entries hold no terminal-side state; eviction is a plain dict drop.

### 5.11 Sixel caveat

Sixel DCS sequences (`\x1bP...\x1b\\`) reposition the cursor on emission, which makes them unsafe to embed inside a `Strip` shared with other Segments on the same row. For terminals reporting `cap == SIXEL`, image spans render via halfblock (always available because halfblock is a pure-Unicode renderer). A one-time `_log_warning_once` is emitted on first sixel-fallback per session.

---

## 6. Design Decisions

**D1: Subclass `CopyableRichLog`, do not replace it.**  
Rationale: Selection, scroll, focus, copy, mouse handling — all already correct. We only need to extend `render_line` and add `write_inline()`. Inheritance preserves all existing behaviour for plain-text lines (which are 99% of lines).

**D2: Synthesize underlying `Text` with placeholder spaces; let Rich's wrapper run; reconcile via paint plan.**  
Rationale: RichLog handles line counting and wrap. By passing a `Text` whose image-span regions are spaces of the right `cell_width`, RichLog's existing wrap/scroll/line-count logic remains correct. We override `render_line` only to substitute image strips at the cells the placeholder spaces occupied. (Earlier draft tried a newline-padding trick to encode tall images — abandoned because it interacts badly with Rich's wrap and adds spurious blank visual rows.)

**D3: Pre-render image strips on first use, cache by `(cache_key, w, h, cap)`.**  
Rationale: `render_line(y)` runs on the event loop and may be called many times per scroll. PIL operations belong in cache initialisation, not per-paint.

**D4: Use Kitty TGP unicode-placeholders for true inline.**  
Rationale: Standard TGP positions images at the cursor — placing one mid-line breaks subsequent text. Placeholder mode lets the image data live out-of-band while inline placeholder characters take the cell positions. Kitty supports this; for everything else we fall back to halfblock.

**D5: Halfblock is the universal fallback.**  
Rationale: Truecolor + Unicode are essentially universal in modern terminals. Halfblock images embed as plain Rich `Text`, requiring zero special handling. They're small but they always work.

**D6: `alt_text` populates `_plain_lines`.**  
Rationale: Clipboard, search, and history all use `_plain_lines`. Substituting image spans with their alt text (e.g. `:pepeLaugh:`) means copy gives the user back what they'd type to reproduce the message.

**D7: `cell_width` and `cell_height` are caller-specified, not auto-computed.**  
Rationale: Different consumers want different sizes. Emoji wants 2×1; an inline file-type icon wants 1×1; a inline thumbnail wants 6×3. Forcing the caller to pick avoids guesswork in the widget.

---

## 7. Configuration

No new config keys. The widget is unconditionally available; consumers (custom-emoji spec, future features) gate themselves on their own flags.

---

## 8. Files Changed

**New:**
- `hermes_cli/tui/inline_prose.py` — `TextSpan`, `ImageSpan`, `InlineLine`, `_PaintOp`, `_RenderMode`, `InlineImageCache`, `_get_image_cache`, helper functions
- `tests/tui/test_inline_prose.py` — 38 tests
- `tests/tui/fixtures/emoji_test_2x2.png` — 2×2 RGBA test image (~30 bytes)
- `tests/tui/fixtures/emoji_test_4x4.png` — 4×4 RGBA test image

**Modified:**
- `hermes_cli/tui/widgets.py` — `InlineProseLog(CopyableRichLog)` class; `MessagePanel.compose()` and `ReasoningPanel.compose()` use it instead of `CopyableRichLog`; `get_selection` override to prefer `_plain_lines` for inline lines
- `hermes_cli/tui/kitty_graphics.py` — add `_supports_unicode_placeholders()` cached probe; add `build_tgp_placeholder_strips(image_id, cell_width, cell_height) -> list[Strip]` helper; add `transmit_only_sequence(image_id, image, cell_width, cell_height) -> str` helper that builds the `a=T` transmit-only TGP sequence; add `delete_sequence(image_id) -> str` (already exists — verify export)

---

## 9. Implementation Plan

**Step 0** — No config (this spec adds infrastructure only).

**Step 1 — Span dataclasses + cache skeleton**  
- Create `hermes_cli/tui/inline_prose.py` with `TextSpan`, `ImageSpan`, `InlineLine` types.
- Implement `InlineImageCache` with stub renderers for each cap.
- Implement `_get_image_cache()` lazy singleton.

**Step 2 — Halfblock renderer**  
- Implement halfblock branch in `InlineImageCache.get_strips()` using existing `render_halfblock(image, max_cols, max_rows)` — already returns `list[Strip]` (verified kitty_graphics.py:509); pass through unchanged after `adjust_cell_length`.
- Verify single-row output for `cell_height=1`.

**Step 3 — Kitty placeholder support**  
- Add `_supports_unicode_placeholders()` to `kitty_graphics.py` (probes terminal env vars `TERM=xterm-kitty` and `KITTY_WINDOW_ID` set; cached).
- Add `build_tgp_placeholder_strips()` that emits the TGP transmit-with-placeholder sequence on row 0 and placeholder character runs for all rows.
- Wire into `InlineImageCache.get_strips()` TGP branch.

**Step 4 — Sixel fallback**  
- Sixel branch falls back to halfblock with a logged warning the first time it's hit.
- (Real sixel inline support is a follow-up — not required for emoji.)

**Step 5 — `InlineProseLog` widget**  
- Subclass `CopyableRichLog` in `widgets.py`.
- Implement `write_inline()`, `_line_to_text()`, `_line_to_plain()`, `_current_render_mode()`.
- Implement `_build_paint_plan(line, synth_text) -> list[list[_PaintOp]]` (see §5.5 for algorithm).
- Override `render_line()` to dispatch via `_owner_line_for_visual_y(content_y)`.
- Implement `_owner_line_for_visual_y()` and `_visual_rows_for_plain_logical()`.
- Override `on_resize()` to invalidate cache + rebuild paint plans on cell_px change.
- Override `on_unmount()` to decrement refcounts and emit TGP deletion sequences.
- Override `get_selection()` to prefer `_plain_lines` for inline lines.

**Step 6 — `_render_inline_line()`**  
- Implement the segment assembly loop from §5.4.
- Apply selection highlight using existing `_apply_span_style` helper.
- Return `Strip` with `apply_offsets`.

**Step 7 — Migrate `MessagePanel` and `ReasoningPanel`**  
- Change `compose()` to yield `InlineProseLog` instead of `CopyableRichLog`.
- Verify all existing tests still pass (the plain-text path is unchanged).

**Step 8 — Tests**  
- Write 38 tests in `tests/tui/test_inline_prose.py` (see §16).

---

## 10. State Changes

| Field | Owner | Type | Set by | Read by |
|---|---|---|---|---|
| `_inline_lines` | `InlineProseLog` | `dict[int, InlineLine]` | `write_inline()` | `render_line()`, `_owner_line_for_visual_y()`, `on_resize()`, `get_selection()` |
| `_inline_paint` | `InlineProseLog` | `dict[int, list[list[_PaintOp]]]` | `write_inline()`, `on_resize()` | `_render_inline_line()`, `_owner_line_for_visual_y()` |
| `_image_cache` | `InlineProseLog` | `InlineImageCache` (module singleton ref) | `__init__` | `_render_inline_line()`, `on_resize()`, `on_unmount()` |
| `_last_cell_px` | `InlineProseLog` | `tuple[int, int]` | `__init__`, `on_resize()` | `on_resize()` |
| `_plain_lines` | inherited from `CopyableRichLog` | `list[str]` | `super().write_with_source()` (canonical path) | `get_selection()` |
| `_entries` | `InlineImageCache` | `OrderedDict[tuple, _CacheEntry]` (LRU, max 256) | `get_strips()` | `get_strips()`, `invalidate_for_resize()` |
| `_alloc_id` | `KittyRenderer` (existing) | `int` w/ `threading.Lock` | `_alloc_id()` | TGP transmit |

**Methods (new on `InlineProseLog`):** `write_inline`, `render_line` (override), `on_resize` (override), `on_unmount` (override), `_line_to_text`, `_line_to_plain`, `_build_paint_plan`, `_render_inline_line`, `_owner_line_for_visual_y`, `_visual_rows_for_plain_logical`, `_current_render_mode`, `get_selection` (override).

---

## 11. Capabilities Required

None new. Reuses `GraphicsCap` from `kitty_graphics.py`. Capability detection happens once per process; the cache persists for the session.

---

## 12. Cost Impact

- Memory: `InlineImageCache` capped at 256 entries × ~1KB/entry (worst case for halfblock 6×3 RGB) = ~256KB ceiling.
- Per-paint: O(span_count) per visual row; image spans look up pre-built strips. No PIL calls in `render_line`.
- First paint of an emoji: PIL load + resize + halfblock conversion ≈ 5–20ms; runs lazily inside `get_strips` on the event loop. For larger images this would be moved to a worker — not required for emoji-sized assets (typically < 64×64).
- No additional API/token overhead.

---

## 13. Error Conditions

| Condition | Handling |
|---|---|
| Image file missing | `get_strips` returns `[]`; `_render_inline_line` falls back to alt_text padding |
| PIL not installed | Cache renders alt_text strips for all spans; widget still functions |
| `cell_width=0` or `cell_height=0` | Span is skipped in render; alt_text omitted from clipboard for that span |
| Image larger than terminal width | `cell_width` is honoured (caller's responsibility to size); final `strip.adjust_cell_length(width)` clips at right edge |
| Cache eviction during render | LRU evicts least-recent entry; if evicted entry was TGP, deletion sequence emitted before discard. Next paint of that span retransmits. |
| `_inline_lines[idx]` missing for a line that should be inline (race) | Falls through to parent `super().render_line(y)` — text-only render |
| Selection across image span | Image visually highlights via `_apply_span_style`; clipboard gets alt_text via overridden `get_selection` (always reads from `_plain_lines` for inline lines) |
| Terminal resize changes cell_px | `on_resize` detects new `_cell_px()` value, calls `invalidate_for_resize()`, rebuilds paint plans |
| Empty `_plain_lines` at first `write_inline` | `super().write_with_source()` appends — never an `IndexError` because we use the canonical append path |
| `image_id` exhaustion | `KittyRenderer._alloc_id` allocates from a 32-bit space; sessions cannot realistically exhaust |
| Multiple panels share a cached image | Refcount in cache entry; deletion deferred until last referrer unmounts |
| TGP transmit fails (terminal disconnected mid-write) | Strips returned anyway with placeholder cells; terminal renders junk for that paint; subsequent paints retry transmit if cache was evicted |
| `_cell_px()` returns (0, 0) (ioctl unavailable — CI, headless, remote) | Use hardcoded fallback pixel dimensions (8×16 per cell); skip TGP placeholder mode (pixel math requires valid cell size); halfblock/NONE still work |

---

## 14. Determinism Impact

None. Rendering is deterministic given the same image bytes + cap + cell metrics. No randomness, no time-dependent behaviour.

---

## 15. Backward Compatibility

- `InlineProseLog` is a strict superset of `CopyableRichLog`. Existing `write()` calls behave identically.
- Replacing `CopyableRichLog` with `InlineProseLog` in `MessagePanel` and `ReasoningPanel` requires no API changes for callers — `ResponseFlowEngine`, `ReasoningFlowEngine`, search, copy, browse-mode anchors, all keep working.
- All current `tests/tui/` tests that mount `MessagePanel` or `ReasoningPanel` remain valid.
- No config migration required.

---

## 16. Test Plan

| Step | Tests | Focus |
|---|---|---|
| 1 (dataclasses + cache) | 5 | TextSpan/ImageSpan frozen; cache LRU eviction; cache key includes _RenderMode; lazy singleton; refcount-based deletion |
| 2 (halfblock renderer) | 4 | 1×1 cell image → 1 Strip from `render_halfblock`; 2×1 cell image → 1 Strip (2 pixel rows encoded in halfblock, cell_height=1); transparent png → 1 Strip; missing file → empty list (cell_height=2 deferred, see §4) |
| 3 (Kitty placeholders) | 4 | `_supports_unicode_placeholders` true for TERM=xterm-kitty + KITTY_WINDOW_ID; false otherwise; transmit_only_sequence has `a=T,U=1,i={id}`; placeholder Strip has U+10EEEE + diacriticals + 24-bit fg (multi-row deferred, see §4) |
| 4 (sixel fallback) | 2 | SIXEL cap → halfblock Strips returned; warning logged once via `_log_warning_once` |
| 5 (resize + lifecycle) | 4 | `on_resize` detects cell_px change → invalidates cache; rebuilds paint plans for all `_inline_lines`; LRU eviction emits delete_sequence for TGP entries; `on_unmount` decrements refcount |
| 6 (paint plan) | 4 | single-row line (no wrap, cell_height=1) → 1 visual row; long line wraps via Rich → multi-row plan; image at end of line wraps to next visual row; placeholder meta survives Rich render → maps back to span_index (cell_height=2 deferred — requires continuation lines, see §4) |
| 7 (write_inline + _plain_lines) | 4 | write_inline appends one entry to _plain_lines (canonical path via write_with_source); plain string contains alt_text for each ImageSpan; mixed write()+write_inline() interleave correctly; line_count matches Rich's wrap count |
| 8 (render_line dispatch) | 5 | plain text line uses parent path (no inline_paint entry); inline line dispatches to inline renderer; cap=NONE returns alt_text padded to cell_width; selection highlight applied across image span (preserves image-id encoding in fg); Strip.adjust_cell_length clips wide strip at viewport |
| 9 (migration + regression) | 3 | MessagePanel composes InlineProseLog; ReasoningPanel composes InlineProseLog; existing CopyableRichLog test suite (`test_copyable_richlog.py`) still passes; `get_selection` for mixed line reads from `_plain_lines` |
| 10 (integration) | 3 | end-to-end: write_inline 3 mixed lines → render visual → assert image strips at correct content_y/cell_x; clipboard returns alt_text; resize triggers cache invalidation + replay |

**Total: 5+4+4+2+4+4+4+5+3+3 = 38 tests** in `tests/tui/test_inline_prose.py`.

Integration scenario (covered separately in `test_emoji_registry.py`): write 3 mixed lines containing `:emoji1:` and `:emoji2:` → verify `_plain_lines` has emoji codes, render_line returns image strips at correct x-offsets, copy returns reproducible text.

---

## 17. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| TGP placeholder mode breaks in non-Kitty Kitty-likes (WezTerm, Ghostty) | Medium | Low | Conservative probe (TERM check + KITTY_WINDOW_ID); halfblock fallback always available |
| `_build_paint_plan` Rich-render at width uses wrong width before mount | Medium | Medium | Fallback width constant (80) used pre-mount; plan rebuilt in `on_resize` once widget knows its real width |
| Sixel-only terminals get downgraded to halfblock silently | Low | Low | Documented in §5.11; warning logged once per session via `_log_warning_once` |
| Image cache memory unbounded under pathological loads | Low | Medium | 256-entry LRU cap; entries are ~1KB; ceiling ~256KB |
| `_apply_span_style` doesn't handle control-segment strips correctly | Medium | Medium | Selection test explicitly covers image-span highlight; helper already handles arbitrary segments |
| Performance regression on plain-text-heavy turns | Low | Low | `render_line` early-returns to parent when `_inline_lines` lookup misses; O(1) dict check |
| `on_unmount` doesn't fire on hard process exit → image_id leak in terminal | Low | Low | TGP images are cleaned by terminal on disconnect anyway; `HermesApp.on_unmount` already emits `delete_all_sequence()` as belt-and-braces (app.py — existing) |
| Refcount bug: panel destroyed while another panel still references cached entry | Low | Medium | Refcount decrements in `on_unmount` per widget-id set in entry; delete fires only at refcount=0; test group 5 covers this |
| Resize storm — rapid resize invalidates + rebuilds paint plans for all inline lines | Medium | Low | Only `_inline_lines` entries are rebuilt (O(N) for N inline lines); plain text lines untouched; typical sessions have <50 inline lines |
| `_owner_line_for_visual_y` walks all logical lines on every `render_line` call | Low | Medium | `_inline_paint` dict lookup O(1) per line; walk terminates early; for sessions with >500 lines, add a binary-search cache on cumulative row offset (follow-up) |

---

## Interaction with Other Specs

**In:**
- `kitty-graphics` (implemented) — `GraphicsCap`, `get_caps()`, `_cell_px()`, `render_halfblock()`, `_to_sixel()`, `_build_tgp_sequence()`. New helpers added: `_supports_unicode_placeholders()`, `build_tgp_placeholder_strips()`.

**Out:**
- `custom-emoji` — converts `:name:` tokens into `ImageSpan(image_path=entry.path, cell_width=2, cell_height=1, alt_text=f":{name}:")` and emits via `prose_log.write_inline(spans)`. Removes the need for sibling-mounted `InlineImage` for emoji.
- Future: inline status badges, file-type icons, inline preview thumbnails.

---

## Notes on `custom-emoji` spec changes after this lands

Sections of `tui-custom-emoji-spec.md` that change:
- §5.4 — `_extract_emoji_refs` returns `InlineLine` of TextSpan/ImageSpan instead of `(modified_raw, refs_list)`.
- §5.4 — `_mount_emoji` removed; `process_line` calls `prose_log.write_inline(spans)` instead of `write_with_source(text)` when emoji are present.
- §6 D2 — "Images appear below the line" → "Images appear inline at their token position (via `InlineProseLog`)".
- §6 D3 — fallback behaviour clarified: when caps=NONE, alt_text `:name:` is what renders (already aligned with this spec's §5.6).
- §13 — image protocol fallback table updates to point at this spec's §5.8.
- §16 — test count drops by ~3 (no separate `_mount_emoji` tests; integration test moves to a single mixed-write scenario).

These edits should be applied to the emoji spec when this one is approved.
