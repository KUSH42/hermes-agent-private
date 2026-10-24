# TUI Spec 18 — Skin / animation correctness II

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit-v2.md` (SKN2-1..21)
**Severity:** HIGH (SKN2-1..3); MED (SKN2-4..12); LOW (SKN2-13..21)
**Test file:** `tests/tui/test_skin_animation_ii.py`
**Estimated tests:** ~30

---

## Summary

Survivor skin/animation issues after Spec 12 (skin correctness + drift gates) and the polish/animation PR.

Most consequential: (1) `_get_sine_table` keys its `lru_cache` on the original `period` and *then* clamps `period = min(period, 2048)` — callers that pass `period=3000` retrieve a 2048-long table but index it modulo 3000 → `IndexError` on indices ≥2048; (2) interactive `apply_skin`/`apply_named_skin` does NOT call `_rgb_cached.cache_clear()` (only the watcher hot-reload path does), so shimmer/lerp use the old skin's RGB triples until LRU evicts naturally; (3) `_color_utils._resolve_color` rejects 8-char `#RRGGBBAA` even though the upstream skin loader/theme manager allows alpha-bearing hex — silently falls back to cyan.

---

## SKN2-1 [HIGH] `_get_sine_table` clamp order broken

### Problem
`hermes_cli/tui/animation.py:110-119`:
```python
@functools.lru_cache(maxsize=64)
def _get_sine_table(period: int) -> tuple[float, ...]:
    period = min(period, 2048)  # ← clamp runs AFTER the cache key is captured
    ...
    return tuple(... for i in range(period))
```
The clamp runs INSIDE the cached function, AFTER the key is captured. A caller that passes `period=3000` gets a 2048-element table, but `shimmer_text` then indexes it as `sine_tbl[char_tick % period_int]` where `period_int = period = 3000` → `IndexError` for any `char_tick % 3000 >= 2048`.

### Fix
Split into a public shim and a private cached core. The shim clamps before the cache key is formed:

In `hermes_cli/tui/animation.py`, replace the current single function with:

```python
def _get_sine_table(period: int) -> tuple[float, ...]:
    """Return precomputed sine table. Clamps period to [1, 2048] before caching."""
    period = min(max(int(period), 1), 2048)
    return _get_sine_table_cached(period)

@functools.lru_cache(maxsize=64)
def _get_sine_table_cached(period: int) -> tuple[float, ...]:
    """Internal LRU-cached worker. Caller must pre-clamp period."""
    two_pi_over_period = 2.0 * math.pi / period
    return tuple((math.sin(i * two_pi_over_period) + 1.0) / 2.0 for i in range(period))
```

Also fix the index in `shimmer_text` (same file, the loop at ~line 443):
```python
# Before:
sine_tbl = _get_sine_table(period)
period_int = period
# ...
t = sine_tbl[char_tick % period_int]

# After:
_clamped_period = min(max(int(period), 1), 2048)
sine_tbl = _get_sine_table(_clamped_period)   # shim already clamps, but be explicit
# ...
t = sine_tbl[char_tick % _clamped_period]
```

This is belt-and-braces: `_get_sine_table` clamps before caching, and `shimmer_text` uses the clamped value for the modulo index so both must agree.

**Callers to audit:** only `shimmer_text` calls `_get_sine_table` in production code. After the split, all call sites continue to call the public `_get_sine_table` shim; `_get_sine_table_cached` is internal only.

### Tests (3)
- `test_sine_table_clamp_before_cache` — call `_get_sine_table(3000)` and `_get_sine_table(2048)`; assert both return the same object (identical `id()` via cache hit on `_get_sine_table_cached`); assert `len(result) == 2048`.
- `test_shimmer_text_large_period_no_index_error` — call `shimmer_text("abc", tick=4999, dim="#000000", peak="#ffffff", period=5000)`; assert no `IndexError` raised and returns a `Text` instance.
- `test_get_sine_table_period_floor` — call `_get_sine_table(0)` and `_get_sine_table(-5)`; assert both return a tuple of length 1.

---

## SKN2-2 [HIGH] Skin hot-swap doesn't clear `_rgb_cached`

### Problem
`hermes_cli/tui/services/theme.py:69-132` (`ThemeService._do_refresh_runtime_skin_consumers`). The watcher hot-reload path in `theme_manager._apply_hot_reload_payload` (line 790) and `_check_for_changes` (line 733) both call `_animation._rgb_cached.cache_clear()`. However, interactive skin switching via `apply_skin()` or `apply_named_skin()` calls `_refresh_runtime_skin_consumers()` → `_do_refresh_runtime_skin_consumers()` — which does NOT clear the cache. Shimmer/lerp continue to use the old skin's RGB triples until all 256 LRU entries evict naturally.

