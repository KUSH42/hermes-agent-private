# Animation — CrossfadeEngine + SDFBaker timeout spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** ANIM-H1, ANIM-H2
**Test file:** `tests/tui/test_anim_crossfade_and_sdf_timeout.py`
**Estimated tests:** 10

---

## Summary

Two animation bugs. (1) `CrossfadeEngine` does not actually crossfade — it OR-layers both
engines at full strength for the entire transition and then snaps; the `progress` field is
never threaded into `_layer_frames`. (2) `SDFBaker` timeout is sampled between glyphs only;
a single slow `_bake_char` call (scipy-missing path using `_dead_reckon_sdf`, O(h·w·(h+w))
numpy ops) runs unbounded, `failed` never trips, and the orchestrator fallback path at
`anim_orchestrator.py:143-154` is dead.

---

## ANIM-H1 — CrossfadeEngine never blends progress

### Problem

`hermes_cli/tui/anim_engines/_composite.py:33-39`:
```python
def next_frame(self, params: AnimParams) -> str:
    if self.progress >= 1.0:
        return self.engine_b.next_frame(params)
    fa = self.engine_a.next_frame(params)
    fb = self.engine_b.next_frame(params)
    self.progress = min(1.0, self.progress + self.speed)
    return _layer_frames(fa, fb, "overlay")
```

`_layer_frames` mode `"overlay"` gives `b` when `b != 0`, else `a` — a hard overlay with no
weighting. `self.progress` is only used for the early-return guard at `>= 1.0`; it is never
passed to `_layer_frames`. Every rendered frame during the transition shows `engine_b` pixels
winning unconditionally wherever they are non-zero. The "smooth crossfade" is a hard cut.

`_layer_frames` already supports mode `"dissolve"` (`_base.py:208-212`) with a
deterministic spatial dither controlled by `heat`: `weight_b = 0.5 + heat * 0.5`. At
`heat=0` this is a 50/50 dither; at `heat=1` it is 100% b. To make `progress=0.0` show
only engine_a and `progress=1.0` show only engine_b, the fix must map `[0, 1]` to
`heat ∈ [-1, 1]` so that `heat=-1.0` gives `weight_b = 0.0` (all a) and `heat=1.0` gives
`weight_b = 1.0` (all b):

```
heat(progress) = 2.0 * progress - 1.0
```

### Fix

Change `CrossfadeEngine.next_frame` in
`hermes_cli/tui/anim_engines/_composite.py`:

```python
def next_frame(self, params: AnimParams) -> str:
    if self.progress >= 1.0:
        return self.engine_b.next_frame(params)
    fa = self.engine_a.next_frame(params)
    fb = self.engine_b.next_frame(params)
    heat = 2.0 * self.progress - 1.0   # maps [0,1] → [-1,1]; heat=-1 → all a, heat=1 → all b
    self.progress = min(1.0, self.progress + self.speed)
    return _layer_frames(fa, fb, "dissolve", heat=heat)
```

No changes to `_layer_frames` or `_base.py` — the existing dissolve path is correct.

### Behavior table

| `progress` | `heat` | `weight_b` | Expected blend |
|------------|--------|------------|----------------|
| 0.0        | -1.0   | 0.0        | 100 % engine_a |
| 0.5        | 0.0    | 0.5        | 50/50 dither   |
| 1.0        | early-return — `engine_b.next_frame` called directly | — | 100 % engine_b |

Note: `progress = 1.0` is handled by the early-return guard on line 35, not by
`_layer_frames`. The blend frame at the last step before `progress` reaches `1.0` will
approach but may not be exactly 100 % b; that is acceptable and matches the original intent.

### Tests (5)

- `test_crossfade_progress_zero_returns_engine_a` — construct `CrossfadeEngine(a, b, speed=0)`
  so progress stays at 0.0; call `next_frame` once; assert the result equals `a.next_frame`
  output (no b pixels survive at `heat=-1.0`; use deterministic single-pixel frames where
  a and b have non-overlapping braille bits so the assertion is unambiguous).
- `test_crossfade_progress_one_returns_engine_b` — set `engine.progress = 1.0`; call
  `next_frame`; assert result equals `b.next_frame` output byte-for-byte (early-return path).
