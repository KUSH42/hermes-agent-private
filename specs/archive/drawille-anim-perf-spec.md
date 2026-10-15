# Drawille Animation Perf Optimisation Spec

**Scope:** `hermes_cli/tui/anim_engines.py` + `hermes_cli/tui/drawille_overlay.py`  
**Engines touched:** all that contain per-pixel loops or per-frame allocation  
**Tests target:** ~20 new unit tests; existing drawille tests must keep passing  
**High-effort items** (boid O(n²), ExternalTrail encode/decode bypass) are **deferred** — see memory.

---

## Phase A — Easy wins (5 items, ~30 LOC total)

### A1 — Hoist `max(w,1)` / `max(h,1)` divisors out of inner loops

**Problem:** `PerlinFlowEngine`, `FluidFieldEngine`, and `WaveFunctionEngine` each compute
`x / max(w, 1)` or `y / max(h, 1)` inside their innermost loops — a division + branch per pixel
per frame.

**Fix:** Before each loop body, compute `w_inv = 1.0 / max(w, 1)` and `h_inv = 1.0 / max(h, 1)`;
replace all in-loop usages.

Affected sites:
- `PerlinFlowEngine.next_frame()` — `fx = x / max(w, 1)`, `fy = y / max(h, 1)` inside `for y: for x:` (O(w×h) per frame)
- `FluidFieldEngine.next_frame()` — `self._curl(px / max(w, 1), py / max(h, 1), ...)` per particle; `_curl()` itself receives already-normalised coords so no further change needed inside `_curl`
- `WaveFunctionEngine.next_frame()` — `x = xi / max(w - 1, 1)` per column (O(w) hot loop); the packet update `self._pkt_px[i] = px / max(w * 2, 1)` iterates over 3 packets only — not worth hoisting

**Test:** `test_perlin_flow_no_per_pixel_division`, `test_fluid_field_no_per_pixel_division`, `test_wave_function_no_per_pixel_division` — for each engine construct with a small canvas, call `next_frame()` 3 times, assert non-empty string returned (smoke; correctness of hoist is verified by no-regression).

---

### A2 — Replace `try/except canvas.set()` with bounds check

**Problem:** ~50+ `canvas.set()` calls are wrapped in bare `except Exception: pass`. Python
exception machinery is ~10× slower than a simple `if` when the exception fires, and even when
it doesn't fire there's overhead from pushing/popping the frame. Drawille raises when coords are
negative or out of canvas bounds.

**Fix:** Replace each `try: canvas.set(x, y) except Exception: pass` block with:
```python
if 0 <= x < w and 0 <= y < h:
    canvas.set(x, y)
```

Affected engines (all in `anim_engines.py`):
- `NeuralPulseEngine.next_frame()` — node flash 5×5 block, edge walk
- `FlockSwarmEngine.next_frame()` — boid plot
- `ConwayLifeEngine.next_frame()` — cell plot
- `HyperspaceEngine.next_frame()` — star plot
- `PerlinFlowEngine.next_frame()` — pixel plot
- `FluidFieldEngine.next_frame()` — particle plot
- `LissajousWeaveEngine.next_frame()` — point plot
- `MandalaBloomEngine.next_frame()` — petal + spiral points
- `RopeBraidEngine.next_frame()` — strand plot
- `WaveFunctionEngine.next_frame()` — bar fill
- `TrailCanvas.to_canvas()` — pixel plot

Note: `_braille_density_set()` has the same `try/except canvas.set(x+ox, y+oy) except Exception: pass` pattern for each offset. Extend the function signature to
`def _braille_density_set(canvas, x, y, intensity, w, h)` and replace the try/except with
`if 0 <= x+ox < w and 0 <= y+oy < h: canvas.set(x+ox, y+oy)`. `_depth_to_density()` likewise
gains `w, h` parameters and forwards them to `_braille_density_set`. Update all call sites:
- `HyperspaceEngine.next_frame()` — calls `_braille_density_set` directly
- `AuroraRibbonEngine.next_frame()` — calls `_braille_density_set` directly
- `RopeBraidEngine.next_frame()` — calls `_depth_to_density()`; update to pass `w, h`
- Any other call to `_depth_to_density()` or `_braille_density_set` (grep before implementing)