### Fix
In `hermes_cli/tui/services/theme.py`, add the cache clears at the **start** of `_do_refresh_runtime_skin_consumers` (before the DOM walk), so old colours never reach the render pass:

```python
def _do_refresh_runtime_skin_consumers(self) -> None:
    """One DOM walk; refresh all skin consumers after current frame (SVC-13)."""
    from hermes_cli.tui import animation as _animation
    _animation._rgb_cached.cache_clear()          # SKN2-2: clear stale RGB triples
    _animation._get_sine_table_cached.cache_clear()  # SKN2-2: period set may change with skin
    from hermes_cli.tui.widgets import _clear_hint_cache, StatusBar, StreamingCodeBlock
    # ... rest of function unchanged ...
```

`_get_sine_table_cached` cache is also cleared because a skin change may alter the animation period configuration; clearing it is cheap and prevents period-mismatch stale hits.

**All callers of `_do_refresh_runtime_skin_consumers`:** only `_refresh_runtime_skin_consumers` at line 67, which is itself called by `apply_skin` (line 56) and `apply_named_skin` (line 62). No other callers. The hot-reload paths in `theme_manager.py` (lines 733, 790) clear the cache independently and are unaffected by this change.

### Tests (2)

Note: `apply_skin` and `apply_named_skin` defer `_do_refresh_runtime_skin_consumers` via `call_after_refresh`. Tests must call `_do_refresh_runtime_skin_consumers` directly (bypassing the deferred dispatch) to observe the cache clear synchronously. Alternatively, patch `call_after_refresh` to invoke the callable immediately.

- `test_apply_skin_clears_rgb_cache` — pre-populate `animation._rgb_cached` with a test key by calling `animation._rgb_cached("#aabbcc")`; call `_do_refresh_runtime_skin_consumers()` directly on a minimal `ThemeService` stub whose `app` has `call_after_refresh = lambda f: f()` and a no-op `_theme_manager.apply()`; assert `animation._rgb_cached.cache_info().currsize == 0`.
- `test_apply_named_skin_clears_rgb_cache` — same setup; call `_do_refresh_runtime_skin_consumers()` directly; assert `animation._get_sine_table_cached.cache_info().currsize == 0` (verifies both caches are cleared).

---

## SKN2-3 [HIGH] `_resolve_color` rejects 8-char hex

### Problem
`hermes_cli/tui/_color_utils.py:76`: the guard `if raw and raw.startswith("#") and len(raw) in (4, 7)` rejects a 9-character `#RRGGBBAA` string. The skin loader's `_HEX_RE` (`skin_loader.py:24`) and the theme manager's `_HEX_RE` (`theme_manager.py:139`) both allow alpha-bearing hex, so `#RRGGBBAA` values can legally reach `_resolve_color`. When they do, control falls to `_rich_to_hex(raw)` which fails and returns the cyan fallback `_DRAWBRAILLE_FALLBACK`.

### Fix
In `hermes_cli/tui/_color_utils.py`, in `_resolve_color`, inside the `if value.startswith("$"):` block, change the guard so that an 8-char alpha hex is handled:

```python
# Current (line ~76):
if raw and raw.startswith("#") and len(raw) in (4, 7):
    resolved_hex = raw if len(raw) == 7 else _expand_short_hex(raw)

# Replace with:
if raw and raw.startswith("#") and len(raw) in (4, 7, 9):
    if len(raw) == 9:
        resolved_hex = raw[:7]   # strip alpha channel
    elif len(raw) == 7:
        resolved_hex = raw
    else:
        resolved_hex = _expand_short_hex(raw)
```

Place this change only in the `if value.startswith("$"):` branch (lines 71-83). The `else:` branch that calls `_rich_to_hex(value)` for non-`$` values is unchanged.

### Tests (2)
- `test_resolve_color_8char_hex_strips_alpha` — build a fake `app` stub that returns `{"accent": "#ff000080"}` from `get_css_variables()`; call `_resolve_color("$accent", app)`; assert return value is `"#ff0000"`.
- `test_resolve_color_8char_hex_no_cyan_fallback` — same setup; assert return value does NOT equal `_DRAWBRAILLE_FALLBACK` (the cyan default `"#00d7ff"`).

---

## SKN2-4 — SKN2-12 [MED]

### SKN2-4: Add `.pkl.gz` cleanup to `gc_tte_cache`

**File:** `hermes_cli/tui/_tte_cache.py`, function `gc_tte_cache` (~line 171).

**Problem:** The cache was migrated from `.pkl.gz` to `.json.gz` (Spec 13). Old `.pkl.gz` files are never removed by the GC, so users who ran the previous format accumulate stale files forever.

