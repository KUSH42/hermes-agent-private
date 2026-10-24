# TUI Media Extensions — Phase E/F/G (Vision, ImageBar, Sixel)

**Status:** Spec v3
**Priority:** P2–P3
**Branch:** `feat/textual-migration`
**Depends on:** Kitty Graphics Phases A–D (implemented 2026-04-18)
**Tests targeted:** ~35

---

## 1. Scope

Three deferred features from the Kitty Graphics spec:

| Feature | Priority | Complexity |
|---------|----------|------------|
| **E. Vision tool inline image** | P2 | Low — hooks into existing MEDIA: protocol |
| **F. ImageBar thumbnail strip** | P2 | Medium — new widget, scroll, click-expand |
| **G. Sixel renderer** | P3 | High — DCS encoding, detection, quantisation |

Vision (E) and ImageBar (F) are concrete improvements. Sixel (G) is a stretch
goal for environments where TGP is unavailable (e.g. mlterm, xterm -ti vt340).

---

## 2. Feature E — Vision Tool Inline Image

### 2.1 Problem

The vision tool (`tools/vision_tools.py`, function `vision_analyze_tool`) returns a
text description of the analysed image. The source image is never displayed alongside
the description; users must open the file separately.

### 2.2 Solution

Append a `MEDIA: /path` line to the tool result string. The existing
`_try_mount_media()` in `StreamingToolBlock.complete()` already handles this — no
new infrastructure needed.

**Model contamination note:** The `MEDIA:` line appears in the tool result sent back
to the model as well as in the STB display. This is accepted behaviour — the line is
one extra plain-text token the model ignores. The alternative (separate display-only
injection path) is architecturally heavier and unnecessary at this priority.

**JSON result note:** `vision_analyze_tool` returns a JSON string
`'{"success": true, "analysis": "..."}'`. Appending `\nMEDIA: /path` after the
closing brace produces a non-JSON raw string, but the STB never parses it as JSON —
it displays raw text. The model receives this multi-line string as a tool result
content block and treats the non-JSON suffix as plain text. Accepted.

### 2.3 Implementation

**File:** `tools/vision_tools.py`

Add a helper and wire it into `vision_analyze_tool`'s return path:

```python
def _format_vision_result(result: str, source_path: str | None) -> str:
    """Append MEDIA: tag when source is an accessible local path."""
    if source_path and Path(source_path).exists():
        return result.rstrip() + f"\nMEDIA: {source_path}\n"
    return result
```

Call it on the **success path only** (error returns should not have a `MEDIA:` tag):

```python
# Derive source_path: local file path when image_url is a local file, else None.
# (local_path = Path(os.path.expanduser(image_url)) is already computed earlier)
source_path = str(local_path) if local_path.is_file() else None

raw_result = json.dumps(result, indent=2, ensure_ascii=False)
return _format_vision_result(raw_result, source_path)
```

`source_path` is `None` for HTTP URL inputs — the temp download file is cleaned up
by the `finally` block before the caller displays the result, making it unreliable
for display.

**Alternative path** (base64 input): save decoded bytes to a
`tempfile.NamedTemporaryFile(suffix=".png", delete=False)` and pass that path
to `_format_vision_result`. Add a `HermesApp.on_unmount` cleanup call or rely on
OS-level temp file reaping.

### 2.4 Edge Cases

- **Remote URL input:** Pass `source_path=None` → no `MEDIA:` appended.
- **File path no longer exists at result time:** `Path(...).exists()` guard handles
  this without exception.
- **`display.inline_images=off`:** `InlineImage.watch_image` already respects this;
  no special handling in the vision tool.
- **Multiple vision calls in one turn:** Each STB shows its own image inline.
  ImageBar (Phase F) accumulates all images in a persistent thumbnail strip.

### 2.5 Tests — `tests/tools/test_vision_inline.py` (~8 tests)

- `test_local_path_appends_media_line` — existing path → `"MEDIA: /path"` in result
- `test_nonexistent_path_no_media_line` — missing path → no `MEDIA:` line
- `test_remote_url_no_media_line` — `source_path=None` → no `MEDIA:` line
- `test_media_line_at_end` — `MEDIA:` is always the last non-blank line
- `test_format_result_passes_through_text` — original description string unchanged
- `test_result_no_double_newline` — result ends with exactly `\nMEDIA: /path\n`
- `test_format_vision_result_none_path` — `source_path=None` → result returned as-is
- `test_format_vision_result_json_structure_preserved` — JSON body before `MEDIA:` is
  well-formed JSON (trimmed); `MEDIA:` line is on its own line after the closing `}`

