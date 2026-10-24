# TUI Animation Performance — All Optimizations

Covers every perf change made to `anim_engines.py`, `drawille_overlay.py`, and the canvas
layer from first-pass (Phase A+B, 2026-04-21) through BrailleCanvas replacement (2026-04-22).

---

## Benchmark setup

```
python scripts/bench_anim.py
W=120, H=40 braille pixels (≈ 60×10 terminal cells)
REPS=200, 10 warmup frames
```

---

## Final numbers (after all optimizations)

| Engine | median | p95 |
|---|---|---|
| PerlinFlowEngine | 1.901 ms | 2.198 ms |
| FluidFieldEngine | 0.198 ms | 0.204 ms |
| WaveInterferenceEngine | 0.970 ms | 0.991 ms |
| NeuralPulseEngine | 0.154 ms | 0.161 ms |
| AuroraRibbonEngine | 3.030 ms | 3.069 ms |
| MandalaBloomEngine | 0.661 ms | 0.705 ms |
| LissajousWeaveEngine | 1.295 ms | 1.339 ms |
| _layer_frames (2 layers, overlay) | 3.049 ms | 3.474 ms |

---

## AuroraRibbonEngine progression (captured in-session)

| State | median |
|---|---|
| Before any optimization | ~4.6 ms |
| After x-ramp cache (this session) | ~4.07 ms |
| After BrailleCanvas (this session) | 3.030 ms |
| **Total reduction** | **~34%** |

---

## Optimization log

### Phase A — Easy wins (commit `c2ad6ce9`, 2026-04-21)

**A1 — Hoist `max(w,1)`/`max(h,1)` divisors out of inner loops**

Engines compute `x / max(w, 1)` per pixel per frame — a division + branch at O(w×h) frequency.

Fix: pre-compute `w_inv = 1.0 / max(w, 1)` and `h_inv = 1.0 / max(h, 1)` before the loop body.

Affected: `PerlinFlowEngine`, `FluidFieldEngine`, `WaveInterferenceEngine`.

---

**A2 — Replace `try/except canvas.set()` with bounds checks (~50 sites)**

Every out-of-bounds pixel fired Python exception machinery (~10× slower than a plain `if`).
Even when no exception fires there's frame push/pop overhead.

Fix: `if 0 <= x < w and 0 <= y < h: canvas.set(x, y)` at every call site.

Also extended `_braille_density_set(canvas, x, y, intensity, w, h)` and
`_depth_to_density(canvas, x, y, depth, w, h)` with explicit bounds params — removed all
try/except inside those helpers too.

Affected: `NeuralPulseEngine`, `FlockSwarmEngine`, `ConwayLifeEngine`, `HyperspaceEngine`,
`PerlinFlowEngine`, `FluidFieldEngine`, `LissajousWeaveEngine`, `MandalaBloomEngine`,
`RopeBraidEngine`, `WaveFunctionEngine`, `TrailCanvas.to_canvas()`.

---

**A3 — Pool `drawille.Canvas()` in `TrailCanvas`**

`TrailCanvas.to_canvas()` was importing drawille and allocating a fresh `Canvas()` on every
call — one allocation per frame for every engine using trail decay.

