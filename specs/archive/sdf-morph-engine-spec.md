# SDF Morph Engine Spec

**Status:** Draft 2 — 2026-04-18  
**Scope:** New `SDFMorphEngine` drawille overlay engine + optional startup splash.
Renders large braille-canvas letter forms that smoothly morph into each other
using Signed Distance Field interpolation. No new heavy deps — PIL only.

---

## What it looks like

A full-canvas (or centered region) braille animation where one letter form
dissolves into the next. Three render modes:

**Filled** — solid braille silhouette of the letter. Clean and bold.

**Outline** — only the boundary of the letter, 1–2 dots wide. Ethereal,
glowing-line aesthetic. Looks best with a color.

**Dissolve** — during morph, dots near the boundary flicker in/out based on a
spatially coherent noise field, creating an organic sand-dissolve transition.

Example sequence for `text: "HERMES"`:

```
 ██╗  ██╗        ███████╗        ██████╗  ...
 ██║  ██║        ██              ██   ██
 ███████║   →    █████      →    ██████   →  ...
 ██╔══██║        ██              ██   ██
 ██║  ██║        ███████╗        ██████
```
(shown as block chars for clarity; actual output is braille dots)

---

## How it works

### 1. SDF bake (once at startup)

For each unique character needed:

1. Render the glyph to a PIL `ImageDraw` bitmap at `SDF_RES × SDF_RES`
   (default 128×128). Use a monospace font (system mono with fallback chain).
2. Binary threshold → boolean mask (inside = True).
3. Compute signed distance transform (see §SDF from mask below).
4. Normalize to `[-1.0, 1.0]` range (clamp at ± `SDF_CLAMP` pixels, default 20).
5. Cache as `np.ndarray` shape `(SDF_RES, SDF_RES)` dtype `float32`.

All baking runs in a `@work(thread=True, group="sdf-bake")` **sync** worker
before the first frame renders (see §Threading contract). Until bake completes,
`tick()` returns `None` and canvas stays blank.

### 2. Morph interpolation

Two pointers: `_char_a` (current) and `_char_b` (target). Morph parameter
`t ∈ [0.0, 1.0]` advances each frame during the `"morph"` phase.

```python
sdf_frame = (1.0 - t) * sdf_cache[char_a] + t * sdf_cache[char_b]
```

Linear interpolation of the two SDF grids at `SDF_RES × SDF_RES`. The
zero-crossing of `sdf_frame` smoothly travels from A's boundary to B's.

When `t` reaches 1.0:
- `char_a = char_b`
- `char_b = next char in sequence`
- Enter `"hold"` phase for `hold_ms`
- Then enter `"morph"` phase again

### 3. Canvas render

Scale `sdf_frame` from `SDF_RES × SDF_RES` to dot resolution
`dot_w × dot_h` where `dot_w = canvas_w * 2`, `dot_h = canvas_h * 4`.

Resize using `scipy.ndimage.zoom` if available (float-preserving), else numpy
bilinear. Never convert through `uint8` — the SDF zero-crossing values near
0.0 would be destroyed by 8-bit quantization.

Compute a boolean dot mask from the scaled SDF (see §Render modes), then
convert to drawille canvas via `_mask_to_canvas(mask)` (see §Drawille
bulk-set). Apply color and return the braille frame string.

### 4. SDF from mask

```python
def _sdf_from_mask(mask: np.ndarray) -> np.ndarray:
    """Signed distance field from binary mask. scipy preferred, fallback numpy."""
    try:
        from scipy.ndimage import distance_transform_edt
        outside = distance_transform_edt(~mask).astype(np.float32)
        inside  = distance_transform_edt(mask).astype(np.float32)
        return outside - inside
    except ImportError:
        return _dead_reckon_sdf(mask)
```

**`_dead_reckon_sdf` — numpy vectorized fallback (no Python loops):**