**Test:** For each converted engine call `next_frame()` with a small canvas (w=10, h=5) and assert no exception and non-empty output. One dedicated test calls an engine with x/y guaranteed to go out-of-bounds (small w/h) and asserts no exception is raised.

---

### A3 — Pool `drawille.Canvas()` in `TrailCanvas`

**Problem:** `TrailCanvas.to_canvas()` calls `import drawille; c = drawille.Canvas()` on every
invocation — a fresh allocation + import lookup every frame.

**Fix:**
1. In `TrailCanvas.__init__`, import drawille once and store `self._canvas = drawille.Canvas()`.
2. In `to_canvas()`, reset the stored canvas by calling `self._canvas.clear()` (if the drawille
   API has it) or re-assign `self._canvas = drawille.Canvas()` only when `_heat` is empty
   (rare). If `drawille.Canvas` has no `clear()`, check the API; if missing, use a set-of-coords
   approach where we reconstruct cheaply by unset-ing previous pixels.

**Fallback if no clear():** At `__init__` time, detect once with
`self._canvas_has_clear = hasattr(self._canvas, 'clear')`. In `to_canvas()`: if
`_canvas_has_clear`, call `self._canvas.clear()` before re-setting pixels. If not, keep
`_prev_pixels: set[tuple[int,int]]` tracking the last frame's set pixels; call
`self._canvas.unset(x, y)` for pixels in `_prev_pixels` that are no longer in `_heat`, then
`self._canvas.set(x, y)` for current pixels, then update `_prev_pixels`. This avoids
reallocation every frame regardless of which drawille API is present.

**Test:** `test_trail_canvas_canvas_reuse` — call `tc.frame()` 5 times, patch `drawille.Canvas`
and assert it's constructed at most once (or ≤ 2 times if the clear-fallback path re-allocs on
empty heat).

---

### A4 — Cache edge lengths in `NeuralPulseEngine`

**Problem:** `NeuralPulseEngine._init()` already computes `math.hypot(ax-bx, ay-by)` per edge
pair for the knn sort. Then in `next_frame()`, the draw-edges block recomputes
`math.hypot(bx-ax, by-ay)` per edge per frame to determine `steps`.

**Fix:** In `_init()`, after building `self._edges`, also build:
```python
self._edge_steps: dict[tuple[int,int], int] = {}
for i, (ax, ay) in enumerate(self._nodes):
    for j in self._edges[i]:
        bx, by = self._nodes[j]
        self._edge_steps[(i, j)] = max(int(math.hypot(bx - ax, by - ay)), 1)
```

In `next_frame()` draw-edges block, replace:
```python
steps = max(int(math.hypot(bx - ax, by - ay)), 1)
```
with:
```python
steps = self._edge_steps.get((i, j), 1)
```

**Note:** Edges in `self._edges` are directional (i → j from knn), so `(i, j)` keys are unique
— no deduplication or key sorting needed. `_init` is re-called when `n` changes or first run;
`_edge_steps` is rebuilt from scratch each time `_init` runs (already guaranteed since the full
`_init` replaces `self._edges` and `self._nodes`).

**Test:** `test_neural_pulse_edge_steps_cached` — call `_init(50, 20, 10)`, assert
`_edge_steps` is non-empty and each value matches `math.hypot` computed from stored node coords.

---

### A5 — Hoist `max(row_len - 1, 1)` divisor in `_render_multi_color`

**Problem:** In `drawille_overlay.py` `_render_multi_color()`, the inner `for char_idx` loop
computes `char_idx / max(row_len - 1, 1)` per character. This is a Python division per char per
row per frame.

**Fix:** Before the `for char_idx` loop, compute:
```python
row_inv = 1.0 / max(row_len - 1, 1)
```
Then: `pos = char_idx * row_inv + drift`

**Test:** `test_render_multi_color_divisor_hoisted` — construct a minimal object with
`_resolved_multi_colors` set and `_resolved_multi_color_rgbs` pre-populated, call
`_render_multi_color("abc\ndef", 0.0)`, assert returns `Text` with non-zero span count (smoke;
the hoist is a no-logic-change refactor verified by no regression).

