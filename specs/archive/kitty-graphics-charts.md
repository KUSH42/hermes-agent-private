# Kitty Graphics — Inline Charts & Rich Media

**Status:** Spec v7 (final)
**Priority:** P1
**Branch:** `feat/textual-migration`
**Depends on:** Textual >=8.2.3 (project constraint `>=1.0.0,<9` satisfies this),
  `pillow>=9.0.0`, `matplotlib>=3.8.0` (see §0 for install)
**Blocks:** Nothing — greenfield feature
**Tests targeted:** ~58

---

## 0. Dependencies

matplotlib and Pillow are **not** currently in `pyproject.toml`. Before Phase A,
add them. Choose one:

**Option A — base dependency (recommended: vision + execute_code are core use
cases):**
```toml
[project]
dependencies = [
    ...
    "pillow>=9.0.0,<11",
    "matplotlib>=3.8.0,<4",
]
```

**Option B — optional extra:**
```toml
[project.optional-dependencies]
vision = ["pillow>=9.0.0,<11", "matplotlib>=3.8.0,<4"]
```

All imports of `PIL` and `matplotlib` in implementation code must be guarded:
```python
try:
    from PIL import Image as PILImage
    _PIL_AVAILABLE = True
except ImportError:
    _PIL_AVAILABLE = False
```
If PIL is unavailable at render time, fall back to `GraphicsCap.NONE` behaviour
(text placeholder). This prevents ImportError from crashing the TUI.

---

## 1. Problem

The TUI renders zero visual content. Tool output, charts, plots, and vision
results are reduced to text or file paths. Users who run `execute_code` with a
matplotlib call see a `MEDIA:` path but never the image. Vision tool returns
image descriptions without the image itself.

Kitty terminal (and WezTerm, Ghostty) implement the Terminal Graphics Protocol
(TGP). There is no reason not to render inline.

---

## 2. Goals

1. Render images inline in the TUI output stream via Kitty TGP.
2. Degrade gracefully to Unicode halfblocks on non-TGP terminals.
3. Degrade to a styled text placeholder everywhere else — never crash.

Primary use cases (priority order):
1. `execute_code` → matplotlib/Plotly PNG → inline image block (Phase C)
2. Any tool returning `MEDIA: /path/to/file` → inline render (Phase C)
3. User-attached images → thumbnail preview (Phase C)
4. Vision tool result → show analyzed image beside description (Phase D —
   deferred; vision tool integration requires separate rework)

---

## 3. Architecture Overview

```
kitty_graphics.py          ← capability probe, KittyRenderer, halfblock helpers
widgets.py                 ← InlineImage widget
body_renderers/
  image_renderer.py        ← ImageRenderer (integrates with ToolPanel v3)
  __init__.py              ← register ImageRenderer
app.py                     ← on_unmount delete-all cleanup
tool_blocks.py             ← MEDIA: detection hook in STB.complete()
tools/code_execution_tool.py  ← matplotlib auto-capture
```

---

## 4. Terminal Capability Detection

**File:** `hermes_cli/tui/kitty_graphics.py`

### 4.0 Module-Level Imports for `kitty_graphics.py`

```python
from __future__ import annotations

import base64
import fcntl
import io
import math
import os
import struct
import sys
import termios
from enum import Enum, auto
from pathlib import Path
from typing import TYPE_CHECKING

import rich.color
from rich.segment import Segment
from rich.style import Style
from textual.strip import Strip

try:
    from PIL import Image as PILImage
    _PIL_AVAILABLE = True
except ImportError:
    PILImage = None  # type: ignore[assignment,misc]
    _PIL_AVAILABLE = False
```

### 4.1 Capability Levels

```python
from enum import Enum, auto

class GraphicsCap(Enum):
    TGP        = auto()   # Kitty TGP — full pixel fidelity
    SIXEL      = auto()   # Sixel — stretch goal (Phase D)
    HALFBLOCK  = auto()   # Unicode ▀/▄/█ 2-pixel-per-cell approximation
    NONE       = auto()   # Text placeholder only
```

### 4.2 Detection Sequence

Run once before Textual starts (blocking; called from `cli.py` before
`app.run()`). Result cached in module-level `_caps: GraphicsCap | None`.

```
1. $HERMES_GRAPHICS env var → if "tgp" / "sixel" / "halfblock" / "none"
   → parse and return immediately, skip all probing.

2. PIL not available → return NONE immediately.

3. $TERM_PROGRAM check (case-insensitive):
   "kitty"   → TGP
   "wezterm" → TGP  (WezTerm 20230408+ implements TGP)
   "ghostty" → TGP

4. $TERM check:
   starts with "xterm-kitty" → TGP

5. tmux override: if $TMUX is set at this point → return HALFBLOCK.
   (TGP passthrough is host-dependent; too risky to auto-detect.
    Users may override with $HERMES_GRAPHICS=tgp.)

6. Active APC query (skip if $TERM=dumb or sys.stdout is not a tty):
   Set stdin to raw mode, write query to stdout, read response with
   100 ms timeout. Query sequence:
     \x1b_Gi=31,s=1,v=1,a=q,t=d,f=32;AAAA\x1b\\
   If terminal responds with APC containing ";OK" → TGP.
   Always restore stdin to cooked mode in a finally block.

7. $COLORTERM=truecolor → HALFBLOCK

8. $TERM starts with "xterm" or "screen" → HALFBLOCK

9. Default → NONE
```

**Module-level cache:**
```python
_caps: GraphicsCap | None = None

def get_caps() -> GraphicsCap:
    global _caps
    if _caps is None:
        _caps = _detect_caps()
    return _caps

def _reset_caps() -> None:
    """Test-only: clear cached detection result."""
    global _caps
    _caps = None
```

**Testing:** Set `HERMES_GRAPHICS=none` in CI. All unit tests that call
`get_caps()` must call `_reset_caps()` in their fixture teardown so env var
overrides don't leak between tests.