**Fix:** Add a one-pass cleanup for `.pkl.gz` orphans immediately after the `.json.gz.tmp` cleanup pass and before the main survivors loop:

```python
# After the *.json.gz.tmp cleanup and before `files = list(cache_dir.glob("*.json.gz"))`:
for legacy in cache_dir.glob("*.pkl.gz"):
    try:
        legacy.unlink(missing_ok=True)
    except OSError:  # il-ex-1-exempt: concurrent deletion — ignore
        pass
```

**Test:** `test_gc_tte_cache_removes_pkl_gz` — create a `.pkl.gz` file and a valid `.json.gz` file in the cache dir; call `gc_tte_cache()`; assert the `.pkl.gz` is gone and the `.json.gz` survivor remains.

---

### SKN2-5: Use `_default_of` for `_DRAWBRAILLE_FALLBACK`

**File:** `hermes_cli/tui/_color_utils.py`, lines 7-8.

**Problem:** `_DRAWBRAILLE_FALLBACK = _CVARS["drawbraille-canvas-color"]` reads the raw value directly. Currently the value is the plain string `"#00d7ff"`, so this works. If `drawbraille-canvas-color` is ever wrapped in a `VarSpec`, the raw read would return a `VarSpec` object instead of a hex string, silently breaking all callers.

**Fix:** Route through `_default_of` (imported from `theme_manager`):

```python
# Current:
from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _CVARS
_DRAWBRAILLE_FALLBACK: str = _CVARS["drawbraille-canvas-color"]

# Replace with:
from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _CVARS, _default_of as _default_of_var
_DRAWBRAILLE_FALLBACK: str = _default_of_var(_CVARS["drawbraille-canvas-color"])
```

**Test:** `test_drawbraille_fallback_is_hex_string` — import `_DRAWBRAILLE_FALLBACK` from `_color_utils`; assert it is a `str` and matches `r'^#[0-9a-fA-F]{6}$'`.

---

### SKN2-6: Raise `_get_sine_table_cached` maxsize to 128

**File:** `hermes_cli/tui/animation.py`, the `@functools.lru_cache` decorator on `_get_sine_table_cached` (introduced by SKN2-1).

**Problem:** maxsize=64 limits the cache to 64 distinct clamped periods. Current usage spans ~8–12 distinct period values, but the headroom is small. Raising to 128 prevents evictions under expected load without meaningful memory cost (128 × ≤2048 floats × 8 bytes ≈ 2 MB worst-case).

**Dependency:** Must be applied to `_get_sine_table_cached`, which is introduced by SKN2-1. Implement after SKN2-1.

**Fix:** Change the `lru_cache` decorator on `_get_sine_table_cached` from `maxsize=64` to `maxsize=128`.

**Test:** `test_sine_table_cache_maxsize` — call `_get_sine_table_cached.__wrapped__` to verify the function exists; assert `_get_sine_table_cached.cache_info().maxsize == 128`.

---

### SKN2-7: Delete orphan `tool-header-max-gap` token

**Problem:** `tool-header-max-gap` was removed from use but the declaration remains in three places, creating drift that confuses future maintainers.

**Fix — three deletion sites:**

1. `hermes_cli/tui/theme_manager.py:406`: delete the entire `"tool-header-max-gap": VarSpec(...)` entry from `COMPONENT_VAR_DEFAULTS`.
2. `hermes_cli/tui/hermes.tcss:125`: delete the line `$tool-header-max-gap: 8;`.
3. All bundled skin DESIGN.md files that contain `tool-header-max-gap` under `x-hermes.component-vars:`: `hermes_cli/skins/slate/DESIGN.md`, `hermes_cli/skins/solarized-dark/DESIGN.md`, `hermes_cli/skins/tokyo-night/DESIGN.md`, `hermes_cli/skins/matrix/DESIGN.md`, `hermes_cli/skins/poseidon/DESIGN.md`, `hermes_cli/skins/catppuccin/DESIGN.md`, `hermes_cli/skins/charizard/DESIGN.md`, `hermes_cli/skins/sisyphus/DESIGN.md`, `hermes_cli/skins/mono/DESIGN.md`, `hermes_cli/skins/ares/DESIGN.md`, `hermes_cli/skins/hermes/DESIGN.md` — remove the `tool-header-max-gap` line from each.

After deleting, the existing `_check_drift` inverse pass (which already flags `$var:` declarations in hermes.tcss that have no Python default) will catch any re-introduction. No further change to `_check_drift` is needed.