---

## Phase B — Medium effort (3 items, ~60 LOC total)

### B1 — Sine/cosine lookup tables in trig engines

**Problem:** `WaveInterferenceEngine`, `PerlinFlowEngine`, `AuroraRibbonEngine`,
`LissajousWeaveEngine`, and `MandalaBloomEngine` all call `math.sin()` / `math.cos()` per pixel
or per step per frame. `animation.py` already has `_get_sine_table(period)` and `_SINE_TABLES`
but nothing in `anim_engines.py` uses them.

The existing table stores `(sin(2π*i/period)+1)/2` (normalised 0..1). Engines need raw `[-1,1]`
values. Add a second table type.

**Fix:**

1. In `anim_engines.py`, add a module-level raw sine LUT (1024 entries, full period):
```python
import math as _math

_LUT_SIZE = 1024
_LUT_SIZE_F = float(_LUT_SIZE)
_TWO_PI_INV = _LUT_SIZE / (2.0 * _math.pi)

_SIN_LUT: list[float] = [_math.sin(2.0 * _math.pi * i / _LUT_SIZE) for i in range(_LUT_SIZE)]
_COS_LUT: list[float] = [_math.cos(2.0 * _math.pi * i / _LUT_SIZE) for i in range(_LUT_SIZE)]

def _lut_sin(angle: float) -> float:
    return _SIN_LUT[int(angle * _TWO_PI_INV) % _LUT_SIZE]

def _lut_cos(angle: float) -> float:
    return _COS_LUT[int(angle * _TWO_PI_INV) % _LUT_SIZE]
```

2. Replace `math.sin(...)` / `math.cos(...)` inside hot inner loops with `_lut_sin(...)` /
   `_lut_cos(...)` in:
   - `WaveInterferenceEngine.next_frame()` — `math.sin(da * 0.4 - t*5)` and `math.sin(db * 0.4 - t*5)`
   - `PerlinFlowEngine.next_frame()` — `math.sin(fx*fk*6.28 + t*sk)` and `math.cos(...)` inside `sum()`
   - `AuroraRibbonEngine.next_frame()` — `math.sin(...)` per x in the octaves sum
   - `LissajousWeaveEngine.next_frame()` — `math.sin(a*s + delta)` and `math.sin(b*s)` per step
   - `MandalaBloomEngine.next_frame()` — `math.cos/sin` per step per fold, center spiral

   **Do NOT replace** `math.sin/cos` in:
   - `FluidFieldEngine._curl()` — called O(n_particles) = O(≤200) times per frame, not O(w×h); LUT overhead doesn't pay off
   - `_easing()`, `_lorenz()`, `_rk4_step()`, and other one-off/physics calls — LUT error (~0.006 rad at 1024 entries) is acceptable for visual rendering but accumulates in numerical integration

**Accuracy note:** 1024 entries gives max error of ~0.006 vs `math.sin`. For braille pixel
rendering this is invisible; for RK4 (StrangeAttractorEngine) it would accumulate — do not apply
there.

**Test:**
- `test_lut_sin_accuracy` — for 50 random angles in [0, 2π], assert `abs(_lut_sin(a) - math.sin(a)) < 0.01`
- `test_lut_cos_accuracy` — same for `_lut_cos` vs `math.cos`
- `test_wave_interference_smoke_lut`, `test_perlin_flow_smoke_lut`, `test_aurora_ribbon_smoke_lut`, `test_lissajous_smoke_lut`, `test_mandala_smoke_lut` — for each converted engine call `next_frame()` 3× on a small canvas (w=20, h=10), assert non-empty string (smoke; confirms no exception from LUT indexing)

---

### B2 — Pre-allocate `row_colors` in `_render_multi_color`

**Problem:** `_render_multi_color()` allocates `row_colors: list[str] = []` then appends per
character, per row, per frame. On a 120-col terminal with 8 rows that's 960 list appends + 8
list constructions per frame.