```python
def _dead_reckon_sdf(mask: np.ndarray) -> np.ndarray:
    """Approximate signed DT via iterative numpy roll propagation."""
    h, w = mask.shape
    INF = float(h + w + 1)
    # Worst-case Manhattan distance across the grid is (h-1)+(w-1).
    # Each iteration propagates by 1 cell in each of 4 directions.
    # h+w iterations is a safe upper bound; early-break on convergence.
    MAX_ITER = h + w

    def _dt(m: np.ndarray) -> np.ndarray:
        d = np.where(m, 0.0, INF).astype(np.float32)
        for _ in range(MAX_ITER):
            prev_sum = d.sum()
            d = np.minimum(d, np.roll(d,  1, axis=0) + 1)
            d = np.minimum(d, np.roll(d, -1, axis=0) + 1)
            d = np.minimum(d, np.roll(d,  1, axis=1) + 1)
            d = np.minimum(d, np.roll(d, -1, axis=1) + 1)
            if d.sum() == prev_sum:   # no change → converged
                break
        return d

    return _dt(~mask) - _dt(mask)
```

Note: `np.roll` wraps edges, so border pixels get slightly wrong distances.
Acceptable at 128×128 for braille rendering. Worst case: 256 iterations of
vectorized numpy ops for a 128×128 grid (~20ms); typically converges much
earlier via the `prev_sum` early-break. scipy is strongly preferred and should
be available in most envs (it's a common ML dep).

---

## Threading contract

`SDFBaker.bake()` is CPU-bound and blocking. It is called from a **sync**
`@work(thread=True)` worker — not async. The `_baked` flag is a
`threading.Event` (not a plain bool) so reads from the event loop are safe:

```python
class SDFBaker:
    def __init__(self, ...) -> None:
        ...
        self.ready = threading.Event()   # set when bake() completes

    def bake(self, chars: str) -> None:
        """Call from worker thread (sync). Bakes all unique chars."""
        for ch in set(chars):
            if ch not in self._cache:
                self._cache[ch] = self._bake_char(ch)
        self.ready.set()
```

`SDFMorphEngine.tick()` checks `self._baker.ready.is_set()` (non-blocking,
thread-safe).

`start_bake` is called from `DrawilleOverlay.on_mount` which has app access.
The overlay passes itself or the app to the engine via the existing engine
`on_mount(overlay)` hook (add this hook to the engine protocol — see
§Engine protocol extension below).

---

## Engine protocol extension

The existing engine protocol has: `__init__(cfg, canvas_w, canvas_h)` and
`tick(dt_ms) -> str | None`. Add one optional hook:

```python
def on_mount(self, overlay: "DrawilleOverlay") -> None:
    """Called by DrawilleOverlay.on_mount after engine is selected.
    Engines that need app access (e.g. for workers) implement this."""
    pass
```

`SDFMorphEngine.on_mount` implementation:

```python
def on_mount(self, overlay: "DrawilleOverlay") -> None:
    self._overlay = overlay
    overlay.run_worker(self._bake_worker, thread=True, group="sdf-bake")

def _bake_worker(self) -> None:   # sync def, runs in thread pool
    self._baker.bake(self._text)
```

`DrawilleOverlay.on_mount` calls `self._engine.on_mount(self)` for all engines
(no-op for engines that don't need it). Update `DrawilleOverlay.on_mount` in
`drawille_overlay.py`.

---

## Two use modes

### Mode A: DrawilleOverlay engine

Add `"sdf_morph"` as a 9th engine key in `drawille_overlay.py`. Selectable via
`/anim sdf_morph` or config:

```yaml
display:
  drawille_overlay:
    enabled: true
    engine: sdf_morph
    sdf_morph:
      text: "HERMES"          # string — must be length ≥ 2
      hold_ms: 900            # ms to hold each letter before morphing
      morph_ms: 700           # ms for the morph transition
      render_mode: dissolve   # filled | outline | dissolve
      outline_width: 0.08     # outline mode: SDF threshold (fraction of [-1,1])
      dissolve_spread: 0.15   # dissolve mode: noise influence width
      font_size: 96           # PIL font size for SDF bake
      color: "#00ff66"
      color_b: null           # if set, color lerps color→color_b during morph
```

### Mode B: Startup splash

A pre-TUI animation that runs BEFORE `HermesApp.run()` in `cli.py`,
optionally co-existing with the TTE runner.

Config (new section in `display` config):
```yaml
display:
  startup_sdf_splash:
    enabled: false            # off by default
    text: "HERMES"
    morph_ms: 600
    hold_ms: 400
    render_mode: dissolve
    color: "#00ff66"
    total_duration_s: 3.0
```

Implementation: `tte_runner.py`-style — direct stdout writes, no Textual.
See §Startup splash implementation below.

---

## New files

| File | Contents |
|------|----------|
| `hermes_cli/tui/sdf_morph.py` | `SDFBaker`, `SDFMorphEngine`, `MorphState`, `_sdf_from_mask`, `_dead_reckon_sdf`, `_noise_grid`, `_mask_to_canvas`, render helpers |
| `hermes_cli/tui/sdf_splash.py` | Standalone startup splash runner (Mode B) |
| `tests/tui/test_sdf_morph.py` | Unit + engine tests |

### Modified files

| File | Change |
|------|--------|
| `hermes_cli/tui/drawille_overlay.py` | Register `"sdf_morph"` in `ENGINE_MAP`; add `on_mount(overlay)` hook to engine protocol; call `engine.on_mount(self)` in `DrawilleOverlay.on_mount` |
| `hermes_cli/tui/drawille_overlay.py` | Add SDF-specific fields to `AnimParams`: `sdf_text`, `sdf_hold_ms`, `sdf_morph_ms`, `sdf_render_mode`, `sdf_font_size`, `sdf_dissolve_spread`, `sdf_outline_width` |
| `hermes_cli/config.py` | Add `SdfSplashConfig` dataclass; add `startup_sdf_splash: SdfSplashConfig` field to `DisplayConfig` (or equivalent config class) |
| `cli.py` | Call `run_sdf_splash(cfg)` before `app.run()` if `cfg.display.startup_sdf_splash.enabled` |
| `hermes_cli/tui/perf.py` | Add `"sdf_bake_ms"`, `"sdf_frame_ms"` to `_PERF_COUNTER_NAMES` (NOT to `TOOL_PANEL_V3_COUNTERS` — wrong list) |

---

## `SDFBaker`

```python
import threading
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import numpy as np

_FONT_SEARCH_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "C:/Windows/Fonts/consola.ttf",
]

def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in _FONT_SEARCH_PATHS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()   # tiny but always available


class SDFBaker:
    def __init__(self, resolution: int = 128, font_size: int = 96) -> None:
        self._resolution = resolution
        self._font_size = font_size
        self._cache: dict[str, np.ndarray] = {}
        self.ready = threading.Event()

    def bake(self, chars: str) -> None:
        """Blocking. Call from worker thread only."""
        for ch in set(chars):
            if ch not in self._cache:
                self._cache[ch] = self._bake_char(ch)
        self.ready.set()

    def get(self, ch: str) -> np.ndarray:
        return self._cache[ch]

    def _bake_char(self, ch: str) -> np.ndarray:
        res = self._resolution
        img = Image.new("L", (res, res), 0)
        draw = ImageDraw.Draw(img)
        font = _load_font(self._font_size)

        bbox = draw.textbbox((0, 0), ch, font=font)
        glyph_w = bbox[2] - bbox[0]
        glyph_h = bbox[3] - bbox[1]
        x = (res - glyph_w) // 2 - bbox[0]
        y = (res - glyph_h) // 2 - bbox[1]
        draw.text((x, y), ch, fill=255, font=font)

        mask = np.array(img) > 127
        sdf = _sdf_from_mask(mask)

        CLAMP = 20.0
        sdf = np.clip(sdf, -CLAMP, CLAMP) / CLAMP
        return sdf.astype(np.float32)
```

---

## `SDFMorphEngine`

```python
class SDFMorphEngine:
    name = "sdf_morph"

    def __init__(self, cfg: "AnimParams", canvas_w: int, canvas_h: int) -> None:
        text = (cfg.sdf_text or "HERMES").strip()
        if len(text) < 2:
            text = (text + text + "HERMES")[:2]   # ensure ≥ 2 chars
        self._text = text
        self._hold_ms = cfg.sdf_hold_ms or 900
        self._morph_ms = cfg.sdf_morph_ms or 700
        self._mode = cfg.sdf_render_mode or "dissolve"
        self._outline_w = getattr(cfg, "sdf_outline_width", 0.08)
        self._dissolve_spread = cfg.sdf_dissolve_spread or 0.15
        self._color = cfg.color or "#00ff66"
        self._color_b = getattr(cfg, "color_b", None)
        self._cw = canvas_w
        self._ch = canvas_h

        self._baker = SDFBaker(resolution=128, font_size=cfg.sdf_font_size or 96)
        self._state = MorphState(
            char_a=text[0],
            char_b=text[1],
            t=0.0,
            phase="hold",
            phase_elapsed=0.0,
            seq_idx=0,
        )
        self._overlay: "DrawilleOverlay | None" = None

    def on_mount(self, overlay: "DrawilleOverlay") -> None:
        self._overlay = overlay
        overlay.run_worker(self._bake_worker, thread=True, group="sdf-bake")

    def _bake_worker(self) -> None:   # sync, runs in thread pool
        self._baker.bake(self._text)

    def tick(self, dt_ms: float) -> "str | None":
        if not self._baker.ready.is_set():
            return None
        self._advance_state(dt_ms)
        return self._render_frame()

    def _advance_state(self, dt_ms: float) -> None:
        s = self._state
        s.phase_elapsed += dt_ms
        if s.phase == "hold":
            if s.phase_elapsed >= self._hold_ms:
                s.phase = "morph"
                s.phase_elapsed = 0.0
                s.t = 0.0
        else:
            s.t = min(s.phase_elapsed / self._morph_ms, 1.0)
            if s.t >= 1.0:
                s.seq_idx = (s.seq_idx + 1) % len(self._text)
                s.char_a = self._text[s.seq_idx]
                s.char_b = self._text[(s.seq_idx + 1) % len(self._text)]
                s.t = 0.0
                s.phase = "hold"
                s.phase_elapsed = 0.0

    def _render_frame(self) -> str:
        s = self._state
        sdf_a = self._baker.get(s.char_a)
        sdf_b = self._baker.get(s.char_b)

        # Interpolate SDFs (stays in float32, no quantization)
        sdf = (1.0 - s.t) * sdf_a + s.t * sdf_b

        # Scale to dot resolution without uint8 round-trip
        dot_h = self._ch * 4
        dot_w = self._cw * 2
        sdf_scaled = _resize_sdf(sdf, dot_w, dot_h)

        # Build dot mask
        mask = _apply_render_mode(sdf_scaled, self._mode, s.t,
                                   self._outline_w, self._dissolve_spread)

        # Convert mask → drawille canvas → braille string
        frame = _mask_to_canvas(mask, dot_w, dot_h)

        # Apply color
        color = _resolve_color(self._color, self._color_b, s.t,
                                s.phase == "morph")
        return _apply_ansi_color(frame, color)
```

---

## Helper functions

### `_resize_sdf` — float-preserving resize

```python
def _resize_sdf(sdf: np.ndarray, target_w: int, target_h: int) -> np.ndarray:
    """Resize SDF grid without uint8 quantization. scipy preferred."""
    src_h, src_w = sdf.shape
    try:
        from scipy.ndimage import zoom
        zy = target_h / src_h
        zx = target_w / src_w
        return zoom(sdf, (zy, zx), order=1).astype(np.float32)
    except ImportError:
        # numpy fallback: nearest-neighbor (less smooth but correct signs)
        yi = (np.arange(target_h) * src_h / target_h).astype(int)
        xi = (np.arange(target_w) * src_w / target_w).astype(int)
        return sdf[np.ix_(yi, xi)]
```

### `_apply_render_mode` — dot mask from SDF

```python
def _apply_render_mode(sdf: np.ndarray, mode: str, t: float,
                        outline_w: float, dissolve_spread: float) -> np.ndarray:
    if mode == "filled":
        return sdf < 0.0
    elif mode == "outline":
        return np.abs(sdf) < outline_w
    else:  # dissolve
        noise = _noise_grid(sdf.shape[1], sdf.shape[0], t)
        return sdf < (noise * dissolve_spread)
```

### `_noise_grid` — spatially coherent noise for dissolve

The key requirement: adjacent pixels must have similar values (coherent), so
the dissolve looks like flowing sand, not TV static. Achieve this by using
low-frequency basis and layering:

```python
# Module-level cache: (w, h, t_quantized) → np.ndarray
_noise_cache: dict[tuple, np.ndarray] = {}

def _noise_grid(w: int, h: int, t: float) -> np.ndarray:
    t_q = round(t * 50) / 50.0   # quantize to 0.02 steps → reuse between frames
    key = (w, h, t_q)
    if key in _noise_cache:
        return _noise_cache[key]

    xs = np.linspace(0, 1, w, dtype=np.float32)
    ys = np.linspace(0, 1, h, dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)

    # Low-frequency sin basis — spatially smooth (~4 cycles across canvas)
    # Layer 3 octaves for organic look
    n  = np.sin(xx * 6.28 * 2 + t_q * 2.1) * np.cos(yy * 6.28 * 3 + t_q * 1.7)
    n += np.sin(xx * 6.28 * 5 + t_q * 3.3) * np.cos(yy * 6.28 * 4 + t_q * 2.9) * 0.5
    n += np.sin(xx * 6.28 * 9 + t_q * 5.1) * np.cos(yy * 6.28 * 7 + t_q * 4.3) * 0.25
    n /= 1.75   # normalize to [-1, 1]

    _noise_cache[key] = n
    if len(_noise_cache) > 200:   # bounded cache
        _noise_cache.pop(next(iter(_noise_cache)))
    return n
```

The `linspace(0, 1)` input and small integer multipliers (`2, 3, 5, ...`) mean
adjacent pixels are spatially close on the sine wave → smoothly varying values.

### `_mask_to_canvas` — vectorized drawille bulk-set

```python
def _mask_to_canvas(mask: np.ndarray, dot_w: int, dot_h: int) -> str:
    import drawille
    canvas = drawille.Canvas()
    # np.where returns arrays of coords; iterate once
    ys, xs = np.where(mask[:dot_h, :dot_w])
    # drawille has no bulk API — loop is unavoidable but xs/ys are numpy int arrays
    # Use tolist() once to avoid per-element numpy overhead in the loop
    for x, y in zip(xs.tolist(), ys.tolist()):
        canvas.set(x, y)
    return canvas.frame()
```

For a typical 80×20 terminal: 160×80 = 12,800 dot cells max. Filled letter
covers ~30–40% → ~4,000–5,000 `set()` calls. At ~100ns/call (CPython overhead)
this is ~0.5ms. Acceptable within 8ms budget. If profiling shows this is the
bottleneck, consider a fork of drawille that accepts a coordinate array.

### `_resolve_color`

```python
from hermes_cli.tui.animation import lerp_color

def _resolve_color(color: str, color_b: "str | None",
                    t: float, is_morphing: bool) -> str:
    if color_b is None or not is_morphing:
        return color
    return lerp_color(color, color_b, t)
```

### `_apply_ansi_color`

```python
def _apply_ansi_color(text: str, hex_color: str) -> str:
    """Wrap braille frame string in ANSI 24-bit color escape."""
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    return f"\x1b[38;2;{r};{g};{b}m{text}\x1b[0m"
```

Delegate to DrawilleOverlay's existing colorize path if it already does this —
check `drawille_overlay.py` and reuse rather than duplicating.

---

## `MorphState` dataclass

```python
from dataclasses import dataclass

@dataclass
class MorphState:
    char_a: str
    char_b: str
    t: float             # 0.0 = fully char_a, 1.0 = fully char_b
    phase: str           # "hold" | "morph"
    phase_elapsed: float # ms elapsed in current phase
    seq_idx: int         # current index in self._text
```

---

## Performance budget

| Step | Target | Notes |
|------|--------|-------|
| SDF bake per char (thread, once) | < 200ms | scipy fast; fallback ~15ms/char |
| SDF lerp 128×128 (numpy) | < 0.5ms | two float32 arrays, one multiply |
| `_resize_sdf` to dot res | < 1ms | scipy zoom order=1 |
| `_noise_grid` (cached) | < 0.1ms | cache hit |
| `_noise_grid` (miss) | < 2ms | 3-octave numpy sin |
| `_mask_to_canvas` | < 1ms | ~4k set() calls |
| Total per frame | **< 5ms** | |

Run at clock divisor 2 (7.5 Hz). Log via `measure_v3("sdf_frame_ms")` in
`tick()` (event loop — fully thread-safe). `measure_v3("sdf_bake_ms")` in
`_bake_worker` runs on a worker thread — PerfRegistry writes are best-effort
(no lock; rare torn write is acceptable for performance diagnostics).

---

## Startup splash — `sdf_splash.py`

```python
def run_sdf_splash(cfg: "SdfSplashConfig") -> None:
    """
    Blocking. Runs before Textual starts. Direct stdout rendering.
    cfg is the SdfSplashConfig dataclass, not **dict spread.
    """
    import shutil, sys, time

    tw, th = shutil.get_terminal_size((80, 24))
    canvas_w, canvas_h = tw, max(th - 2, 4)

    baker = SDFBaker(font_size=96)
    baker.bake(cfg.text)   # blocking in main thread — acceptable pre-TUI

    # Construct a minimal AnimParams-like object for SDFMorphEngine
    class _Cfg:
        sdf_text = cfg.text
        sdf_hold_ms = cfg.hold_ms
        sdf_morph_ms = cfg.morph_ms
        sdf_render_mode = cfg.render_mode
        sdf_font_size = 96
        sdf_dissolve_spread = 0.15
        sdf_outline_width = 0.08
        color = cfg.color
        color_b = None

    engine = SDFMorphEngine(_Cfg(), canvas_w, canvas_h)
    engine._baker = baker  # inject pre-baked baker (baker.ready already set)

    sys.stdout.write("\x1b[?25l\x1b[2J\x1b[H")
    sys.stdout.flush()

    deadline = time.monotonic() + cfg.total_duration_s
    last = time.monotonic()
    try:
        while time.monotonic() < deadline:
            now = time.monotonic()
            dt_ms = (now - last) * 1000.0
            last = now
            frame = engine.tick(dt_ms)
            if frame:
                sys.stdout.write("\x1b[H" + frame)
                sys.stdout.flush()
            time.sleep(1 / 15)
    finally:
        sys.stdout.write("\x1b[?25h\x1b[2J\x1b[H")
        sys.stdout.flush()
```

Wired in `cli.py`:
```python
if cfg.display.startup_sdf_splash.enabled:
    from hermes_cli.tui.sdf_splash import run_sdf_splash
    run_sdf_splash(cfg.display.startup_sdf_splash)
```

`SdfSplashConfig` dataclass in `hermes_cli/config.py`:
```python
@dataclass
class SdfSplashConfig:
    enabled: bool = False
    text: str = "HERMES"
    morph_ms: int = 600
    hold_ms: int = 400
    render_mode: str = "dissolve"
    color: str = "#00ff66"
    total_duration_s: float = 3.0
```

---

## Tests — target 22

### `test_sdf_morph.py`

**`SDFBaker` unit (no app):**
1. `bake()` populates cache for all unique chars in string
2. `bake()` with duplicate chars — only one cache entry created
3. `get()` returns ndarray shape `(128, 128)` dtype float32
4. SDF values are all in `[-1.0, 1.0]` range after normalization
5. SDF center value negative for a filled letter (inside the shape)
6. SDF corner value positive (far outside any glyph)
7. SDF near zero at the glyph boundary (within ±0.15 tolerance)
8. Space character and digit bake without error
9. `baker.ready` not set before `bake()`, set after

**`_dead_reckon_sdf` (fallback, no scipy):**
10. Returns array same shape as input mask
11. Inside pixels have negative values, outside have positive
12. Tested with a simple 32×32 filled rectangle mask

**`MorphState` / `_advance_state`:**
13. Hold phase transitions to morph after `hold_ms` elapsed
14. `t` increases proportionally to `dt_ms / morph_ms` during morph
15. `t` clamps at 1.0 and transitions back to hold, advancing `seq_idx`
16. `seq_idx` wraps around at end of text string

**`_noise_grid`:**
17. Returns array shape `(h, w)` with values in `[-1, 1]`
18. Spatially coherent: at least 90% of horizontally adjacent pairs satisfy
    `abs(noise[y,x] - noise[y,x+1]) < 0.5` (coherence check — not white noise)
19. Different `t` values produce different grids (animation progresses)
20. Cache hit returns identical array for same `(w, h, t_quantized)`

**Frame rendering (no app, call helpers directly):**
21. Filled mode: `sdf < 0` produces more set dots than outline mode at same SDF
22. Dissolve mode — use a synthetic `sdf_scaled`: half the array = -0.5 (inside),
    half = +0.5 (outside), call `_apply_render_mode(sdf_scaled, "dissolve", t=0.5,
    outline_w=0.08, dissolve_spread=1.0)`. Assert mask is neither all-True nor
    all-False (noise shifts some boundary dots in both directions).

**Engine integration (Pilot):**
23. `SDFMorphEngine` present in `ENGINE_MAP` in `drawille_overlay.py`
24. `/anim sdf_morph` command switches engine, no exception raised

---

## Open questions

1. **drawille bulk-set API**: Check if the `drawille` version pinned in
   `requirements.txt` has any `set_array` or batch API. If not, the
   ~4k-5k Python loop calls are the binding constraint. At 100ns/call in
   CPython 3.11 this is ~0.5ms — acceptable, but worth checking.

2. **Font bundling**: `_FONT_SEARCH_PATHS` covers Linux + macOS + Windows common
   paths. If all fail, `load_default()` returns a very small bitmap font (8px)
   that will look bad at `SDF_RES=128`. Consider bundling a small open-license
   TTF (e.g., ProggyClean.ttf, ~12KB) in `hermes_cli/assets/`. Low priority if
   DejaVuSansMono is present on target demo machine.

3. **`_apply_ansi_color` deduplication**: DrawilleOverlay likely already wraps
   output in ANSI color. Verify the existing `_colorize` path in
   `drawille_overlay.py` and reuse it instead of the local implementation.

4. **PIL `Image.Resampling.BILINEAR` compatibility**: `Image.BILINEAR` removed
   in Pillow 10+. The spec uses `_resize_sdf` via scipy/numpy so PIL is not used
   in the resize path — this is a non-issue. If PIL resize is ever added back,
   use `getattr(Image, "Resampling", Image).BILINEAR`.