- `test_crossfade_mid_progress_differs_from_endpoints` — `progress=0.5` (heat=0.0, 50/50
  dither); assert result is neither all-a nor all-b; use non-overlapping stub frames so any
  mixed pixel unambiguously indicates blending.
- `test_crossfade_monotonic_increase` — create `CrossfadeEngine(a, b, speed=0)` (progress
  stays fixed across `next_frame` calls); for each value in `[0.0, 0.05, 0.1, …, 0.95]`
  set `engine.progress = p` directly, call `next_frame` once, record the Hamming distance
  between the returned frame and the pure-b frame; assert the sequence of distances is
  monotonically non-increasing (result is more b-like as progress grows).
- `test_crossfade_phase_speed_config_respected` — construct two `CrossfadeEngine` instances
  with `speed=0.04` and `speed=0.08`; advance both 10 steps via `next_frame`; assert the
  `speed=0.08` instance has `progress` exactly `min(1.0, 10 * 0.08) = 0.8` and the
  `speed=0.04` instance has `progress = 0.4` (regression: progress must advance by `speed`
  per frame, not by `phase_crossfade_speed` from cfg).

---

## ANIM-H2 — SDFBaker `_bake_char` ignores timeout

### Problem

`hermes_cli/tui/sdf_morph.py:88-103`:
```python
def bake(self, chars: str) -> None:
    self._start_time = time.monotonic()
    try:
        for ch in set(chars):
            if ch not in self._cache:
                if time.monotonic() - self._start_time > self._timeout_s:
                    self.failed.set()
                    return
                self._cache[ch] = self._bake_char(ch)
        self.ready.set()
    except Exception:
        logger.warning("_SDFBaker.bake: glyph baking failed; splash will fall back", exc_info=True)
        self.failed.set()
```

The timeout check fires only in the gap between glyphs. `_bake_char` (lines 107-125) calls
`_sdf_from_mask` which, when scipy is absent (lines 50-51), falls through to
`_dead_reckon_sdf` (lines 53-71).

`_dead_reckon_sdf` runs two `_dt(m)` calls, each iterating `MAX_ITER = h + w` times with
four numpy roll-and-minimum operations per iteration. At `resolution=128`, `h = w = 128`,
`MAX_ITER = 256`; each call is roughly 0.1-0.2s → total ≈ 0.2-0.4s per glyph. A 6-char
default text string ("HERMES") processes at most 6 unique chars → up to 2.4s minimum even
with `timeout_s=0.5`. The between-glyph check never fires because `_bake_char` itself
doesn't return until `_dead_reckon_sdf` finishes.

Result: `failed` never gets set → `ready` never sets → the orchestrator's
`baker.failed.is_set()` check at `anim_orchestrator.py:143-154` is unreachable.

### Fix

Add a `deadline` parameter to `_dead_reckon_sdf` and to `_bake_char`. Check the deadline
inside `_dt`'s inner loop (the only tight loop in the scipy-absent path). Raise
`TimeoutError` when the deadline is exceeded; `bake()` catches it via the existing
`except Exception:` handler.

Changes to `hermes_cli/tui/sdf_morph.py`:

**1. `_dead_reckon_sdf` — add `deadline` parameter, check inside `_dt`:**

```python
def _dead_reckon_sdf(mask: np.ndarray, deadline: float | None = None) -> np.ndarray:
    """Approximate signed distance transform via iterative numpy roll propagation."""
    h, w = mask.shape
    INF = float(h + w + 1)
    MAX_ITER = h + w

    def _dt(m: np.ndarray) -> np.ndarray:
        d = np.where(m, 0.0, INF).astype(np.float32)
        for _ in range(MAX_ITER):
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError("_dead_reckon_sdf exceeded deadline")
            prev_sum = d.sum()
            d = np.minimum(d, np.roll(d,  1, axis=0) + 1)
            d = np.minimum(d, np.roll(d, -1, axis=0) + 1)
            d = np.minimum(d, np.roll(d,  1, axis=1) + 1)
            d = np.minimum(d, np.roll(d, -1, axis=1) + 1)
            if d.sum() == prev_sum:
                break
        return d

    return _dt(mask) - _dt(~mask)
```