**Fix:** `_render_multi_color` is a method on `DrawilleOverlay` (in `drawille_overlay.py`).
`DrawilleOverlay` has no `__init__`; initialize the buffer in `on_mount()` by adding
`self._multi_color_row_buf: list[str] = []` there (alongside existing `on_mount` setup). At the
start of each row in `_render_multi_color`:
```python
if len(self._multi_color_row_buf) != row_len:
    self._multi_color_row_buf = [""] * row_len
row_colors = self._multi_color_row_buf
```
Then assign `row_colors[char_idx] = hex_c` instead of `.append()`.

The buffer is reused across rows of the same width (common case — all rows in a frame are the
same terminal width). Width changes only happen on resize.

**Test:** `test_render_multi_color_buffer_reuse` — after the first call to `_render_multi_color`,
capture `buf_id = id(obj._multi_color_row_buf)`; call again with the same frame string; assert
`id(obj._multi_color_row_buf) == buf_id` (same list object reused). Also assert both calls
return a `Text` instance with identical span content (regression guard).

---

### B3 — Pre-allocated row buffer in `_layer_frames`

**Problem:** `_layer_frames()` allocates `merged = []` then appends per character per row — same
pattern as B2. Also allocates `result_rows: list[str] = []` per call. For `CompositeEngine` with
N layers this function runs N-1 times per frame.

**Fix:** Module-level reusable buffers:
```python
_LAYER_ROW_BUF: list[str] = []
_LAYER_RESULT_BUF: list[str] = []
```

In `_layer_frames()`:
- Replace `merged = []` with `_LAYER_ROW_BUF.clear()` and use `_LAYER_ROW_BUF.append(...)`
- Replace `result_rows: list[str] = []` with `_LAYER_RESULT_BUF.clear()` and use
  `_LAYER_RESULT_BUF.append(...)`
- Change `return "\n".join(result_rows)` → `return "\n".join(_LAYER_RESULT_BUF)`

**Caveat:** `_layer_frames` is currently pure and stateless — module-level buffers make it
non-reentrant. This is fine because it's called only from the Textual event loop (single-threaded).
Add this comment directly above the buffer declarations:
```python
# Non-reentrant: mutated in-place per call. Safe because _layer_frames is only
# called from the Textual event loop (single-threaded). Do not call from workers.
```

**Test:** `test_layer_frames_reentrant_safety` — call `_layer_frames` with a pair of short
frames (3 rows × 5 chars of braille), assert the result equals a known reference string. Call
again with different frames, assert result changes. Confirms buffer is properly cleared between calls.

---

## Test file

All tests go in `tests/tui/test_drawille_perf.py`.

Rough structure:
```
test_perlin_flow_no_per_pixel_division        # A1
test_fluid_field_no_per_pixel_division        # A1
test_wave_function_no_per_pixel_division      # A1
test_bounds_check_no_exception_small_canvas   # A2 (parametrized over engines)
test_trail_canvas_canvas_reuse                # A3
test_neural_pulse_edge_steps_cached           # A4
test_render_multi_color_divisor_hoisted       # A5 (smoke)
test_lut_sin_accuracy                         # B1
test_lut_cos_accuracy                         # B1
test_wave_interference_smoke_lut              # B1
test_perlin_flow_smoke_lut                    # B1
test_aurora_ribbon_smoke_lut                  # B1
test_lissajous_smoke_lut                      # B1
test_mandala_smoke_lut                        # B1
test_render_multi_color_buffer_reuse          # B2
test_render_multi_color_correct_output        # B2 (regression)
test_layer_frames_overlay_mode               # B3
test_layer_frames_additive_mode              # B3
test_layer_frames_xor_mode                   # B3
test_layer_frames_buffer_cleared_between_calls # B3
```

~20 tests total.

---

## Performance benchmarking

Run before AND after full implementation to quantify the gains.

### Benchmark script

Save as `scripts/bench_anim.py` and run with `python scripts/bench_anim.py`:

