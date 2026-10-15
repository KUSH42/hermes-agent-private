# Animation — Reentrancy + Tick Safety (SPEC-ANM)

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** ANIM-LAYER-REENTRANCY, ANIM-EXTERNAL-TRAIL-SCALES, PERF-RGB-CACHE-CAP, plus animation-related portions of WRK spec (cross-ref WRK-6 AnimationClock, WRK-7 drawbraille tick — those are owned by SPEC-WRK; this spec covers the animation-internal half)
**Test file:** `tests/tui/test_animation_safety.py`
**Estimated tests:** 11

---

## Summary

Animation hot paths share **module-level mutable buffers** (`_LAYER_ROW_BUF`, `_LAYER_RESULT_BUF`, `_RGB_CACHE`, `_SINE_TABLES`) plus orchestrator `_external_trail` setattrs keyed on `_w/_h`. The comment claims single-threaded, but `CrossfadeEngine` + nested `CompositeEngine` reenter `_layer_frames` in the same frame, clobbering outer-call state and producing scrambled frames. Additionally `apply_external_trail` makes 8 Python method calls per braille cell per frame with no perf probe; `_RGB_CACHE` is "first-256-wins" not LRU. This spec eliminates the reentrancy hazard by moving buffers to per-call locals, adds the missing perf probes, and converts `_RGB_CACHE` to a real LRU.

> **Note:** WRK-6 (`AnimationClock` subscriber isolation) and WRK-7 (`drawbraille_overlay._tick` engine fallback) are owned by SPEC-WRK. This spec is animation-engine internals only.

---

## ANM-1 — `_layer_frames` uses per-call locals (closes ANIM-LAYER-REENTRANCY)

### Problem

`anim_engines.py:178-225`. `_LAYER_ROW_BUF` and `_LAYER_RESULT_BUF` are module-level lists mutated in place. Comment "single-threaded" is correct re: threads, but **not re: reentrancy** — `CompositeEngine` whose layers themselves call `_layer_frames` (nested composite, crossfade-of-composite) clobbers the outer call's state.

### Fix

**Per-call locals.** Delete `_LAYER_ROW_BUF` and `_LAYER_RESULT_BUF` from module scope; allocate fresh lists at function entry. List-allocation cost (~1µs) is negligible vs the per-cell Python work.

```python
def _layer_frames(frame_a: str, frame_b: str, mode: str, heat: float = 0.0) -> str:
    row_buf: list[str] = []
    result_buf: list[str] = []
    # rest of function unchanged — replace _LAYER_ROW_BUF → row_buf,
    # _LAYER_RESULT_BUF → result_buf throughout
```

Also remove the "Non-reentrant" comment block above the deleted module-level variables and the `# THREADING: UI-thread only` comments inside `CompositeEngine.next_frame` and `CrossfadeEngine.next_frame` — they are no longer accurate.

### Tests (3)