**2. `_sdf_from_mask` — forward `deadline` to `_dead_reckon_sdf`:**

```python
def _sdf_from_mask(mask: np.ndarray, deadline: float | None = None) -> np.ndarray:
    try:
        from scipy.ndimage import distance_transform_edt
        outside = distance_transform_edt(~mask).astype(np.float32)
        inside = distance_transform_edt(mask).astype(np.float32)
        return outside - inside
    except ImportError:  # il-ex-1-exempt: swallow
        return _dead_reckon_sdf(mask, deadline=deadline)
```

**3. `SDFBaker._bake_char` — accept and forward `deadline`:**

```python
def _bake_char(self, ch: str, deadline: float | None = None) -> np.ndarray:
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
    sdf = _sdf_from_mask(mask, deadline=deadline)
    CLAMP = 20.0
    sdf = np.clip(sdf, -CLAMP, CLAMP) / CLAMP
    return sdf.astype(np.float32)
```

**4. `SDFBaker.bake` — compute deadline upfront, pass to `_bake_char`:**

```python
def bake(self, chars: str) -> None:
    """Blocking. Call from worker thread only."""
    self._start_time = time.monotonic()
    deadline = self._start_time + self._timeout_s
    try:
        for ch in set(chars):
            if ch not in self._cache:
                self._cache[ch] = self._bake_char(ch, deadline=deadline)
        self.ready.set()
    except Exception:
        logger.warning("_SDFBaker.bake: glyph baking failed; splash will fall back", exc_info=True)
        self.failed.set()
```

Note: the between-glyph timeout check in the original `bake()` is removed; `deadline`
passed to `_bake_char` covers both the within-glyph and between-glyph cases.
`TimeoutError` is a subclass of `Exception`, so the existing `except Exception:` handler
catches it without a separate branch.

### Tests (5)

- `test_bake_completes_under_timeout` — monkeypatch `_sdf_from_mask` to return a zero
  array immediately (scipy fast-path simulation); call `baker.bake("AB")`; assert
  `baker.ready.is_set()` is True and `baker.failed.is_set()` is False.
- `test_bake_timeout_during_single_char_sets_failed` — monkeypatch `_dead_reckon_sdf` to
  raise `TimeoutError("test timeout")`; set `baker._timeout_s = 0.001`; call
  `baker.bake("A")`; assert `baker.failed.is_set()` and not `baker.ready.is_set()`.
- `test_bake_timeout_during_second_char_sets_failed` — pre-populate `baker._cache["A"]`
  with a zero array so the first char is skipped; monkeypatch `_dead_reckon_sdf` to raise
  `TimeoutError("test")`; call `baker.bake("AB")`; assert `baker.failed.is_set()` and not
  `baker.ready.is_set()` (verifies deadline propagation into `_bake_char` for subsequent chars).
- `test_bake_logs_warning_on_failure` — monkeypatch `_dead_reckon_sdf` to raise
  `RuntimeError("injected")`; patch `sdf_morph.logger.warning`; call `baker.bake("X")`;
  assert `logger.warning` was called with `exc_info=True` (verify via `call_args`).
- `test_orchestrator_fallback_path_reached_on_baker_failure` — construct a minimal
  `AnimOrchestrator` with a stub overlay (duck-typed); inject an `SDFMorphEngine` whose
  `_baker.failed` is pre-set; call `get_sdf_engine(params, cfg, color, None)`; assert the
  returned engine is NOT the `SDFMorphEngine` instance and IS an instance of the fallback
  engine class (checking `anim_orchestrator.py:143-154` path).

---

## Implementation order

1. ANIM-H2 first — fixing the unbounded path eliminates a latent hang risk.
2. ANIM-H1 second — visible quality improvement with no correctness risk.

---

## Test file layout

```python
# tests/tui/test_anim_crossfade_and_sdf_timeout.py

class TestCrossfadeProgressWeighting: ...   # 5 tests
class TestSDFBakerTimeout: ...              # 5 tests
# Total: 10 tests
```

Tests use deterministic engine stubs (return fixed single-row braille frames with
non-overlapping pixels), monkeypatched `_dead_reckon_sdf` / `_sdf_from_mask`, and a mocked
`time.monotonic` where needed. No full app runs required.