```python
@pytest.fixture(autouse=True)
def reset_graphics_caps():
    yield
    from hermes_cli.tui.kitty_graphics import _reset_caps
    _reset_caps()
```

### 4.3 Cell Dimension Detection

TGP requires pixel dimensions. Full implementation with fallback chain:

```python
_TIOCGWINSZ = getattr(termios, "TIOCGWINSZ", 0x5413)

def _cell_px() -> tuple[int, int]:
    """
    Return (cell_width_px, cell_height_px).
    Uses TIOCGWINSZ ioctl → $HERMES_CELL_PX → (10, 20) fallback.
    """
    try:
        # struct winsize: unsigned short ws_row, ws_col, ws_xpixel, ws_ypixel
        buf = b"\x00" * 8
        result = fcntl.ioctl(1, _TIOCGWINSZ, buf)
        ws_row, ws_col, ws_xpixel, ws_ypixel = struct.unpack("HHHH", result)
        if ws_col > 0 and ws_row > 0 and ws_xpixel > 0 and ws_ypixel > 0:
            return ws_xpixel // ws_col, ws_ypixel // ws_row
    except Exception:
        pass

    env = os.environ.get("HERMES_CELL_PX", "")
    if env:
        try:
            w, h = env.split("x")
            cw, ch = int(w), int(h)
            if cw > 0 and ch > 0:
                return cw, ch
        except (ValueError, AttributeError):
            pass

    return 10, 20  # safe fallback: ~10px wide, ~20px tall per cell

_cell_px_cache: tuple[int, int] | None = None

def cell_width_px() -> int:
    global _cell_px_cache
    if _cell_px_cache is None:
        _cell_px_cache = _cell_px()
    return _cell_px_cache[0]

def cell_height_px() -> int:
    global _cell_px_cache
    if _cell_px_cache is None:
        _cell_px_cache = _cell_px()
    return _cell_px_cache[1]
```

---

## 5. Kitty TGP Wire Protocol

Reference: https://sw.kovidgoyal.net/kitty/graphics-protocol/

### 5.1 Escape Sequence Structure

Every TGP command is an APC sequence:

```
ESC_G {key=value,...}; {base64-payload} ESC\
```

- `ESC_G` = `\x1b_G`  (ESC `0x1B` + underscore `_` + `G`)
- `ESC\`  = `\x1b\\`  (ESC `0x1B` + backslash `\`)
- Key-value pairs: ASCII, comma-separated, before the semicolon
- Payload: standard base64 (RFC 4648 alphabet), after the semicolon
- Max payload per chunk: **4096 base64 characters** = 3072 raw bytes

### 5.2 Transmit + Display Keys

| Key | Values used | Meaning |
|-----|-------------|---------|
| `a` | `T` | action=transmit+display |
| `a` | `q` | action=query (capability probe only) |
| `a` | `d` | action=delete |
| `f` | `100` | format=PNG |
| `t` | `d` | transport=direct (inline base64) |
| `s` | N | source pixel width |
| `v` | N | source pixel height |
| `c` | N | columns (cells) to use on screen |
| `r` | N | rows (cells) to use on screen |
| `m` | `1` | more chunks follow |
| `m` | `0` | last chunk (or only chunk) |
| `q` | `2` | suppress terminal OK response |
| `i` | N | image ID 1–4294967295 |
| `d` | `I` | delete scope=by image ID |
| `d` | `A` | delete scope=all |

`z` (z-index) is **not used** in this implementation. Images render at the
terminal's default z-index (above the cell background, same plane as text).
Remove `z` from any earlier drafts.

### 5.3 Transmission Format

**Single chunk** (base64 payload ≤ 4096 chars):
```
\x1b_Ga=T,f=100,s={pw},v={ph},c={cols},r={rows},i={id},m=0,q=2;{b64}\x1b\\
```

**Multi-chunk — first chunk** (carries all geometry and image ID):
```
\x1b_Ga=T,f=100,s={pw},v={ph},c={cols},r={rows},i={id},m=1,q=2;{b64_1}\x1b\\
```

**Multi-chunk — continuation chunks** (geometry and `i=` are omitted; terminal
associates them with the open transmission started by the first chunk):
```
\x1b_Gm=1,q=2;{b64_N}\x1b\\
```

**Multi-chunk — final chunk** (m=0 closes the transmission):
```
\x1b_Gm=0,q=2;{b64_last}\x1b\\
```

> **Key rule:** `i=` appears **only in the first chunk**. Continuation chunks
> carry only `m` and `q`. Including `i=` in a continuation chunk will cause
> the terminal to treat it as a new image transmission and produce garbled
> output.

### 5.4 Delete Sequences

```
Delete placements for image ID N (no payload, empty after semicolon):
  \x1b_Ga=d,d=I,i={N};\x1b\\

Delete all images on screen (cleanup on exit):
  \x1b_Ga=d,d=A;\x1b\\
```

### 5.5 Chunking Algorithm

```python
def _chunk_b64(data: bytes) -> list[str]:
    """Split raw bytes into ≤4096-char base64 chunks."""
    b64 = base64.standard_b64encode(data).decode("ascii")
    return [b64[i : i + 4096] for i in range(0, len(b64), 4096)]
```

Complete sequence builder:
```python
def _build_tgp_sequence(
    image: "PILImage.Image",
    cols: int,
    rows: int,
    image_id: int,
) -> str:
    buf = io.BytesIO()
    # compress_level=1: fast encode; optimize=False: skip slow two-pass
    image.save(buf, format="PNG", optimize=False, compress_level=1)
    raw = buf.getvalue()
    pw, ph = image.size
    chunks = _chunk_b64(raw)

    if len(chunks) == 1:
        return (
            f"\x1b_Ga=T,f=100,s={pw},v={ph},c={cols},r={rows},"
            f"i={image_id},m=0,q=2;{chunks[0]}\x1b\\"
        )

    parts: list[str] = []
    parts.append(
        f"\x1b_Ga=T,f=100,s={pw},v={ph},c={cols},r={rows},"
        f"i={image_id},m=1,q=2;{chunks[0]}\x1b\\"
    )
    for chunk in chunks[1:-1]:
        parts.append(f"\x1b_Gm=1,q=2;{chunk}\x1b\\")
    parts.append(f"\x1b_Gm=0,q=2;{chunks[-1]}\x1b\\")
    return "".join(parts)