```python
"""Before/after benchmark for drawille animation optimisations."""
import math, time, statistics
from hermes_cli.tui.anim_engines import (
    AnimParams, PerlinFlowEngine, FluidFieldEngine, WaveInterferenceEngine,
    NeuralPulseEngine, FlockSwarmEngine, AuroraRibbonEngine, MandalaBloomEngine,
    LissajousWeaveEngine, _layer_frames,
)
from hermes_cli.tui.drawille_overlay import DrawilleOverlay

REPS = 200
W, H = 120, 40  # typical terminal braille pixel dims (60 cols × 2, 10 rows × 4)
PARAMS = AnimParams(width=W, height=H, t=0.0, dt=1/15, particle_count=60, heat=0.5)

def bench(name, fn):
    # warmup
    for _ in range(10):
        fn()
    times = []
    for i in range(REPS):
        PARAMS.t = i * PARAMS.dt
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000)
    med = statistics.median(times)
    p95 = sorted(times)[int(REPS * 0.95)]
    print(f"{name:<40} median={med:.3f}ms  p95={p95:.3f}ms")

engines = [
    ("PerlinFlowEngine",       PerlinFlowEngine()),
    ("FluidFieldEngine",       FluidFieldEngine()),
    ("WaveInterferenceEngine", WaveInterferenceEngine()),
    ("NeuralPulseEngine",      NeuralPulseEngine()),
    ("AuroraRibbonEngine",     AuroraRibbonEngine()),
    ("MandalaBloomEngine",     MandalaBloomEngine()),
    ("LissajousWeaveEngine",   LissajousWeaveEngine()),
]
for name, eng in engines:
    bench(name, lambda e=eng: e.next_frame(PARAMS))

# _layer_frames composite cost (2 layers)
pf = PerlinFlowEngine(); wi = WaveInterferenceEngine()
bench("_layer_frames (2 engines, overlay)", lambda: _layer_frames(
    pf.next_frame(PARAMS), wi.next_frame(PARAMS), "overlay", 0.5))
```

### What to record

Capture the table printed by the script into the two columns below. Run on the same machine,
same terminal size, no other heavy processes. Use `PYTHONOPTIMIZE=1` if normally running optimised.

| Engine / path | Before (median ms) | After (median ms) | Δ% |
|---|---|---|---|
| PerlinFlowEngine | | | |
| FluidFieldEngine | | | |
| WaveInterferenceEngine | | | |
| NeuralPulseEngine | | | |
| AuroraRibbonEngine | | | |
| MandalaBloomEngine | | | |
| LissajousWeaveEngine | | | |
| _layer_frames (2 layers) | | | |

### Expected rough gains (per change)

| Change | Expected gain | Primary beneficiary |
|---|---|---|
| A1 divisor hoist | 3–8% | PerlinFlowEngine, FluidFieldEngine |
| A2 try/except → bounds check | 5–15% | all pixel-setting engines |
| A3 canvas pool | 2–5% | TrailCanvas-using engines |
| A4 edge step cache | 2–4% | NeuralPulseEngine |
| A5 divisor hoist | 1–3% | multi-color rendering path |
| B1 sin/cos LUT | 10–25% | WaveInterference, Perlin, Aurora, Lissajous, Mandala |
| B2 row buf reuse | 2–5% | multi-color rendering path |
| B3 layer buf reuse | 3–8% | CompositeEngine (N-layer blending) |

Cumulative expected gain on the worst-case engines (PerlinFlow, WaveInterference): **20–40%**
reduction in per-frame time. Gains are additive only where changes target different bottlenecks.

---

## Implementation order

1. A2 first (mechanical, no logic change, highest risk-adjusted payoff)
2. A1, A4, A5 (hoist / cache — mechanical)
3. A3 (TrailCanvas pool — slightly tricky if `drawille.Canvas` has no `clear()`)
4. B3 (`_layer_frames` buffers — pure function, easy to test)
5. B2 (`_render_multi_color` buffer — same pattern)
6. B1 (LUT tables — most lines, but straightforward substitution)

Run `python -m pytest tests/tui/test_drawille_perf.py -x -q --override-ini="addopts="` after
each phase.

---

## Out of scope (deferred high-effort)

- Boid O(n²) → spatial grid
- ExternalTrail encode/decode bypass (engine pixel-coord API)

These are tracked in memory for a future session.