**Test:** `test_tool_header_max_gap_deleted` — assert `"tool-header-max-gap"` is NOT in `COMPONENT_VAR_DEFAULTS`; assert `_check_drift()` returns no entries containing `"tool-header-max-gap"`.

---

### SKN2-8: Reset `_reveal_failure_count` on every non-raising `_tick` call

**File:** `hermes_cli/tui/character_pacer.py`, method `CharacterPacer._tick` (~line 115).

**Problem:** `_reveal_failure_count` is reset (to 0) only inside `if batch:` → `try: self._on_reveal(...)`. Ticks that return early (empty buffer at line 117, or `now < self._next_emit_at` at line 129) leave the failure counter unchanged. A transient spike of failures followed by a quiet period (no batches) keeps the counter non-zero, causing a premature stop on the next failure.

**Fix:** Add a `_reveal_failure_count = 0` reset at the very end of `_tick`, outside all guards, so it fires on every tick that completes without raising:

```python
def _tick(self) -> None:
    if not self._buf:
        self._stop_timer()
        self._reveal_failure_count = 0  # idle tick — clear accumulated count
        return
    if self._cps <= 0:
        self._stop_timer()
        return
    now = self._clock()
    if now < self._next_emit_at:
        self._reveal_failure_count = 0  # not-yet-due tick — clear accumulated count
        return
    # ... existing burst guard + batch emit unchanged ...
    # (on_reveal success path already resets at line 151)
```

Specifically: add `self._reveal_failure_count = 0` after the `if not self._buf: self._stop_timer(); return` block and after the `if now < self._next_emit_at: return` block. The existing reset inside the `if batch:` success path (line 151) is retained.

**Test:** `test_character_pacer_failure_count_reset_on_idle_tick` — construct a `CharacterPacer` with an `on_reveal` that raises once; call `_tick` to trigger one failure; then call `_tick` again with empty buffer (no batch); assert `_reveal_failure_count == 0`.

---

### SKN2-9: Read `bake_timeout_s` from `cfg` in `run_sdf_splash`

**File:** `hermes_cli/tui/sdf_splash.py`, function `run_sdf_splash` (~line 52).

**Problem:** The bake wait timeout is hardcoded as `bake_done.wait(timeout=10.0)`. The `cfg` object already carries a `sdf_bake_timeout_s` field (as seen in `drawbraille_overlay.py:131` and `anim_orchestrator.py:190`), but `run_sdf_splash` ignores it.

**Fix:** In `run_sdf_splash`, read the timeout from `cfg` before using it:

```python
# Replace:
if not bake_done.wait(timeout=10.0):

# With:
_bake_timeout = float(getattr(cfg, "sdf_bake_timeout_s", 10.0))
if not bake_done.wait(timeout=_bake_timeout):
```

**Test:** `test_run_sdf_splash_reads_bake_timeout` — patch `hermes_cli.tui.sdf_splash.SDFBaker` with a mock whose `bake` method blocks forever (e.g. `time.sleep(1000)`); construct a minimal cfg stub with `sdf_bake_timeout_s=0.001`; call `run_sdf_splash(cfg)` in a thread or with a wall-clock guard; assert the function returns within ~500ms (i.e., the configured 0.001 s timeout fires, not the 10.0 s default, and the warning log "baker.bake timed out" is emitted).

---

### SKN2-10: Document `accent-dim` → `primary-darken-3` mapping in `_SEMANTIC_MAP`

**File:** `hermes_cli/tui/skin_loader.py:46`.

**Problem:** The current mapping `"accent-dim": ("primary-darken-3",)` fans `accent-dim` to only one CSS var. Skin authors who expect `accent-dim` to also drive `*-dim` sibling tokens (e.g. `primary-darken-2`) are silently disappointed. There is no documented intent, so it is unclear whether the narrow mapping is intentional or an oversight.

**Fix (document-only):** Add a comment in `skin_loader.py` above the `"accent-dim"` line making the intent explicit:

```python
# accent-dim intentionally fans to primary-darken-3 only.
# To drive additional *-dim tokens, set them explicitly in the skin's `vars:` block.
"accent-dim": ("primary-darken-3",),
```

No code change to `_SEMANTIC_MAP` entries. If skin authors need broader fan-out, they use `vars:` overrides.

**Test:** `test_accent_dim_fans_to_primary_darken_3_only` — write a temporary YAML file containing `accent-dim: "#123456"`; call `load_skin_full(path)`; assert the returned css_vars contains `"primary-darken-3": "#123456"` and does NOT contain any other `primary-darken-*` key with value `"#123456"`.

---

### SKN2-11: Drop duplicate `$drawbraille-fg` declaration from `hermes.tcss`

**File:** `hermes_cli/tui/hermes.tcss:98`.