```

### 5.6 Image Sizing

```python
def _fit_image(
    img: "PILImage.Image",
    max_cols: int,
    max_rows: int,
    cw: int,
    ch: int,
) -> tuple["PILImage.Image", int, int]:
    """
    Resize img to fit within max_cols×max_rows cells.
    Returns (resized_image, actual_cols, actual_rows).
    cw and ch must be >0; caller guarantees this via _cell_px() fallback.
    """
    assert cw > 0 and ch > 0, f"cell dimensions must be positive, got ({cw}, {ch})"
    max_px_w = max_cols * cw
    max_px_h = max_rows * ch
    # thumbnail() preserves aspect ratio, shrinks only, never enlarges
    # LANCZOS chosen for high-quality downsampling (detail preservation in small images)
    img.thumbnail((max_px_w, max_px_h), PILImage.LANCZOS)
    pw, ph = img.size
    cols = math.ceil(pw / cw)
    rows = math.ceil(ph / ch)
    return img, cols, rows
```

---

## 6. KittyRenderer Class

```python
class KittyRenderer:
    """Encode a PIL.Image into a TGP escape sequence string."""

    def __init__(
        self,
        max_cols: int = 80,
        max_rows: int = 24,
        cw: int | None = None,
        ch: int | None = None,
    ) -> None:
        self._max_cols = max_cols
        self._max_rows = max_rows
        self._cw = cw if cw is not None else cell_width_px()
        self._ch = ch if ch is not None else cell_height_px()
        self._next_id: int = 1

    def render(
        self, image: "PILImage.Image"
    ) -> tuple[str, int, int, int]:
        """
        Return (escape_sequence, image_id, actual_cols, actual_rows).
        Caller emits the sequence at the current cursor position.
        """
        image_id = self._alloc_id()
        resized, cols, rows = _fit_image(
            image.convert("RGBA"),
            self._max_cols,
            self._max_rows,
            self._cw,
            self._ch,
        )
        seq = _build_tgp_sequence(resized, cols, rows, image_id)
        return seq, image_id, cols, rows

    def delete_sequence(self, image_id: int) -> str:
        return f"\x1b_Ga=d,d=I,i={image_id};\x1b\\"

    def delete_all_sequence(self) -> str:
        return "\x1b_Ga=d,d=A;\x1b\\"

    def _alloc_id(self) -> int:
        iid = self._next_id
        # Wraps 4294967295 → 1 (preserves 1-indexed range; 0 is reserved)
        self._next_id = (self._next_id % 4_294_967_295) + 1
        return iid
```

**Image ID collision note:** The ID space wraps after ~4.3 billion allocations.
In practice, a TUI session will never reach this limit. The `delete_all_sequence`
emitted at app exit removes all remaining placements regardless of ID, making
stale-ID leaks impossible across sessions. Within a session, a stale delete after
wrap would at worst flicker a newly placed image; the risk is negligible.

---

## 7. HalfblockRenderer

Unicode halfblock approximation for non-TGP terminals. Each terminal cell
represents two vertical pixels using `▀` (top half lit), `▄` (bottom half lit),
`█` (both lit), or ` ` (neither lit).

### 7.1 Luminance Helper

```python
def _luminance(rgb: tuple[int, int, int]) -> float:
    """
    Relative luminance per WCAG 2.1 formula (linearised sRGB).
    Returns value in [0.0, 1.0]. 0 = black, 1 = white.
    """
    def _lin(c: int) -> float:
        v = c / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)
```

**Threshold rationale:**
- `> 0.5` → "bright": perceptual midpoint of the luminance scale. Anything
  above this reads as light-colored in human vision.
- `< 0.1` → "dark": corresponds roughly to RGB ≤ 80 in all channels on a
  linear monitor. Empirically, cells below this threshold look indistinguishable
  from black on a dark terminal background, so rendering them as SPACE avoids
  spurious color noise.

These values are intentional design choices for dark-background terminals
(the dominant use case). Both thresholds can be made configurable in Phase D.

### 7.2 Renderer

`render_halfblock` returns `list[Strip]` — one `Strip` per output row — so that
`InlineImage.render_line(y)` can index directly without any conversion. This
avoids the `Strip.from_lines` API entirely (its signature varies across Textual
versions and expects `list[list[Segment]]`, not strings).

```python
# Imports already in §4.0: Segment, Strip, Style, rich.color

HALF_UP   = "▀"   # U+2580 — top half block
HALF_DOWN = "▄"   # U+2584 — lower half block
BLOCK     = "█"   # U+2588 — full block
SPACE     = " "