Fix: allocate once in `__init__`, store as `self._canvas`. On reset: call `self._canvas.clear()`
if available; if not (drawille didn't expose `clear()` in all versions), track `_prev_pixels`
and call `self._canvas.unset(x, y)` on stale pixels only.

Note: superseded by BrailleCanvas (see below) — the pooled canvas is now a dict, allocation
cost is gone entirely.

---

**A4 — Cache edge step lengths in `NeuralPulseEngine`**

`next_frame()` recomputed `math.hypot(bx-ax, by-ay)` per edge per frame to determine draw
step count. The node graph is static between `_init()` calls.

Fix: in `_init()`, build `self._edge_steps: dict[tuple[int,int], int]`. Look up in
`next_frame()` instead of recomputing.

---

**A5 — Hoist `max(row_len - 1, 1)` divisor in `_render_multi_color`**

Inner `for char_idx` loop in `drawille_overlay.py` computed `char_idx / max(row_len-1, 1)`
per character.

Fix: `row_inv = 1.0 / max(row_len - 1, 1)` before the loop; `pos = char_idx * row_inv + drift`.

---

### Phase B — Medium effort (commit `c2ad6ce9`, 2026-04-21)

**B1 — 1024-entry sin/cos lookup tables**

`WaveInterferenceEngine`, `PerlinFlowEngine`, `AuroraRibbonEngine`, `LissajousWeaveEngine`,
and `MandalaBloomEngine` all call `math.sin()` / `math.cos()` per pixel per frame.

Fix: module-level LUTs in `anim_engines.py`:

```python
_LUT_SIZE = 1024
_TWO_PI_INV = _LUT_SIZE / (2.0 * math.pi)
_SIN_LUT = [math.sin(2*math.pi*i/_LUT_SIZE) for i in range(_LUT_SIZE)]
_COS_LUT = [math.cos(2*math.pi*i/_LUT_SIZE) for i in range(_LUT_SIZE)]

def _lut_sin(angle): return _SIN_LUT[int(angle * _TWO_PI_INV) % _LUT_SIZE]
def _lut_cos(angle): return _COS_LUT[int(angle * _TWO_PI_INV) % _LUT_SIZE]
```

Max error vs `math.sin`: ~0.006 rad — invisible at braille pixel resolution.

Not applied to: `FluidFieldEngine._curl()` (O(n_particles), not O(w×h)),
`StrangeAttractorEngine` RK4 (accumulated error matters for numerical integration).

---

**B2 — Pre-allocate `row_colors` buffer in `_render_multi_color`**

`_render_multi_color()` allocated `row_colors: list[str] = []` and appended per character,
per row, per frame — 960 appends + 8 list allocations per frame at 120-col terminal.

Fix: `self._multi_color_row_buf: list[str]` initialized in `on_mount()`; re-sliced to row
width only on resize. Assign by index inside the loop.

---

**B3 — Module-level row buffers in `_layer_frames`**

`_layer_frames()` allocated `merged = []` and `result_rows = []` per call. Called N-1 times
per frame by `CompositeEngine`.

Fix: module-level `_LAYER_ROW_BUF` and `_LAYER_RESULT_BUF`, cleared at entry. Non-reentrant
by design — safe because `_layer_frames` is only called from the Textual event loop.

---

### H1 — FlockSwarmEngine boid spatial grid (commit `be34c487`, 2026-04-21)

The boid steering loop was O(n²) — every boid checked every other boid for separation,
alignment, and cohesion.

Fix: `self._grid: dict[tuple[int,int], list[int]]` keyed by `(cell_x, cell_y)` with
`_BOID_CELL_SIZE = 20` (= cohesion/alignment radius). Rebuilt from scratch each frame
(`clear()` + O(n) fill). Neighbor search checks only the 3×3 cell neighborhood.

The dict is reused across frames (no reallocation). `_n_cols` / `_n_rows` computed once per
frame from canvas dims.

Expected gain: 15–55% reduction in `next_frame()` time at typical boid counts (60 particles).

---

### AuroraRibbonEngine x-ramp cache (2026-04-22, this session)

`AuroraRibbonEngine` uses 3 octaves of `freq * x / w * 2π` per x-position per frame.
These 3 × W multiplications were recomputed every frame.

Fix: cache as `self._x_phases: list[list[float]]` (one list per octave), rebuilt only on
width change. Unrolled the octave generator expression into explicit variable bindings
(`xp0, xp1, xp2`, `t0, t1, t2`) to reduce Python attribute lookups.

Before: ~4.6 ms → After: ~4.07 ms (**~12% gain**).

---

### BrailleCanvas — drawille dependency eliminated (2026-04-22, this session)

**Problem:** drawille's `Canvas` is a Python `defaultdict(dict)` with per-set-call dispatch
through `charmap`/`pixel_map` lookups inside the library — ~30% of per-frame time was spent
in `drawille.set()` and `drawille.normalize()` (profiled with `cProfile`). `TrailCanvas.to_canvas()`
also paid the `_canvas_has_clear` branch + `_prev_pixels` set arithmetic every frame.

**Fix:** `hermes_cli/tui/braille_canvas.py` — 45-line pure-Python replacement:

```python
_PIXEL_MAP = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))
_BRAILLE_OFFSET = 0x2800

class BrailleCanvas:
    __slots__ = ("_chars",)
    def __init__(self): self._chars: dict[tuple[int,int], int] = {}
    def set(self, x, y):
        ix, iy = int(x), int(y)
        if ix < 0 or iy < 0: return
        col, dx, row, dy = ix>>1, ix&1, iy>>2, iy&3
        key = (col, row)
        self._chars[key] = self._chars.get(key, 0) | _PIXEL_MAP[dy][dx]
    def frame(self):
        if not self._chars: return ""
        max_col = max(c for c,_ in self._chars) + 1
        max_row = max(r for _,r in self._chars) + 1
        return "\n".join(
            "".join(chr(_BRAILLE_OFFSET | self._chars.get((c,r), 0)) for c in range(max_col))
            for r in range(max_row)
        )
```

**Bit encoding** matches drawille exactly — verified against `drawille.py` source:
`pixel_map[y%4][x%2]`, `braille_char_offset = 0x2800`.

`TrailCanvas` simplified: `to_canvas()` now creates a fresh `BrailleCanvas` each call and
sets only pixels above threshold. `_canvas_has_clear`, `_prev_pixels`, `self._canvas` fields
all deleted. The fresh-canvas-per-call cost is lower than the old unset-diff approach because
dict allocation is cheap and the hot path is just `dict.get` + `|=`.

**Files changed:**
- `hermes_cli/tui/braille_canvas.py` — new (45 lines)
- `hermes_cli/tui/anim_engines.py` — import BrailleCanvas, simplify TrailCanvas, update `_make_canvas()` / `_make_trail_canvas()`
- `hermes_cli/tui/sdf_morph.py` — `_mask_to_canvas()` swapped to BrailleCanvas
- `hermes_cli/tui/services/spinner.py` — `build_helix_frames()` swapped to BrailleCanvas, `try/except ImportError` guard removed
- `hermes_cli/tui/app.py` — removed `try: import drawille` block
- `pyproject.toml` — `drawille` dependency removed

AuroraRibbonEngine before: ~4.07 ms → After: 3.030 ms (**~25% further gain, ~34% total from baseline**).

---

## Why AuroraRibbon is still the slowest

At 3.03 ms, AuroraRibbon dominates because it's the only engine doing O(w × bands) pixel
writes with intensity-weighted `_braille_density_set` (2×2 block per pixel). At W=120, that's
120 × 6 bands × 4 pixel writes = 2880 `canvas.set()` calls per frame vs. ~300–600 for the
others. The LUT and x-cache already eliminated the math overhead; the remaining cost is
pure Python dict mutation volume.

The deferred H2 optimization (ExternalTrail encode/decode bypass — engine pixel-coord API
instead of braille string round-trip) would address this class of engines, but requires a
protocol change across all engines.