**Problem:** `$drawbraille-fg: #00d7ff;` is declared in hermes.tcss, but `COMPONENT_VAR_DEFAULTS` in `theme_manager.py` is the canonical single source for component var defaults (per the SKIN-3 convention). The TCSS literal is a duplicate that can silently diverge.

**Fix:** Delete the line `$drawbraille-fg: #00d7ff;` from `hermes.tcss:98`. The value is injected at runtime via `get_css_variables()` from `COMPONENT_VAR_DEFAULTS`.

After deletion, the `_check_drift()` forward pass (Python→TCSS) will flag the absence of the TCSS declaration for `drawbraille-fg` — UNLESS `drawbraille-fg` is added to `_PYTHON_ONLY_COMPONENT_VARS` in `build_skin_vars.py`. Add `"drawbraille-fg"` to `_PYTHON_ONLY_COMPONENT_VARS` (line ~566) to declare that it is consumed from Python only.

**Test:** `test_drawbraille_fg_not_in_tcss` — read `hermes.tcss` as text; assert `"$drawbraille-fg"` does not appear as a `$var:` declaration; call `_check_drift()`; assert no drift entry mentions `drawbraille-fg`.

---

### SKN2-12: Validate skin payload in `load_dict`

**File:** `hermes_cli/tui/theme_manager.py`, function `load_dict` (~line 594).

**Problem:** `load_dict` bypasses `validate_skin_payload`. A caller that passes a dict with mis-typed component var values (e.g. a float where a hex string is expected) enters `_component_vars` silently.

**Fix:** Add a validation call in `load_dict` after both `d` (CSS vars) and `raw_component` have been extracted but BEFORE assigning to `self._css_vars` / `self._component_vars`, so validation errors abort before mutating state:

```python
def load_dict(self, skin_vars: "dict[str, Any]") -> None:
    d = dict(skin_vars)
    raw_component = d.pop("component_vars", {})
    # Validate before mutating state; pass warn_missing=False (dict loads are partial)
    validate_skin_payload(
        {"component_vars": raw_component, "vars": d},
        source="<dict>",
        warn_missing=False,
    )
    self._css_vars = {str(k): str(v) for k, v in d.items()}
    updated = _defaults_as_strs()
    if isinstance(raw_component, dict):
        updated.update({str(k): str(v) for k, v in raw_component.items()})
    self._component_vars = updated
    self._swap_source(None)
```

**Test:** `test_load_dict_validates_component_vars` — call `load_dict({"component_vars": {"accent": 99}})` (integer instead of hex string); assert `SkinValidationError` is raised and `_css_vars` / `_component_vars` are unchanged from before the call.

---

## SKN2-13 — SKN2-21 [LOW]

### SKN2-13: Align `ANIMATION_LABELS` with `ENGINES`

**Files:** `hermes_cli/tui/anim_engines/__init__.py` (lines ~101 and ~136).

**Problem:** `ANIMATION_LABELS["sdf_morph"]` exists (line 148) but `ENGINES` does not contain `"sdf_morph"` — `sdf_morph` is handled via a special branch in `anim_orchestrator`. Users browsing the label dict see a key that cannot be looked up in `ENGINES`.

**Fix:** Filter `ANIMATION_LABELS` through `ENGINES.keys()` at definition time:

```python
ANIMATION_LABELS: dict[str, str] = {
    k: v for k, v in _RAW_ANIMATION_LABELS.items() if k in ENGINES
}
```

Where `_RAW_ANIMATION_LABELS` is the existing full dict renamed to keep all labels available for documentation. Alternatively, add a sentinel entry `"sdf_morph": None` to `ENGINES` with a note that instantiation is handled specially.

Pick **option A (filter)**: rename the current dict to `_RAW_ANIMATION_LABELS`, define `ANIMATION_LABELS` as the filtered view. `anim_orchestrator` already special-cases `sdf_morph` and does not depend on `ANIMATION_LABELS` for instantiation.

**Test:** `test_animation_labels_subset_of_engines` — assert `set(ANIMATION_LABELS.keys()).issubset(set(ENGINES.keys()))`.

---

### SKN2-14: Use `set_ambient_engine` in `get_carousel_engine` ambient branch

**File:** `hermes_cli/tui/anim_orchestrator.py`, method `get_carousel_engine` (~line 248).

**Problem:** The ambient guard in `get_carousel_engine` manually constructs the engine and sets `_current_engine_instance` and `_carousel_key` directly, bypassing `set_ambient_engine`. If `set_ambient_engine` ever gains additional logic (logging, reset hooks), the ambient branch silently skips it.

**Fix:** Replace the manual engine construction in the ambient guard:

```python
# Current (lines ~248-253):
if self._current_engine_instance is None:
    ambient_key = (cfg.ambient_engine if cfg else "perlin_flow") or "perlin_flow"
    if ambient_key not in _ENGINES:
        ambient_key = "perlin_flow"
    self._current_engine_instance = _ENGINES[ambient_key]()
    self._carousel_key = ambient_key
return self._current_engine_instance

# Replace with:
if self._current_engine_instance is None:
    ambient_key = (cfg.ambient_engine if cfg else "perlin_flow") or "perlin_flow"
    if ambient_key not in _ENGINES:
        ambient_key = "perlin_flow"
    self.set_ambient_engine(ambient_key)
return self._current_engine_instance
```

**Test:** `test_carousel_engine_ambient_calls_set_ambient` — construct `AnimOrchestrator(overlay=MagicMock())`; patch `set_ambient_engine` on the instance; set `_orchestrator._visibility_state = "ambient"` via `_overlay._visibility_state = "ambient"` (or directly set on the orchestrator's overlay mock); set `_current_engine_instance = None`; call `get_carousel_engine(cfg)`; assert `set_ambient_engine` was called once with the expected ambient engine key.

---

### SKN2-15: Document cell-width assumption in `BrailleCanvas.frame`

**File:** `hermes_cli/tui/braille_canvas.py`, method `BrailleCanvas.frame` (~line 35).

**Problem:** `BrailleCanvas.frame()` builds output strings from Braille Unicode characters (U+2800–U+28FF) and spaces (U+0020), silently assuming each is exactly 1 terminal cell wide. If a terminal renders any Braille character as 2-wide, output is misaligned.

**Fix (doc-only):** Add a docstring comment to `BrailleCanvas.frame`:

```python
def frame(self) -> str:
    """Return the canvas as a newline-separated string of Braille characters.

    Assumption: every Braille block character (U+2800–U+28FF) and space
    (U+0020) occupies exactly 1 terminal cell. This holds for all major
    terminals on Linux/macOS/Windows Terminal. East-Asian-width overrides
    and unusual wcwidth tables are not supported.
    """
```

**Test:** `test_braille_canvas_frame_is_str` — construct a small `BrailleCanvas`, call `frame()`, assert result is `str` and contains only ASCII/Braille-range characters (no wide-char surrogates).

---

### SKN2-16: Write `_source_mtime_ns` after successful payload application

**File:** `hermes_cli/tui/theme_manager.py`, method `_is_changed` (~line 720).

**Problem:** `_is_changed` writes `self._source_mtime_ns = stat.st_mtime_ns` (line 727) BEFORE calling `_load_path`. If `_load_path` raises, the mtime is already stored — the next poll sees an unchanged mtime and skips the reload, silently ignoring a corrupt skin file until its mtime changes again.

**Fix:** In `_is_changed`, move the mtime write to AFTER a successful `_load_path` call:

```python
# Current (~lines 724-736):
if stat.st_mtime_ns == self._source_mtime_ns:
    return False
self._source_mtime_ns = stat.st_mtime_ns   # ← written before load
try:
    self._load_path(self._source_path)
    ...
    return True
except Exception:
    _log.warning("[THEME] hot-reload failed", exc_info=True)
    return False

# Replace with:
if stat.st_mtime_ns == self._source_mtime_ns:
    return False
try:
    self._load_path(self._source_path)
    self._source_mtime_ns = stat.st_mtime_ns   # ← written only on success
    log(f"[THEME] hot-reload triggered: {self._source_path}")
    self.apply()
    from hermes_cli.tui import animation as _animation
    _animation._rgb_cached.cache_clear()
    return True
except Exception:
    _log.warning("[THEME] hot-reload failed", exc_info=True)
    return False
```

**Test:** `test_is_changed_mtime_not_stored_on_load_failure` — set up a `ThemeManager` with `_source_mtime_ns=0`; make `_load_path` raise; call `_is_changed(path_with_new_mtime)`; assert `_source_mtime_ns` is still `0` (not updated).

---

### SKN2-17: Consolidate duplicate `_HEX_RE` definitions

**Files:** `hermes_cli/tui/skin_loader.py:24` and `hermes_cli/tui/theme_manager.py:139`.

**Problem:** Two independent `_HEX_RE` regexes exist:
- `skin_loader._HEX_RE`: `r"^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3,5})?$"` (matches 4, 7, 8, 9 chars)
- `theme_manager._HEX_RE`: `r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$"` (matches 7, 9 chars only)

They serve different purposes (warn-if-not-hex vs strict validation). The import direction MUST be `theme_manager` importing from `skin_loader` — not the other way around — because `theme_manager` already imports from `skin_loader` (`from hermes_cli.tui.skin_loader import SkinError, load_skin_full` at line 93), making `skin_loader` a leaf module with no project-level imports. Importing `theme_manager` from within `skin_loader` would create a circular import.

**Fix:** Move the canonical `_HEX_RE` to `skin_loader.py` and replace `theme_manager`'s local definition with an import. Use the stricter `theme_manager` pattern (7/9 chars) as the canonical one, since it drives validation:

1. In `skin_loader.py:24`, replace:
   ```python
   _HEX_RE = re.compile(r"^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3,5})?$")
   ```
   with:
   ```python
   _HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
   ```

2. In `theme_manager.py:139`, replace:
   ```python
   _HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
   ```
   with:
   ```python
   from hermes_cli.tui.skin_loader import _HEX_RE  # single definition; skin_loader is the leaf module
   ```

This is a slight behaviour change in `skin_loader._warn_if_not_hex`: 3-char `#rgb` shorthand will now trigger a warning. This is correct — 3-char shorthand is not supported elsewhere in the pipeline and should be flagged.

**Test:** `test_skin_loader_hex_re_same_as_theme_manager` — `from hermes_cli.tui import skin_loader, theme_manager`; assert `skin_loader._HEX_RE is theme_manager._HEX_RE`.

---

### SKN2-18: Log swallowed `_apply_overrides` exception

**File:** `hermes_cli/tui/theme_manager.py`, the `except Exception:` block at ~line 536 (inside the `load()` method's overrides-apply path).

**Problem:** The current code at ~line 536:
```python
except Exception:  # il-ex-1-exempt: skin_overrides apply failed — partial overrides discarded
    pass
```
silently swallows failures in `_apply_overrides`. The exemption comment is incorrect: the project rule requires that swallowed exceptions are either logged or have an explicit rationale; this failure is recoverable but observable.

**Fix:** Replace the silent swallow with a debug log:

```python
except Exception:
    _log.debug(
        "[THEME] skin_overrides apply failed — overrides discarded",
        exc_info=True,
    )
```

Remove the `il-ex-1-exempt` tag from this block since the exception is now logged.

**Test:** `test_apply_overrides_failure_logged` — patch `_apply_overrides` to raise `ValueError("test")`; call `load([valid_skin_path])`; assert `_log.debug` was called with `exc_info=True` and the message contains `"skin_overrides apply failed"`.

---

### SKN2-19: Add TCSS `var()` reference typo scan to `_check_drift`

**File:** `hermes_cli/tui/build_skin_vars.py`, function `_check_drift` (~line 654).

**Problem:** The existing inverse pass (lines 688-694) checks that every `$var: value;` *declaration* in hermes.tcss has a corresponding Python default. It does NOT check `var(--name)` or `$name` *usage* tokens inside property values (e.g. `color: $some-typo-var;`). A typo in a property-value reference silently falls back to the Textual default — no drift is reported.

**Fix:** Add a fifth scan step to `_check_drift` after the existing four steps:

```python
# --- TCSS var-usage typo scan (SKN2-19) ---
drifts.extend(_scan_tcss_var_usage_typos())
```

Implement `_scan_tcss_var_usage_typos()` in `build_skin_vars.py`:

```python
_VAR_USAGE_RE = re.compile(r"\$([a-z][a-z0-9-]*)")

def _scan_tcss_var_usage_typos(path: Path = TCSS_PATH) -> list[str]:
    """Flag $var usages in property values that don't resolve to a known var name.

    Scans all non-declaration lines in hermes.tcss for $name tokens used as
    property values. Each must appear in python_keys ∪ TEXTUAL_BUILTIN_VARS ∪
    _INVERSE_ALLOWLIST or be a var *declaration* (handled by the inverse pass).
    """
    from hermes_cli.tui.theme_manager import COMPONENT_VAR_DEFAULTS as _defaults
    known = set(_defaults.keys()) | TEXTUAL_BUILTIN_VARS | _INVERSE_ALLOWLIST
    decl_re = re.compile(r"^\s*\$[a-z][a-z0-9-]*\s*:")
    drifts = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if decl_re.match(line):
            continue  # skip declaration lines — covered by forward/inverse passes
        for name in _VAR_USAGE_RE.findall(line):
            if name not in known:
                drifts.append(
                    f"DRIFT: hermes.tcss:{line_no}: ${{name}} used in property value "
                    f"but not defined in COMPONENT_VAR_DEFAULTS or builtins"
                )
    return drifts
```

**Test:** `test_check_drift_catches_tcss_var_usage_typo` — write a temporary TCSS file containing `color: $nonexistent-var-zzz;`; patch `TCSS_PATH` to point to it; call `_scan_tcss_var_usage_typos()`; assert the returned list contains an entry mentioning `nonexistent-var-zzz`.

---

### SKN2-20: Short-circuit `CrossfadeEngine.next_frame` at extreme progress

**File:** `hermes_cli/tui/anim_engines/_composite.py`, method `CrossfadeEngine.next_frame` (~line 40).

**Problem:** When `progress` is very close to 0 (first tick), both engines are rendered but the result is almost entirely engine_A. When `progress >= 1.0` the function already short-circuits to engine_B (line 41). The symmetric short-circuit for the `progress < ε` case is missing — engine_B is always rendered even when its contribution is below the perceptible threshold.

**Fix:** Add an `ε = 1e-3` short-circuit at the top of `next_frame`:

```python
_CROSSFADE_EPSILON: float = 1e-3  # below this progress, skip engine_B entirely

def next_frame(self, params: AnimParams) -> str:
    if self.progress >= 1.0:
        return self.engine_b.next_frame(params)
    if self.progress < self._CROSSFADE_EPSILON:
        self.progress = min(1.0, self.progress + self.speed)
        return self.engine_a.next_frame(params)
    fa = self.engine_a.next_frame(params)
    fb = self.engine_b.next_frame(params)
    self.progress = min(1.0, self.progress + self.speed)
    heat = min(1.0, 2.0 * self.progress - 1.0 + self._HEAT_EPSILON)
    return _layer_frames(fa, fb, "dissolve", heat=heat)
```

**State-drift contract:** `progress` is advanced on every call regardless of which branch executes, so the crossfade timeline is unaffected by the skip.

**Test:** `test_crossfade_skips_engine_b_at_low_progress` — construct `CrossfadeEngine(engine_a, engine_b, speed=0.0)` (frozen progress=0); call `next_frame(params)`; assert `engine_b.next_frame` was never called (use a mock).

---

### SKN2-21: Expire `*.json` entries in `gc_banner_data_cache`

**File:** `hermes_cli/tui/_banner_data_cache.py`, function `gc_banner_data_cache` (~line 142).

**Problem:** The current GC only cleans orphaned `*.tmp` files. Valid `*.json` cache entries that are past TTL (`_DEFAULT_TTL = 86400 s`) are never deleted; they accumulate across sessions.

The cache JSON files already contain a `_ts` unix-epoch timestamp (written at line 130 and read at line 103). `_DEFAULT_TTL` (line 29) is 86400 s.

**Fix:** Add a `*.json` expiry walk to `gc_banner_data_cache` after the existing `*.tmp` pass:

```python
def gc_banner_data_cache() -> None:
    """Delete .tmp orphans and expired .json entries older than TTL."""
    try:
        cutoff = time.time() - _DEFAULT_TTL
        # Existing *.tmp cleanup:
        for p in banner_data_cache_dir().glob("*.tmp"):
            try:
                if p.stat().st_mtime < cutoff:
                    p.unlink(missing_ok=True)
            except Exception:
                _log.debug("gc_banner_data_cache: failed to remove %s", p, exc_info=True)
        # New *.json expiry pass:
        for p in banner_data_cache_dir().glob("*.json"):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if time.time() - data.get("_ts", 0) > _DEFAULT_TTL:
                    p.unlink(missing_ok=True)
            except Exception:
                _log.debug("gc_banner_data_cache: failed to process %s", p, exc_info=True)
    except Exception:
        _log.debug("gc_banner_data_cache failed", exc_info=True)
```

**Test:** `test_gc_banner_data_cache_expires_json` — write a `*.json` file with `{"_ts": time.time() - 200000}` (past TTL) and one with `{"_ts": time.time()}` (fresh); call `gc_banner_data_cache()`; assert the expired file is gone and the fresh file remains.

---

## Implementation order

Phase 1 (HIGH — implement in order due to rename dependency):
1. SKN2-1 (introduces `_get_sine_table_cached`)
2. SKN2-2 (references `_get_sine_table_cached` from SKN2-1)
3. SKN2-3

Phase 2 (MED correctness):
4. SKN2-4, SKN2-9, SKN2-12, SKN2-8

Phase 3 (MED hygiene — SKN2-6 depends on SKN2-1 for the rename):
5. SKN2-6 (apply after SKN2-1; decorator is on `_get_sine_table_cached`)
6. SKN2-5, SKN2-7, SKN2-10, SKN2-11

Phase 4 (LOW):
7. SKN2-17 before any other LOW that references `_HEX_RE` (the import in `theme_manager.py` must already exist when testing)
8. SKN2-13..16, SKN2-18..21 (independent; any order within phase)