def render_halfblock(
    image: "PILImage.Image",
    max_cols: int = 80,
    max_rows: int = 24,
) -> list[Strip]:
    """
    Render image as halfblock art. 1 Strip per output row = 2 pixel rows.
    Accepts any PIL mode; converts to RGB internally.
    Returns list[Strip] ready for render_line(y) indexing.
    """
    img = image.convert("RGB")
    # Resize to exact cell grid: width=max_cols px, height=max_rows*2 px
    # LANCZOS: high-quality downsampling, preserves detail in small images
    img = img.resize((max_cols, max_rows * 2), PILImage.LANCZOS)
    w, h = img.size
    px = img.load()
    strips: list[Strip] = []

    for cell_row in range(h // 2):
        segments: list[Segment] = []
        for col in range(w):
            top_rgb: tuple[int, int, int] = px[col, cell_row * 2]
            bot_rgb: tuple[int, int, int] = px[col, cell_row * 2 + 1]
            top_dark = _luminance(top_rgb) < 0.1
            bot_dark = _luminance(bot_rgb) < 0.1

            if top_dark and bot_dark:
                segments.append(Segment(SPACE))
            elif top_dark:
                segments.append(
                    Segment(HALF_DOWN, Style(color=rich.color.Color.from_rgb(*bot_rgb)))
                )
            elif bot_dark:
                segments.append(
                    Segment(HALF_UP, Style(color=rich.color.Color.from_rgb(*top_rgb)))
                )
            else:
                avg: tuple[int, int, int] = tuple(
                    (t + b) // 2 for t, b in zip(top_rgb, bot_rgb)
                )  # type: ignore[assignment]
                segments.append(
                    Segment(BLOCK, Style(color=rich.color.Color.from_rgb(*avg)))
                )
        strips.append(Strip(segments))

    return strips
```

---

## 8. _load_image Helper

All imports (`Path`, `PILImage`, `_PIL_AVAILABLE`) are declared in §4.0.

```python
def _load_image(
    source: "PILImage.Image | Path | str",
) -> "PILImage.Image | None":
    """
    Load image from PIL.Image, Path, or str path.
    Returns None on any error (missing file, corrupt data, PIL unavailable).
    """
    if not _PIL_AVAILABLE:
        return None
    try:
        if isinstance(source, PILImage.Image):
            return source
        path = Path(source) if isinstance(source, str) else source
        if not path.exists():
            return None
        img = PILImage.open(path)
        img.load()  # force decode so errors surface here, not later
        return img
    except Exception:
        return None
```

---

## 9. InlineImage Widget

**File:** `hermes_cli/tui/widgets.py` (class added here)

### 9.1 Core Challenge: Emitting Raw Escape Sequences from Textual

Textual's rendering pipeline routes widget output through `render_line() →
Strip → Segment`. In Textual 8.x, `Segment` does not sanitize Python `str`
content for control characters — it passes the string bytes to the terminal
compositor as-is. TGP APC sequences (`\x1b_G...\x1b\\`) survive because:

- The terminal intercepts the APC sequence before the cell renderer sees it.
- The image is placed at the current cursor row; the cursor then advances by
  `rows` cells, which matches the widget's reserved height.

If a future Textual upgrade sanitizes Segment content, the fallback is
`_emit_raw()` (direct `sys.stdout.write()`). The widget already has this path.
Switch `_render_tgp_line(y=0)` to return a blank strip and call `_emit_raw()`
from `on_mount` / `on_resize` instead.

**Textual version note:** This approach is validated for Textual 8.x (project
constraint `>=1.0.0,<9`). Test against the installed 8.2.3 during Phase B.

### 9.2 Widget Implementation

Imports at the top of `hermes_cli/tui/widgets.py` (additions only):

```python
import sys
from pathlib import Path
from typing import Any, TYPE_CHECKING
import rich.text
from rich.segment import Segment       # public API (Textual re-exports from rich)
from textual.reactive import reactive
from textual.strip import Strip
from textual.widgets import Widget
from textual.events import Resize
try:
    from PIL import Image as PILImage  # type: ignore[import-untyped]
    _PIL_AVAILABLE_WIDGET = True
except ImportError:
    PILImage = None  # type: ignore[assignment,misc]
    _PIL_AVAILABLE_WIDGET = False
from hermes_cli.tui.kitty_graphics import (
    GraphicsCap,
    KittyRenderer,
    _get_renderer,
    _load_image,
    get_caps,
    render_halfblock,
)
```

Widget class:

```python
class InlineImage(Widget):
    """Display an image inline. Uses TGP, halfblock, or text placeholder."""

    DEFAULT_CSS = """
    InlineImage {
        width: 100%;
        height: auto;
    }
    """

    image: reactive[PILImage.Image | Path | str | None] = reactive(None)
    max_rows: reactive[int] = reactive(24)

    def __init__(
        self,
        image: "PILImage.Image | Path | str | None" = None,
        max_rows: int = 24,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._image_id: int | None = None
        self._rendered_rows: int = 1
        self._tgp_seq: str = ""
        self._halfblock_strips: list[Strip] = []
        self._src_path: str = ""    # display path for placeholder text
        self._pending_image = image  # stored until on_mount (size unknown)
        self.max_rows = max_rows

    def on_mount(self) -> None:
        # Defer image preparation until after layout so self.size.width is valid
        if self._pending_image is not None:
            self.image = self._pending_image

    def watch_image(
        self, new_image: "PILImage.Image | Path | str | None"
    ) -> None:
        if new_image is None:
            self._tgp_seq = ""
            self._rendered_rows = 1
            self.styles.height = 1
            self.refresh()
            return
        if isinstance(new_image, (str, Path)):
            self._src_path = str(new_image)
        img = _load_image(new_image)
        if img is None:
            # File missing, corrupt, or PIL unavailable — show placeholder
            self._tgp_seq = ""
            self._rendered_rows = 1
            self.styles.height = 1
            self.refresh()
            return
        cap = get_caps()
        if cap == GraphicsCap.TGP:
            self._prepare_tgp(img)
        elif cap == GraphicsCap.HALFBLOCK:
            self._prepare_halfblock(img)
        else:
            self._rendered_rows = 1
            self.styles.height = 1
        self.refresh()

    def _prepare_tgp(self, img: "PILImage.Image") -> None:
        if self._image_id is not None:
            # Delete old placement before allocating new ID to avoid flicker
            self._emit_raw(_get_renderer().delete_sequence(self._image_id))
            self._image_id = None  # clear before render in case render fails
        renderer = _get_renderer()
        renderer._max_cols = self.size.width or 80
        renderer._max_rows = self.max_rows
        seq, iid, cols, rows = renderer.render(img)
        self._image_id = iid
        self._tgp_seq = seq
        self._rendered_rows = rows
        self.styles.height = rows

    def _prepare_halfblock(self, img: "PILImage.Image") -> None:
        max_cols = self.size.width or 80
        self._halfblock_strips = render_halfblock(img, max_cols, self.max_rows)
        self._rendered_rows = len(self._halfblock_strips)
        self.styles.height = self._rendered_rows

    def render_line(self, y: int) -> Strip:
        cap = get_caps()
        if cap == GraphicsCap.TGP:
            return self._render_tgp_line(y)
        if cap == GraphicsCap.HALFBLOCK:
            return self._render_halfblock_line(y)
        return self._render_placeholder_line(y)

    def _render_tgp_line(self, y: int) -> Strip:
        if y == 0 and self._tgp_seq:
            return Strip([Segment(self._tgp_seq)])
        return Strip([Segment(" " * (self.size.width or 80))])

    def _render_halfblock_line(self, y: int) -> Strip:
        if y >= len(self._halfblock_strips):
            return Strip.blank(self.size.width or 80)
        return self._halfblock_strips[y]

    def _render_placeholder_line(self, y: int) -> Strip:
        if y == 0:
            txt = f"[image: {self._src_path or '?'}]"
            return Strip([Segment(txt)])
        return Strip.blank(self.size.width or 80)

    def _emit_raw(self, seq: str) -> None:
        """Write a TGP sequence directly to the terminal, bypassing Textual."""
        try:
            sys.stdout.write(seq)
            sys.stdout.flush()
        except Exception:
            pass

    def on_unmount(self) -> None:
        if self._image_id is not None:
            self._emit_raw(_get_renderer().delete_sequence(self._image_id))
            self._image_id = None

    def on_resize(self, event: Resize) -> None:
        # Re-render at new width; triggers watch_image which re-prepares TGP
        if self.image is not None:
            self.watch_image(self.image)
```

### 9.3 Module-Level KittyRenderer Singleton

```python
_renderer: KittyRenderer | None = None

def _get_renderer() -> KittyRenderer:
    global _renderer
    if _renderer is None:
        _renderer = KittyRenderer()
    return _renderer
```

### 9.4 App-Level Cleanup

In `HermesApp.on_unmount()`:

```python
# hermes_cli/tui/app.py — HermesApp.on_unmount
import sys
from hermes_cli.tui.kitty_graphics import get_caps, GraphicsCap, _get_renderer

async def on_unmount(self) -> None:
    if get_caps() == GraphicsCap.TGP:
        sys.stdout.write(_get_renderer().delete_all_sequence())
        sys.stdout.flush()
    # ... existing cleanup ...
```

This is a safety net: individual widgets emit per-image deletes on unmount.
The delete-all fires only if a widget was evicted without `on_unmount` being
called (e.g. app crash path).

---

## 10. ImageRenderer (body_renderers integration)

**File:** `hermes_cli/tui/body_renderers/image_renderer.py`

`ClassificationResult` and `ToolPayload` are imported from
`hermes_cli.tui.tool_payload` — they exist today per `module-map.md`.
`BodyRenderer` ABC is in `hermes_cli.tui.body_renderers.base`.

```python
import re
from pathlib import Path
from typing import TYPE_CHECKING
import rich.text
from hermes_cli.tui.tool_payload import ClassificationResult, ResultKind, ToolPayload
from hermes_cli.tui.body_renderers.base import BodyRenderer
from hermes_cli.tui.kitty_graphics import get_caps, GraphicsCap

if TYPE_CHECKING:
    from textual.widget import Widget
    from rich.console import RenderableType

_IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff"})
_MEDIA_RE = re.compile(r"^MEDIA:\s*(.+)$", re.IGNORECASE)


def _extract_image_path(raw: str) -> str | None:
    """Return path string if raw is a MEDIA: line or a bare image path."""
    m = _MEDIA_RE.match(raw.strip())
    if m:
        path = m.group(1).strip()
        return path if Path(path).suffix.lower() in _IMAGE_EXTS else None
    suffix = Path(raw.strip()).suffix.lower()
    return raw.strip() if suffix in _IMAGE_EXTS else None


class ImageRenderer(BodyRenderer):
    """Render MEDIA: paths and bare image paths as InlineImage widgets."""

    kind = ResultKind.IMAGE
    supports_streaming = False

    @classmethod
    def can_render(cls, result: ClassificationResult, payload: ToolPayload) -> bool:
        return _extract_image_path(payload.output_raw) is not None

    def build_widget(
        self, result: ClassificationResult, payload: ToolPayload
    ) -> "Widget":
        from hermes_cli.tui.widgets import InlineImage  # avoid circular import
        path = _extract_image_path(payload.output_raw) or ""
        return InlineImage(image=path, max_rows=24)

    def build(
        self, result: ClassificationResult, payload: ToolPayload
    ) -> "RenderableType":
        path = _extract_image_path(payload.output_raw) or payload.output_raw.strip()
        return rich.text.Text(f"[image: {path}]", style="dim")
```

**When `HERMES_GRAPHICS=none`:** `can_render` still returns True (the renderer
is valid), but `build_widget` returns an `InlineImage` whose `render_line`
emits a placeholder. No special-casing needed in the renderer itself.

**Register in `body_renderers/__init__.py`** — insert before FallbackRenderer:

```python
from .image_renderer import ImageRenderer

REGISTRY = [
    SearchRenderer,
    ImageRenderer,   # ← before Diff so MEDIA: lines don't accidentally match diff
    DiffRenderer,
    JsonRenderer,
    TableRenderer,
    CodeRenderer,
    LogRenderer,
    ShellOutputRenderer,
    EmptyStateRenderer,
    FallbackRenderer,
]
```

**`ResultKind.IMAGE` in `tool_payload.py`:**

```python
class ResultKind(Enum):
    TEXT    = auto()
    CODE    = auto()
    DIFF    = auto()
    SEARCH  = auto()
    LOG     = auto()
    JSON    = auto()
    TABLE   = auto()
    BINARY  = auto()
    IMAGE   = auto()   # ← new
    EMPTY   = auto()
```

---

## 11. MEDIA: Detection in StreamingToolBlock

**File:** `hermes_cli/tui/tool_blocks.py`, `StreamingToolBlock.complete()`

After the existing completion logic, check the accumulated plain text for a
`MEDIA:` line:

Add at module level in `tool_blocks.py` (alongside existing imports):

```python
import re
from hermes_cli.tui.body_renderers.image_renderer import _extract_image_path

# Regex at module level — compiled once:
_MEDIA_LINE_RE = re.compile(r"(?m)^MEDIA:\s*\S.*$")
```

The method is a member of `StreamingToolBlock`:

```python
def _try_mount_media(self) -> bool:
    """
    If completed output contains MEDIA: lines, replace body with InlineImage.
    Uses the LAST match so multiple matplotlib figures show the most recent one.
    Returns True if an image was mounted.
    """
    text = "\n".join(self._all_plain)
    # findall() with no capture groups returns list[str] of full line matches
    matches = _MEDIA_LINE_RE.findall(text)
    if not matches:
        return False
    path = _extract_image_path(matches[-1])  # last MEDIA: line = most recent figure
    if path is None:
        return False
    from hermes_cli.tui.widgets import InlineImage  # deferred: avoid circular at import time
    self._body.remove_children()
    self._body.mount(InlineImage(image=path, max_rows=24))
    return True
```

Call `self._try_mount_media()` at the top of `complete()`. If it returns `True`,
return early and skip the normal `CopyableRichLog` finalisation.

---

## 12. execute_code — matplotlib Auto-Capture

**File:** `tools/code_execution_tool.py`

Add `import tempfile` to the module imports if not already present.

```python
def _capture_matplotlib_output() -> str | None:
    """
    Save the most recent matplotlib figure to a temp PNG.
    Returns 'MEDIA: /path/to/file' or None if no figures exist.
    Called after code execution completes, before returning output.
    """
    try:
        import matplotlib.pyplot as plt
        fig_nums = plt.get_fignums()
        if not fig_nums:
            return None
        tmp = tempfile.NamedTemporaryFile(
            suffix=".png", prefix="hermes_chart_", delete=False
        )
        plt.figure(fig_nums[-1]).savefig(
            tmp.name, dpi=150, bbox_inches="tight"
        )
        plt.close("all")
        return f"MEDIA: {tmp.name}"
    except Exception:
        return None
```

After code execution produces its output string, append the capture result:

```python
output = run_code(code)  # existing path
media = _capture_matplotlib_output()
if media:
    output = output.rstrip() + "\n" + media
return output
```

---

## 13. Error Handling Strategy

All error handling follows a single rule: **never crash, always fall back to
the next tier**.

| Failure | Recovery |
|---------|----------|
| PIL not installed | `get_caps()` returns NONE; all code paths skip image work |
| matplotlib not installed | `_capture_matplotlib_output()` returns None (try/import guard) |
| Image file missing or corrupt | `_load_image()` returns None → placeholder |
| ioctl fails (e.g. in CI pipe) | `_cell_px()` catches exception → `(10, 20)` |
| TGP active query times out | Detection falls through to HALFBLOCK or NONE |
| stdin not restorable after raw query | `finally` block always calls `tcsetattr` |
| `sys.stdout.write()` fails in `_emit_raw` | Silently swallowed; image absent, no crash |
| `_build_tgp_sequence` raises (OOM, PIL bug) | `_prepare_tgp` should catch and fall back to placeholder |
| PNG encode is slow (>50 ms) | See threading note below |

**Threading threshold:** If PIL image size exceeds **2 MB** (raw pixel data:
`img.width * img.height * 4 > 2_000_000`), move `_prepare_tgp()` into a
`@work(thread=True)` call. Use `app.call_from_thread(self._apply_tgp_result,
seq, iid, rows)` to update widget state from the worker result. Do not
call `self.styles.height` from the worker thread.

For Phase A–C: keep `_prepare_tgp` synchronous; add threading in Phase D if
benchmarks show >50 ms encode time on realistic images.

---

## 14. Fallback Table

| Terminal | Detection | Capability |
|----------|-----------|------------|
| Kitty | `$TERM=xterm-kitty` | TGP |
| WezTerm | `$TERM_PROGRAM=wezterm` | TGP |
| Ghostty | `$TERM_PROGRAM=ghostty` | TGP |
| iTerm2 | `$TERM_PROGRAM=iTerm.app` | HALFBLOCK |
| Alacritty | `$TERM=alacritty` | HALFBLOCK |
| GNOME Terminal / VTE | `$COLORTERM=truecolor` | HALFBLOCK |
| tmux (any host) | `$TMUX` set | HALFBLOCK (override: `$HERMES_GRAPHICS=tgp`) |
| Unknown truecolor | `$COLORTERM=truecolor` | HALFBLOCK |
| Unknown xterm | `$TERM` starts with `xterm` | HALFBLOCK |
| CI / `$TERM=dumb` | `$TERM=dumb` or no tty | NONE |
| PIL unavailable | import fails | NONE |

---

## 15. File Changes

| File | Action | Notes |
|------|--------|-------|
| `pyproject.toml` | MODIFY | Add `pillow>=9.0.0,<11`, `matplotlib>=3.8.0,<4` |
| `hermes_cli/tui/kitty_graphics.py` | NEW | Everything in §4–§8 |
| `hermes_cli/tui/widgets.py` | MODIFY | Add `InlineImage` (§9) |
| `hermes_cli/tui/body_renderers/image_renderer.py` | NEW | `ImageRenderer` (§10) |
| `hermes_cli/tui/body_renderers/__init__.py` | MODIFY | Register `ImageRenderer` |
| `hermes_cli/tui/tool_payload.py` | MODIFY | Add `ResultKind.IMAGE` |
| `hermes_cli/tui/tool_blocks.py` | MODIFY | `_try_mount_media()` in `complete()` (§11) |
| `hermes_cli/tui/app.py` | MODIFY | `on_unmount` delete-all (§9.4) |
| `tools/code_execution_tool.py` | MODIFY | `_capture_matplotlib_output()` (§12) |
| `tests/tui/test_kitty_graphics.py` | NEW | §16.1 (20 tests) |
| `tests/tui/test_halfblock_renderer.py` | NEW | §16.2 (10 tests) |
| `tests/tui/test_inline_image.py` | NEW | §16.3 (16 tests) |
| `tests/tui/test_image_renderer.py` | NEW | §16.4 (12 tests) |

---

## 16. Implementation Phases

### Phase A — Foundation

1. Add `pillow` + `matplotlib` to `pyproject.toml`
2. `hermes_cli/tui/kitty_graphics.py`:
   - `GraphicsCap`, `get_caps()`, `_reset_caps()`, `_detect_caps()`
   - `_cell_px()`, `cell_width_px()`, `cell_height_px()`
   - `_luminance()`, `render_halfblock()`
   - `_chunk_b64()`, `_build_tgp_sequence()`, `_fit_image()`
   - `KittyRenderer`, `_get_renderer()`
   - `_load_image()`
3. Tests: `tests/tui/test_kitty_graphics.py` (20) + `tests/tui/test_halfblock_renderer.py` (10)

### Phase B — Widget

1. `InlineImage` in `widgets.py`
2. `HermesApp.on_unmount` cleanup hook
3. Tests: `tests/tui/test_inline_image.py` (16)

### Phase C — Tool Integration

1. `ResultKind.IMAGE` in `tool_payload.py`
2. `ImageRenderer` + `_extract_image_path` in `body_renderers/`
3. `_try_mount_media()` in `StreamingToolBlock.complete()`
4. `_capture_matplotlib_output()` in `code_execution_tool.py`
5. Tests: `tests/tui/test_image_renderer.py` (12)

### Phase D — Polish (deferred)

- Vision tool inline image (requires separate vision tool rework)
- `ImageBar` thumbnail preview
- `display.inline_images: auto | on | off` config option
- Threading for large image encode (>2 MB threshold)
- Luminance threshold config
- Sixel renderer (complex, flickery, low priority)

---

## 17. Test Plan

### 17.1 `tests/tui/test_kitty_graphics.py` (20 tests)

**Fixture:**
```python
@pytest.fixture(autouse=True)
def reset_caps(monkeypatch):
    """Isolate each test: clear cached cap and prevent terminal I/O."""
    monkeypatch.setenv("HERMES_GRAPHICS", "none")
    yield
    from hermes_cli.tui.kitty_graphics import _reset_caps
    _reset_caps()
```

**Capability detection (7):**
- `test_env_override_tgp` — `HERMES_GRAPHICS=tgp` → `GraphicsCap.TGP`
- `test_env_override_none` — `HERMES_GRAPHICS=none` → `GraphicsCap.NONE`
- `test_env_override_halfblock` — `HERMES_GRAPHICS=halfblock` → `GraphicsCap.HALFBLOCK`
- `test_term_program_kitty` — `TERM_PROGRAM=kitty`, unset `HERMES_GRAPHICS` → TGP
- `test_term_program_wezterm` — `TERM_PROGRAM=wezterm` → TGP
- `test_xterm_kitty_term` — `TERM=xterm-kitty` → TGP
- `test_tmux_forces_halfblock` — `TMUX=/tmp/tmux-123`, `TERM_PROGRAM=kitty` → HALFBLOCK

**Wire format (8):**
- `test_single_chunk_sequence` — 1×1 px image → single APC packet, `m=0`
- `test_multi_chunk_sequence` — 1000×1000 px image → multiple chunks, first `m=1`, last `m=0`
- `test_chunk_boundary_4096` — craft raw bytes that encode to exactly 4096 base64 chars → 1 chunk
- `test_chunk_boundary_4097` — raw bytes → 4097 base64 chars → 2 chunks
- `test_image_id_in_first_chunk_only` — multi-chunk sequence: `i=` in first, absent in continuations
- `test_delete_sequence_format` — `delete_sequence(42)` → `\x1b_Ga=d,d=I,i=42;\x1b\\`
- `test_delete_all_sequence_format` — `delete_all_sequence()` → `\x1b_Ga=d,d=A;\x1b\\`
- `test_q2_suppression_all_chunks` — every chunk in a multi-chunk sequence contains `q=2`

**Sizing (4):**
- `test_fit_image_shrinks_wide` — 1600×100 image, max_cols=80, cw=10 → cols≤80
- `test_fit_image_shrinks_tall` — 100×2400 image, max_rows=24, ch=20 → rows≤24
- `test_fit_image_preserves_aspect` — aspect ratio of output within 5% of input
- `test_cell_px_fallback` — mock `fcntl.ioctl` to raise OSError → returns `(10, 20)`

**ID management (1):**
- `test_alloc_id_wraps` — set `_next_id=4294967295`, call `_alloc_id()` → returns 4294967295, next call returns 1

### 17.2 `tests/tui/test_halfblock_renderer.py` (10 tests)

- `test_black_image_all_space` — solid black 4×4 → output contains only SPACE
- `test_white_image_all_block` — solid white 4×4 → output contains only `█`
- `test_top_bright_bot_dark` — top row max-white, bottom row black → `▄` chars absent, `▀` chars present
- `test_top_dark_bot_bright` — top row black, bottom row max-white → `▄` chars present, `▀` absent
- `test_both_bright_uses_block` — top and bottom mid-grey → `█` chars
- `test_output_row_count` — max_rows=5 → `len(strips) <= 5`
- `test_output_col_count` — max_cols=20 → each Strip has ≤20 segments
- `test_rgba_input_no_crash` — RGBA PIL image → no exception, returns list[Strip]
- `test_palette_input_no_crash` — palette-mode PIL image → no exception (convert("RGB") handles it)
- `test_returns_list_of_strips` — return type is `list[Strip]`

### 17.3 `tests/tui/test_inline_image.py` (16 tests)

All tests use `HERMES_GRAPHICS` env var to control cap without terminal I/O.

- `test_mount_with_path_tgp` — `HERMES_GRAPHICS=tgp`, valid PNG path → `_tgp_seq` non-empty
- `test_mount_with_pil_image_tgp` — `PIL.Image` passed → renders without crash
- `test_tgp_render_line_0_contains_seq` — `render_line(0)` → Strip segment contains `\x1b_G`
- `test_tgp_render_line_nonzero_blank` — `render_line(1)` → blank strip (no escape seq)
- `test_halfblock_render_line` — `HERMES_GRAPHICS=halfblock` → render_line(0) has no `\x1b_G`
- `test_none_cap_renders_placeholder` — `HERMES_GRAPHICS=none` → `[image:` in render_line(0)
- `test_height_set_after_mount` — `styles.height` == `_rendered_rows` after Pilot `pause()`
- `test_resize_triggers_re_prepare` — mock `watch_image`, call `on_resize` → called once
- `test_unmount_emits_delete` — spy on `_emit_raw`; unmount → called with delete seq
- `test_unmount_clears_image_id` — `_image_id` is None after unmount
- `test_watch_none_clears_seq` — `image = None` → `_tgp_seq == ""`
- `test_replace_image_deletes_old` — set image twice → `_emit_raw` called for first ID
- `test_invalid_path_shows_placeholder` — path `/tmp/nonexistent.png` → placeholder, no crash
- `test_none_image_no_crash` — `InlineImage(image=None)` → mounts without exception
- `test_max_rows_clamped` — `max_rows=3` → `_rendered_rows <= 3`
- `test_halfblock_strips_initialized` — `_halfblock_strips` is `[]` before any image set

### 17.4 `tests/tui/test_image_renderer.py` (12 tests)

- `test_can_render_media_png` — `"MEDIA: /tmp/foo.png"` → `True`
- `test_can_render_bare_png` — `"/tmp/foo.png"` → `True`
- `test_can_render_jpg` — `"MEDIA: /tmp/x.jpg"` → `True`
- `test_cannot_render_text` — `"hello world"` → `False`
- `test_cannot_render_media_txt` — `"MEDIA: /tmp/foo.txt"` → `False`
- `test_cannot_render_empty` — `""` → `False`
- `test_build_widget_returns_inline_image` — returns `InlineImage` instance
- `test_build_widget_path_extracted` — `InlineImage._pending_image == "/tmp/foo.png"`
- `test_registry_image_before_fallback` — `REGISTRY.index(ImageRenderer) < REGISTRY.index(FallbackRenderer)`
- `test_result_kind_image_importable` — `ResultKind.IMAGE` importable from `tool_payload`
- `test_media_last_line_used` — two `MEDIA:` lines → InlineImage gets path from last line (findall[-1])
- `test_build_fallback_returns_text` — `build()` returns `rich.text.Text` containing path

---

## 18. Risks and Mitigations

| Risk | Mitigation |
|------|------------|
| Chunk boundary off-by-one → garbled output | Boundary tests at 4096/4097 chars |
| `i=` in continuation chunks → garbled output | Explicit test + spec rule in §5.3 |
| Textual future version sanitizes `\x1b` in Segment | `_emit_raw` fallback path in widget; flip to it on upgrade |
| PIL unavailable → ImportError | Guard at import time; `get_caps()` returns NONE |
| ioctl unavailable → zero cell dims → division error | `_cell_px()` guards zero, falls back to (10, 20) |
| Image replace: delete sent, new render fails → blank cell | `_image_id` set to None before render; delete-all on exit catches leaks |
| `on_unmount` not called on crash | `HermesApp.on_unmount` delete-all is safety net |
| tmux passthrough garbles screen | Default HALFBLOCK under `$TMUX`; TGP is opt-in |
| Large PNG (>2 MB) → slow encode on event loop | Phase D: threshold-gated `@work(thread=True)` |
| `size.width == 0` before layout pass | `or 80` fallback in all width reads; `on_mount` defers preparation |
| matplotlib not installed → ImportError in capture | `try/import` in `_capture_matplotlib_output` |
| Multiple MEDIA: lines in one output | Take last match; spec says so explicitly |

---

## 19. Verification Checklist (Manual)

Steps 1–8 require a real terminal. Run with `HERMES_GRAPHICS=none` first to
confirm fallback before testing TGP.

1. Kitty: run `execute_code` with `import matplotlib.pyplot as plt; plt.plot([1,2,3]); plt.show()` → image renders inline below code block.
2. GNOME Terminal: same command → halfblock art or text placeholder, no crash, no garbled output.
3. `HERMES_GRAPHICS=none`: any image tool → `[image: /path]` placeholder only.
4. Rapid scroll through a turn with 5+ images → no garbled escape sequences.
5. Resize terminal to 80 cols then 160 cols while image visible → image re-renders to new width.
6. Exit TUI in Kitty → run `clear` in the shell → no ghost images in scrollback.
7. tmux wrapping Kitty: image shows as halfblock (not garbled TGP).
8. `HERMES_GRAPHICS=tgp` in tmux → TGP works (override respected).
9. `HERMES_GRAPHICS=none pytest tests/tui/` → all tests pass, no terminal I/O.

---

**Next step:** Phase A — `kitty_graphics.py` (all of §4–§8 except `InlineImage`)
plus 30 unit tests. Validate chunking and wire format before touching any widget.