- `test_layer_frames_direct_call_is_reentrant` — call `_layer_frames` on two overlapping braille strings while a second call to `_layer_frames` is in progress (achieved via a mock that calls `_layer_frames` recursively from within the outer call's loop); assert both calls return independent correct results.
- `test_nested_composite_engine_no_clobber` — render `CompositeEngine([CompositeEngine([engine_a, engine_b]), engine_c])` with known single-cell frames; assert the returned frame equals the manually computed expected output (verifies no buffer clobber at the compositing boundary).
- `test_module_level_layer_buf_not_present` — `assert not hasattr(anim_engines, "_LAYER_ROW_BUF")`.

---

## ANM-2 — `apply_external_trail` perf probe + vectorized hot loop (closes ANIM-EXTERNAL-TRAIL-SCALES)

### Problem

`anim_orchestrator.py:438-450`. The inner loop (`for dy in range(4): for dx in range(2)`) makes 8 `et.set()` calls per braille character, each requiring a Python attribute lookup and a method call. At 80×24 cells = 1 920 cells/frame, worst case → **15 360 `et.set()` calls/frame** (921 600/s at 60 fps) with no perf instrumentation. The fix reduces the constant factor and adds visibility.

### Fix

1. **Perf probe.** Add `from hermes_cli.tui.perf import measure` to `anim_orchestrator.py` imports and wrap the method body:

```python
def apply_external_trail(self, frame_str: str, params: AnimParams,
                         cfg: "DrawbrailleOverlayCfg | None") -> str:
    """..."""
    if cfg is None or cfg.trail_decay <= 0:
        return frame_str
    # ... existing resize guard ...
    et = self._external_trail
    with measure("apply_external_trail", budget_ms=4):
        for row_idx, row in enumerate(frame_str.split("\n")):
            for col_idx, ch in enumerate(row):
                if 0x2800 <= ord(ch) <= 0x28FF:
                    bits = ord(ch) - 0x2800
                    for dy in range(4):
                        for dx in range(2):
                            if bits & (1 << (dy * 2 + dx)):
                                et.set(col_idx * 2 + dx, row_idx * 4 + dy, 1.0)
    et.decay_all()
    return et.to_canvas().frame()
```

   `measure()` uses a `finally` block and never swallows exceptions; no additional exception handling is needed here.

2. **Precomputed bit-position table.** Add a module-level constant (exempt from IL-A1 — tuple, immutable):

```python
# il-a1: immutable tuple, not a mutable buffer
_BRAILLE_BIT_POSITIONS: tuple[tuple[int, int, int], ...] = tuple(
    (dy * 2 + dx, dx, dy) for dy in range(4) for dx in range(2)
)
```

   Replace the nested `for dy / for dx` loop body with:

```python
for bit_idx, dx, dy in _BRAILLE_BIT_POSITIONS:
    if bits & (1 << bit_idx):
        et.set(col_idx * 2 + dx, row_idx * 4 + dy, 1.0)
```

   This eliminates the nested range allocation per cell.

### Tests (3)

- `test_apply_external_trail_perf_probe_records` — invoke `apply_external_trail` with a 2×2 braille frame; assert `PerfRegistry` has an entry for `"apply_external_trail"`.
- `test_apply_external_trail_correctness_unchanged` — golden-frame test: render a known braille frame through `apply_external_trail` before and after the fix; assert output matches pre-recorded result in `tests/tui/_anim_golden_frames.py`.
- `test_apply_external_trail_budget_warning_on_overrun` — patch `hermes_cli.tui.perf.log.warning` (the module-level Textual logger inside `perf.py`) and then call `apply_external_trail` with a `budget_ms=0` override (patch `measure` to use `budget_ms=0`); assert the patched `log.warning` was called with a message containing `"OVER"`.

---

## ANM-3 — `_RGB_CACHE` is real LRU (closes PERF-RGB-CACHE-CAP)

### Problem

`animation.py:99-110`. `_RGB_CACHE` is "first-256-wins": once full, new entries skip caching but recompute every frame. Multi-color list with N>256 stops → silent perf cliff.

### Fix

Replace the manual cache with `functools.lru_cache(maxsize=256)`. Rename `_parse_rgb` → `_rgb_cached` so callers know they are touching the cached entry point:

```python
import functools

@functools.lru_cache(maxsize=256)
def _rgb_cached(hex_str: str) -> tuple[int, int, int]:
    h = hex_str.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))

# Drop `_RGB_CACHE: dict[...]` and the manual `if len(_RGB_CACHE) < 256: ...` guard.
```

Update all call sites. In `animation.py` itself (`lerp_color` lines 128–129, `shimmer_text` lines 385–386) replace `_parse_rgb` → `_rgb_cached`. In `drawbraille_renderer.py` (line 16 import, lines 61 and 173) and `completion_list.py` (lines 256–258) update the import and all call sites from `_parse_rgb` to `_rgb_cached`.

### Tests (2)

- `test_rgb_cache_evicts_least_recently_used` — fill `_rgb_cached` to maxsize with distinct hex strings; call an early entry again (promoting it); add one more entry; assert `_rgb_cached.cache_info().currsize == 256` (eviction occurred, not a silent skip).
- `test_rgb_cache_correctness_after_eviction` — evict a previously cached entry by filling the cache; re-call the evicted hex; assert the returned RGB tuple is correct (same as direct parse).

---

## ANM-4 — Module-level mutable-state lint gate

### Problem

Future code can re-introduce shared module-level buffers in `anim_engines.py`/`animation.py`/`anim_orchestrator.py`.

### Fix

Add `tests/tui/test_invariants.py::TestAnimationSharedState::test_il_a1_no_module_level_mutable_buffers`. AST-walk the three animation files; reject any module-level `Assign` or `AnnAssign` whose target name matches `re.fullmatch(r"_?[A-Z][A-Z0-9_]+", name)` (all-caps identifiers, with or without a leading underscore — covers `_LAYER_ROW_BUF`, `_SINE_TABLES`, `_RGB_CACHE`, etc.) AND whose value AST node is `ast.List`, `ast.Dict`, `ast.Set`, or a `ast.Call` with func name in `{"list", "dict", "set"}` — unless the **immediately preceding source line** is a comment of the form `# il-a1: <reason>` (no blank line between the comment and the assignment).

`_RGB_CACHE` (after ANM-3) becomes the lru_cache-wrapped function, no module-level dict. `_SINE_TABLES` (`animation.py:82`) is a lazily-populated cache — values are computed on first access per period and never mutated after insertion. Add exemption comment immediately above its declaration:

```python
# il-a1: lazy-populated sine cache; each key is written once and never mutated
_SINE_TABLES: dict[int, list[float]] = {}
```

### Tests (3)

- `test_il_a1_passes_on_compliant_module` — write a temporary Python source file with no uppercase module-level mutable assignments; run the AST gate function; assert it returns no violations.
- `test_il_a1_rejects_module_level_list` — write a temporary Python source containing `_FOO_BUF: list[str] = []` with no exemption comment; assert the gate returns a violation naming `_FOO_BUF`.
- `test_il_a1_honors_exemption_comment` — write source with `# il-a1: reason\n_FOO_BUF: list[str] = []`; assert the gate returns no violations for that identifier.

---

> **Out of scope — OVERLAY-CTOR-WATCH-SWALLOW:** `DrawbrailleOverlay.watch_color/_b/_multi` bare-swallow logging is owned by **SPEC-CSS § CSS-5** (`spec_css_skin_var_diagnostics.md`). No work here.

---

## Implementation order

1. **ANM-1** first — pure refactor, no behavior change; unblocks ANM-4 lint gate.
2. **ANM-3** — drop-in `lru_cache` swap; also unblocks ANM-4 (removes `_RGB_CACHE` dict).
3. **ANM-2** — perf probe + bit-position table. Verify with golden-frame test.
4. **ANM-4** — invariant gate; lands once ANM-1 and ANM-3 are clean.

---

## Test file layout

```python
# tests/tui/test_animation_safety.py

class TestLayerFramesReentrancy: ...     # 3   ANM-1
class TestExternalTrailPerf: ...         # 3   ANM-2
class TestRgbCacheLru: ...               # 2   ANM-3
# Total: 8

# tests/tui/test_invariants.py (extension)
class TestAnimationSharedState: ...      # 3
# Total: 3

# Grand total: 11
```

Tests use synthetic `frame` payloads (lists of braille-char strings) and compare against pre-recorded golden frames stored in `tests/tui/_anim_golden_frames.py`.