---

## 3. Feature F — ImageBar Thumbnail Strip

### 3.1 Problem

Multiple images in a session (execute_code, vision, file previews) are embedded
inside individual tool blocks. Once the output scrolls, earlier images are hard to
find with no persistent media summary.

### 3.2 Solution

An `ImageBar` widget at the bottom of `OutputPanel` (above input) shows a
horizontally scrollable row of halfblock thumbnails. Click a thumbnail to scroll the
output to its source tool block. Hidden when no images exist.

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Output area (scrollable)                                                      │
│  …                                                                            │
│  [tool block with image]                                                      │
│  …                                                                            │
├──────────────────────────────────────────────────────────────────────────────┤
│ ┌──────┐  ┌──────┐  ┌──────┐  ┌──────┐                                      │ ← ImageBar
│ │ img1 │  │ img2 │  │ img3 │  │ img4 │                                       │
│ └──────┘  └──────┘  └──────┘  └──────┘                                      │
├──────────────────────────────────────────────────────────────────────────────┤
│ > input                                                                       │
└──────────────────────────────────────────────────────────────────────────────┘
```

The bar is hidden when no images exist (`display: none`). No focus stealing.
Thumbnails always render as halfblock (TGP at 10×6 chars is unreliable).

### 3.3 Widget Design

**File:** `hermes_cli/tui/widgets.py`

#### ImageThumbnail

```python
class ImageThumbnail(Widget):
    """A single clickable thumbnail in the ImageBar."""
    DEFAULT_CSS = """
    ImageThumbnail {
        width: 10;
        height: 6;
        margin: 0 1;
        border: solid $panel-lighten-1;
    }
    ImageThumbnail:hover {
        border: solid $accent;
    }
    """

    def __init__(self, path: str, index: int, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._path = path
        self._index = index      # 1-based display index
        self._strips: list[Strip] = []

    def on_mount(self) -> None:
        # _load_strips is decorated @work(thread=True) — calling it directly
        # starts the worker. Do NOT use self.run_worker(...) here: that would
        # spawn a second, conflicting worker on the same method.
        self._load_strips()

    @work(thread=True)
    def _load_strips(self) -> None:
        from hermes_cli.tui.kitty_graphics import _load_image, render_halfblock
        img = _load_image(self._path)
        if img is not None:
            strips = render_halfblock(img, max_cols=10, max_rows=6)
        else:
            strips = []
        # Apply result on the app thread
        self.app.call_from_thread(self._apply_strips, strips)

    def _apply_strips(self, strips: "list[Strip]") -> None:
        self._strips = strips
        self.refresh()

    def render_line(self, y: int) -> Strip:
        if y < len(self._strips):
            return self._strips[y]
        return Strip.blank(self.size.width or 10)

    def on_click(self) -> None:
        # Post message — bubbles naturally to HermesApp without re-posting
        self.post_message(ImageBar.ThumbnailClicked(self._path, self._index))
```

**Thread-safety note:** `_load_strips` runs in a worker thread. It must not access
or mutate any Textual reactives or DOM. The result is applied via
`app.call_from_thread(self._apply_strips, strips)` on the app thread.

#### ImageBar

```python
class ImageBar(Widget):
    """Horizontal strip of image thumbnails. Hidden when empty."""

    class ThumbnailClicked(Message):
        def __init__(self, path: str, index: int) -> None:
            super().__init__()
            self.path = path
            self.index = index

    DEFAULT_CSS = """
    ImageBar {
        height: 7;
        width: 100%;
        display: none;
        overflow-x: scroll;
        overflow-y: hidden;
        background: $panel;
        border-top: solid $panel-lighten-1;
        padding: 0 1;
    }
    ImageBar.--visible {
        display: block;
    }
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._paths: list[str] = []
        self._enabled: bool = True   # mirrors display.image_bar config

    def compose(self) -> ComposeResult:
        yield Horizontal()   # thumbnails mounted here

    def add_image(self, path: str) -> None:
        """Called from the app thread when a new image is mounted.

        No-op if display.image_bar is disabled.
        """
        if not self._enabled:
            return
        self._paths.append(path)
        idx = len(self._paths)
        self.add_class("--visible")
        self.query_one(Horizontal).mount(
            ImageThumbnail(path=path, index=idx)
        )
```

**Message routing:** `ThumbnailClicked` is posted from `ImageThumbnail` and bubbles
naturally up the DOM to `HermesApp` (no re-post handler on `ImageBar`). Adding an
`on_image_bar_thumbnail_clicked` handler on `ImageBar` that re-posts would cause
`HermesApp` to receive the message twice (once from natural bubble, once from
re-post). Do NOT add that handler.

### 3.4 Config Integration

**`hermes_cli/config.py`:** Add `display.image_bar: true | false` (default `true`).

**`HermesApp.on_mount` (or `compose`):** After mounting `ImageBar`, apply the config:

```python
image_bar = self.query_one(ImageBar)
image_bar._enabled = self._config.get("display", {}).get("image_bar", True)
```

This is the mechanism `test_add_image_off_config` tests — `_enabled` is set before
any `add_image` call.

### 3.5 Integration Points

**`HermesApp.compose()`:** Mount `ImageBar` between `OutputPanel` and the input row.

**`HermesApp.on_image_bar_thumbnail_clicked`:**

```python
async def on_image_bar_thumbnail_clicked(
    self, event: ImageBar.ThumbnailClicked
) -> None:
    for widget in self.query("InlineImage"):
        if getattr(widget, "_src_path", "") == event.path:
            self.query_one(OutputPanel).scroll_to_widget(widget, animate=True)
            break
```

**`tool_blocks.py` — notify `ImageBar` after mounting:**

`_try_mount_media()` currently returns a `bool`. After a successful mount, call
`app.call_from_thread(image_bar.add_image, path)` or (cleaner) post a message:

```python
# In tool_blocks.py, define alongside other module-level classes:
class ImageMounted(Message):
    def __init__(self, path: str) -> None:
        super().__init__()
        self.path = path
```

Post it from `StreamingToolBlock._try_mount_media()` after the `InlineImage` is
mounted:

```python
self.post_message(ImageMounted(path))
```

`HermesApp.on_image_mounted` receives it (bubbles up through DOM):

```python
def on_image_mounted(self, event: ImageMounted) -> None:
    self.query_one(ImageBar).add_image(event.path)
```

**No `messages.py` file exists** — define `ImageMounted` inline in `tool_blocks.py`
alongside `_MEDIA_LINE_RE` and `_extract_image_path`. The §6 file changes table
reflects this.

### 3.6 CSS / Theming

Height is fixed at 7 rows (6 for halfblock thumbnails + 1 for border-top).
`overflow-x: scroll` on `ImageBar` allows horizontal scrolling when thumbnails
exceed terminal width. Reduced-motion: static halfblock, no animation.

### 3.7 Edge Cases

- **PIL unavailable:** `_load_image` returns `None`; `_load_strips` stores `[]`;
  `render_line` returns blank strips (no crash, invisible thumbnail).
- **`display.image_bar=false`:** `_enabled=False` in `add_image` is a no-op; bar
  stays hidden.
- **Many images:** horizontal scroll handles it; no cap needed.
- **Duplicate paths:** each `add_image` call adds a separate thumbnail.

### 3.8 Tests — `tests/tui/test_image_bar.py` (~15 tests)

- `test_image_bar_hidden_by_default` — `"--visible"` class absent initially
- `test_add_image_makes_bar_visible` — `add_image(path)` → `"--visible"` added
- `test_add_image_mounts_thumbnail` — `query("ImageThumbnail")` has 1 item
- `test_add_multiple_images` — 3 × `add_image` → 3 thumbnails
- `test_thumbnail_index_sequential` — thumbnails have `_index` 1, 2, 3
- `test_thumbnail_strips_populated_after_worker` — mock `_load_image`; simulate
  `_apply_strips` callback; `_strips` populated
- `test_thumbnail_render_line_returns_strip` — `render_line(0)` → `Strip`
- `test_thumbnail_blank_strip_out_of_range` — `render_line(99)` → `Strip.blank`
- `test_thumbnail_clicked_posts_message` — `on_click` → `ThumbnailClicked` posted
- `test_thumbnail_clicked_path_and_index` — message has correct `.path` and `.index`
- `test_image_bar_path_list_accumulated` — `_paths` grows with each `add_image`
- `test_pil_unavailable_shows_placeholder` — `_apply_strips([])` → `render_line`
  returns blank strip, no crash
- `test_add_image_off_config` — `_enabled=False` → `add_image` is no-op; no
  thumbnails, no `--visible` class
- `test_image_bar_compose_has_horizontal` — `compose()` yields a `Horizontal`
- `test_scroll_to_widget_called_on_click` — HermesApp integration: click event →
  `scroll_to_widget` called

---

## 4. Feature G — Sixel Renderer (Stretch Goal)

### 4.1 Why Sixel?

Sixel is supported by mlterm, xterm (`-ti vt340`), foot, WezTerm, Windows Terminal
(preview), and others. It predates TGP and is more widely available, though lower
quality (256-colour max, no alpha, slow encode, flickery on scroll).

It fills the gap between halfblock art and TGP for users on non-Kitty terminals that
support Sixel.

### 4.2 Detection

`GraphicsCap.SIXEL` already exists in the enum (line 78 of `kitty_graphics.py`).
`HERMES_GRAPHICS=sixel` is already wired in `_detect_caps` step 1 (lines 108–109).

Add **step 6.5** to the `_detect_caps` chain, between the APC probe (step 6) and
the COLORTERM check (step 7):

```python
# After _apc_probe() check (step 6)
if term != "dumb" and sys.stdout.isatty():
    if _apc_probe():
        return GraphicsCap.TGP
    if _sixel_probe():           # ← new step 6.5
        return GraphicsCap.SIXEL
```

```python
def _sixel_probe() -> bool:
    """Send DA1 (Primary Device Attributes); return True if terminal reports Sixel."""
    # DA1 response format: ESC[?…;4;…c — "4" = Sixel graphics support
    # termios is already imported at module level — no re-import needed (same pattern
    # as _apc_probe which also uses termios directly without a local import).
    import select
    import tty
    old = None
    try:
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        tty.setraw(fd)
        sys.stdout.write("\x1b[c")  # DA1 request
        sys.stdout.flush()
        rlist, _, _ = select.select([sys.stdin], [], [], 0.1)
        if not rlist:
            return False
        resp = ""
        while rlist:
            chunk = os.read(fd, 256)
            if not chunk:
                break
            resp += chunk.decode("ascii", errors="replace")
            rlist, _, _ = select.select([sys.stdin], [], [], 0.01)
        # "4" in the parameter list means Sixel support
        return ";4;" in resp or resp.startswith("\x1b[?4;") or ";4c" in resp
    except Exception:
        return False
    finally:
        if old is not None:
            try:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
            except Exception:
                pass
```

Placement at step 6.5 (after APC but before COLORTERM/xterm checks) is correct:
Sixel takes precedence over halfblock for terminals that don't support TGP but do
support Sixel.

### 4.3 PIL → Sixel Encoding

```python
def _to_sixel(image: "PILImage.Image", max_cols: int = 80, max_rows: int = 24) -> str:
    """Encode a PIL image as a DCS Sixel string.

    DCS = ESC P <params> q <sixel-data> ESC \\
    Each 'sixel' = one column of 6 vertical pixels, encoded as chr(value + 63).
    Returns empty string if PIL unavailable or image is empty.
    """
    if not _PIL_AVAILABLE:
        return ""
    cw, ch = _cell_px()
    if cw <= 0 or ch <= 0:
        return ""
    max_px_w = max_cols * cw
    max_px_h = max_rows * ch
    img = image.copy()
    img.thumbnail((max_px_w, max_px_h), PILImage.LANCZOS)
    img = img.convert("RGB")
    # Quantise to ≤256 colours (Sixel maximum)
    img_q = img.quantize(colors=256, method=PILImage.Quantize.MEDIANCUT)
    palette = img_q.getpalette()   # flat [R, G, B, R, G, B, …] × 256
    width, height = img_q.size
    pixels = list(img_q.getdata())

    # Determine which colour indices are actually used (skip unused registers)
    used_indices: set[int] = set(pixels)

    parts: list[str] = ["\x1bPq"]  # DCS + 'q' (Sixel intro)

    # Colour register declarations: only for indices present in the image
    for ci in sorted(used_indices):
        r = round(palette[ci * 3]     * 100 / 255)
        g = round(palette[ci * 3 + 1] * 100 / 255)
        b = round(palette[ci * 3 + 2] * 100 / 255)
        parts.append(f"#{ci};2;{r};{g};{b}")

    # Pixel data: one band = 6 rows
    for band_row in range(0, height, 6):
        band_height = min(6, height - band_row)
        for ci in sorted(used_indices):
            sixel_chars = []
            in_ci = False
            for col in range(width):
                val = 0
                for r in range(band_height):
                    row = band_row + r
                    if pixels[row * width + col] == ci:
                        val |= 1 << r
                if val:
                    in_ci = True
                sixel_chars.append(chr(val + 63))
            if in_ci:
                parts.append(f"#{ci}")
                parts.append(_sixel_rle("".join(sixel_chars)))
                parts.append("$")   # carriage return within band
        parts.append("-")           # line feed (advance 6 rows)

    parts.append("\x1b\\")  # ST = string terminator
    return "".join(parts)


def _sixel_rle(row: str) -> str:
    """Run-length encode a row of sixel characters: !N<char> for N ≥ 3."""
    out = []
    i = 0
    while i < len(row):
        ch = row[i]
        j = i + 1
        while j < len(row) and row[j] == ch:
            j += 1
        count = j - i
        out.append(f"!{count}{ch}" if count >= 3 else ch * count)
        i = j
    return "".join(out)
```

### 4.4 InlineImage Integration

Four changes to `InlineImage` in `widgets.py`:

**1. `__init__` — add `_sixel_seq` attribute** alongside existing attrs:

```python
# In InlineImage.__init__, after self._halfblock_strips = []:
self._sixel_seq: str = ""
```

Missing this init causes `AttributeError` in `render_line` if Sixel path is taken
before `_prepare_sixel` completes.

**2. `_prepare_sixel` — mirrors `_prepare_halfblock`:**

```python
def _prepare_sixel(self, img: "Any") -> None:
    from hermes_cli.tui.kitty_graphics import _to_sixel, _cell_px, _fit_image
    cw, ch = _cell_px()
    max_cols = self.size.width or 80
    seq = _to_sixel(img, max_cols=max_cols, max_rows=self.max_rows)
    self._sixel_seq = seq
    # _to_sixel returns "" when cw/ch are 0; guard before calling _fit_image
    # which asserts cw > 0 and ch > 0.
    if seq and cw > 0 and ch > 0:
        _, _cols, rows = _fit_image(img.convert("RGBA"), max_cols, self.max_rows, cw, ch)
        self._rendered_rows = rows
        self.styles.height = rows
```

**3. `render_line` — add Sixel branch** (after TGP, before halfblock):

The live `render_line` uses cap-based dispatch (calls `get_caps()` each render). Add
`GraphicsCap.SIXEL` to this chain and add a `_render_sixel_line` helper:

```python
def render_line(self, y: int) -> Strip:
    from hermes_cli.tui.kitty_graphics import GraphicsCap, get_caps
    cap = get_caps()
    if cap == GraphicsCap.TGP:
        return self._render_tgp_line(y)
    if cap == GraphicsCap.SIXEL:        # ← new
        return self._render_sixel_line(y)
    if cap == GraphicsCap.HALFBLOCK:
        return self._render_halfblock_line(y)
    return self._render_placeholder_line(y)

def _render_sixel_line(self, y: int) -> Strip:
    if y == 0 and self._sixel_seq:
        return Strip([Segment(self._sixel_seq)])
    # y > 0: return blank — the Sixel sequence occupies all rows in the terminal
    # framebuffer, so only row 0 emits it; higher rows must be blank to avoid
    # the placeholder text "[image: path]" appearing on every row after the first.
    return Strip.blank(self.size.width or 80)
```

**`on_unmount`:** No cleanup for Sixel images — they don't persist after the cursor
moves past them. Existing `on_unmount` (which deletes TGP image IDs) is unaffected.

**`watch_image` routing:** Add `GraphicsCap.SIXEL` branch between the TGP and
HALFBLOCK branches (mirrors the detection priority order TGP > SIXEL > HALFBLOCK):

```python
if cap == GraphicsCap.TGP:
    self._prepare_tgp(img)
elif cap == GraphicsCap.SIXEL:   # ← new
    self._prepare_sixel(img)
elif cap == GraphicsCap.HALFBLOCK:
    self._prepare_halfblock(img)
else:
    self._rendered_rows = 1
```

### 4.5 Thread Safety

Sixel encoding is CPU-bound (quantise + pixel loop). For Phase G, `_prepare_sixel`
runs synchronously on the app thread (same as the TGP sync path for small images).
A follow-up (not a Phase G requirement) can split into `_prepare_sixel_async` +
`_apply_sixel_result` using the same `LARGE_IMAGE_BYTES` threshold and
`app.call_from_thread` pattern as `_prepare_tgp_async` in Phase D.

### 4.6 Known Issues

| Issue | Mitigation |
|-------|------------|
| Sixel on scroll flickers — terminal redraws over sixel data | Accept as known limitation; document in user guide |
| 256-colour quantisation on gradient images looks banded | MEDIANCUT quantiser minimises banding; dithering is a follow-up |
| Sixel sequences are large (no alpha, raw pixel data) | `_sixel_rle` reduces repeated data; LANCZOS resize limits pixel count; unused registers skipped (§4.3) |
| `$TERM=xterm` would normally trigger HALFBLOCK (step 8) rather than Sixel | Detection chain places Sixel probe at step 6.5 — before COLORTERM (step 7) and xterm (step 8), so Sixel wins when the DA1 probe succeeds |

### 4.7 Tests — `tests/tui/test_sixel.py` (~12 tests)

- `test_sixel_probe_detected_via_env` — `HERMES_GRAPHICS=sixel` → `GraphicsCap.SIXEL`
  (env override already wired; test confirms end-to-end)
- `test_to_sixel_returns_string` — any RGB image → returns `str` starting with `\x1bP`
- `test_to_sixel_ends_with_st` — output ends with `\x1b\\`
- `test_to_sixel_contains_colour_register` — output contains `#0;2;`
- `test_sixel_rle_no_run` — `"ABC"` → `"ABC"` (no run, no encoding)
- `test_sixel_rle_short_run` — `"AAB"` → `"AAB"` (run < 3, no encoding)
- `test_sixel_rle_long_run` — `"AAAA"` → `"!4A"`
- `test_sixel_rle_mixed` — `"AAAABBC"` → `"!4ABBC"`
- `test_pil_unavailable_returns_empty` — monkeypatch `_PIL_AVAILABLE=False` → `""`
- `test_small_image_produces_output` — 4×4 solid colour → non-empty sixel string
- `test_rgba_image_no_crash` — RGBA input converted without exception
- `test_sixel_no_cleanup_on_unmount` — `on_unmount` does not emit any sequence

---

## 5. Implementation Order

```
Phase E (Vision, Low effort):
  tools/vision_tools.py          ← _format_vision_result + wire into vision_analyze_tool
  tests/tools/test_vision_inline.py (8 tests)

Phase F (ImageBar, Medium effort):
  hermes_cli/tui/widgets.py      ← ImageThumbnail (with @work thread loader), ImageBar
  hermes_cli/tui/app.py          ← compose + on_image_bar_thumbnail_clicked + on_image_mounted
  hermes_cli/tui/tool_blocks.py  ← ImageMounted class + post_message in _try_mount_media
  hermes_cli/config.py           ← display.image_bar: true|false
  tests/tui/test_image_bar.py    (15 tests)

Phase G (Sixel, High effort):
  hermes_cli/tui/kitty_graphics.py ← _sixel_probe (step 6.5), _to_sixel, _sixel_rle
  hermes_cli/tui/widgets.py        ← InlineImage.__init__ (_sixel_seq), _prepare_sixel,
                                      render_line Sixel branch, watch_image routing
  tests/tui/test_sixel.py          (12 tests)
```

---

## 6. File Changes

| File | Action | Phase |
|------|--------|-------|
| `tools/vision_tools.py` | MODIFY — `_format_vision_result` + wire into `vision_analyze_tool` | E |
| `tests/tools/test_vision_inline.py` | NEW — 8 tests | E |
| `hermes_cli/tui/widgets.py` | ADD — `ImageThumbnail`, `ImageBar`; MODIFY `InlineImage` (`_sixel_seq` init, `_prepare_sixel`, `render_line` Sixel branch, `watch_image` routing) | F, G |
| `hermes_cli/tui/app.py` | MODIFY — compose + `on_image_bar_thumbnail_clicked` + `on_image_mounted` | F |
| `hermes_cli/tui/tool_blocks.py` | MODIFY — `ImageMounted` class (inline) + post in `_try_mount_media` | F |
| `hermes_cli/config.py` | MODIFY — `display.image_bar` | F |
| `hermes_cli/tui/kitty_graphics.py` | ADD — `_sixel_probe` (step 6.5), `_to_sixel`, `_sixel_rle` | G |
| `tests/tui/test_image_bar.py` | NEW — 15 tests | F |
| `tests/tui/test_sixel.py` | NEW — 12 tests | G |
