# TAUD-11 — SDF + Cache Thread Safety / Recovery Spec

**Status:** APPROVED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** ANIM-1, ANIM-2, ANIM-3, ANIM-4
**Test file:** `tests/tui/test_sdf_cache_thread_safety.py`
**Estimated tests:** 10

---

## Summary

Four issues in the animation/cache layer:
1. `_noise_cache` in `sdf_morph.py` mutated cross-thread without lock → `RuntimeError: dictionary changed size during iteration` in 3.12+.
2. `_sdf_permanently_failed` sticky for entire process lifetime; user-installable remediations (skin reload, font install) don't recover.
3. `HERMES_NO_CACHE` has opposite truthy semantics across `_banner_data_cache` / `_banner_geo_cache` / `_tte_cache`.
4. `_refresh_started` flag never cleared; mid-session cache wipes don't trigger reload.

---

## ANIM-1 — `_noise_cache` thread-safe LRU

### Fix

In `hermes_cli/tui/sdf_morph.py`:

1. Add `import functools` at the top.
2. Delete the module-level `_noise_cache: dict[tuple, np.ndarray] = {}` dict (currently at line 165).
3. Replace the `_noise_grid(w, h, t)` function (lines 167–186) with an `lru_cache`-decorated version. The existing function accepts `(w, h, t: float)` and quantizes `t` to produce a cache key; the replacement pins the quantized `t_q` as the `seed` parameter so the decorator handles identity:

```python
@functools.lru_cache(maxsize=200)
def _noise_grid(w: int, h: int, t_q: float) -> np.ndarray:
    """Spatially coherent noise for dissolve effect. Thread-safe via lru_cache."""
    xs = np.linspace(0, 1, w, dtype=np.float32)
    ys = np.linspace(0, 1, h, dtype=np.float32)
    xx, yy = np.meshgrid(xs, ys)
    n = np.sin(xx * 6.28 * 2 + t_q * 2.1) * np.cos(yy * 6.28 * 3 + t_q * 1.7)
    n += np.sin(xx * 6.28 * 5 + t_q * 3.3) * np.cos(yy * 6.28 * 4 + t_q * 2.9) * 0.5
    n += np.sin(xx * 6.28 * 9 + t_q * 5.1) * np.cos(yy * 6.28 * 7 + t_q * 4.3) * 0.25
    n /= 1.75
    return n
```

4. Update the single call site in `_apply_render_mode` (currently `_noise_grid(sdf.shape[1], sdf.shape[0], t)`) to quantize `t` before passing:

```python
t_q = round(t * 50) / 50.0
noise = _noise_grid(sdf.shape[1], sdf.shape[0], t_q)
```

Note: `lru_cache` returns the same array object on cache hits. Callers must **not** mutate the returned array in-place. The existing call site in `_apply_render_mode` only reads `noise` via comparison (`sdf < (noise * dissolve_spread)`) — no in-place mutation occurs, so this is safe.

### Tests (3)

- `test_noise_grid_thread_safe_under_concurrent_access` — spawn 4 threads each calling `_noise_grid(50, 14, 0.02)` 100×; assert no exception raised; assert each result is a `np.ndarray` of shape `(14, 50)`, dtype `float32`, with all values in `[-1.0, 1.0]`.
- `test_noise_grid_lru_eviction` — call with 250 distinct `t_q` values (step 0.02) at fixed `w=50, h=14`; assert `_noise_grid.cache_info().currsize <= 200`.
- `test_noise_grid_returns_same_array_on_repeated_call` — call `_noise_grid(50, 14, 0.5)` twice; assert both calls return `is`-identical object (cache hit).

---

## ANIM-2 — Recoverable SDF failure flag

### Fix

**Step 1 — `AnimOrchestrator.__init__` (`anim_orchestrator.py` line 64)**

Add `_sdf_failure_reason` alongside the existing `_sdf_permanently_failed` field:

```python
self._sdf_permanently_failed: bool = False
self._sdf_failure_reason: str | None = None
```

**Step 2 — new method on `AnimOrchestrator`**

```python
def reset_sdf_failure(self) -> None:
    """Allow SDF re-attempt after user-visible remediation (skin reload, font install)."""
    self._sdf_permanently_failed = False
    self._sdf_failure_reason = None
```

**Step 3 — wire into skin reload**

In `hermes_cli/tui/services/theme.py`, `ThemeService._do_refresh_runtime_skin_consumers` (line 69): after the existing skin-consumer refresh logic, call `reset_sdf_failure` on the overlay's orchestrator:

```python
# At the end of _do_refresh_runtime_skin_consumers:
try:
    from textual.css.query import NoMatches
    overlay = self._app.query_one("DrawbrailleOverlay")
    overlay._orchestrator.reset_sdf_failure()
except NoMatches:
    pass  # overlay not mounted — expected at startup
```

Use `except NoMatches` (not bare `except Exception`) so unexpected errors (e.g., `AttributeError` on `._orchestrator`) are not silently swallowed.

**Step 4 — no wire-up in `tte_runner.py`**

`tte_runner.py` has no font-config refresh hook and is not a caller of `AnimOrchestrator`. No change needed there; only the skin-reload path (step 3) is wired.

### Tests (2)

- `test_reset_sdf_failure_clears_flag` — construct `AnimOrchestrator` with a mock overlay; set `_sdf_permanently_failed = True` and `_sdf_failure_reason = "timeout"`; call `reset_sdf_failure()`; assert `_sdf_permanently_failed is False` and `_sdf_failure_reason is None`.
- `test_skin_reload_resets_sdf_failure` — construct `AnimOrchestrator` with a mock overlay (mock must have a `run_worker` attribute to satisfy `SDFMorphEngine.on_mount`); set `_sdf_permanently_failed = True`; call `reset_sdf_failure()`; call `get_sdf_engine(params, cfg, "#00ff66", None)` with `_sdf_engine = None` (no prior engine); assert it does **not** return the fallback engine (i.e., `_sdf_permanently_failed` was False when the call entered, so a new `SDFMorphEngine` is instantiated and returned instead of `_ENGINES[fallback]()`). Verify by asserting `type(result).__name__ == "SDFMorphEngine"`.

---

## ANIM-3 — Unified `HERMES_NO_CACHE` semantics

### Problem details

`_banner_data_cache.py` (line 35) and `_banner_geo_cache.py` (line 17) both implement `is_cache_disabled()` using `not in ("", "0")`, which treats `"false"`, `"no"`, `"off"` as truthy (cache disabled) — the opposite of what a user would expect. `_tte_cache.py` already uses the correct positive-match approach (`_NO_CACHE_VALUES = frozenset({"1","true","yes","on"})`) but via a *different* env var (`HERMES_TTE_NO_CACHE`), not `HERMES_NO_CACHE`.

The fix unifies `_banner_data_cache` and `_banner_geo_cache` to use positive-match semantics. `_tte_cache.py` is **not** changed to use `HERMES_NO_CACHE` — it keeps its own `HERMES_TTE_NO_CACHE` env var; only its internal logic is extracted into the shared helper.

### Fix

**Step 1 — create `hermes_cli/tui/_env.py` (new file)**

This file does not exist yet. Create it at `hermes_cli/tui/_env.py`:

```python
"""Shared environment-variable helpers for the TUI layer."""
from __future__ import annotations
import os

_TRUTHY = frozenset({"1", "true", "yes", "on"})


def is_truthy_env(name: str, default: bool = False) -> bool:
    """Return True when env var *name* is set to a truthy value (1/true/yes/on, case-insensitive)."""
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in _TRUTHY
```

**Step 2 — update `_banner_data_cache.py`**

Add `from hermes_cli.tui._env import is_truthy_env` to the module-level imports (alongside the existing `import os`). Then replace the existing `is_cache_disabled` function body (lines 34–35):

```python
# Old body:
    return os.environ.get("HERMES_NO_CACHE", "") not in ("", "0")

# New body:
    return is_truthy_env("HERMES_NO_CACHE")
```

**Step 3 — update `_banner_geo_cache.py`**

Add `from hermes_cli.tui._env import is_truthy_env` to the module-level imports. Then replace the existing `is_cache_disabled` function body (lines 15–17):

```python
# Old body:
    return os.environ.get("HERMES_NO_CACHE", "") not in ("", "0")

# New body:
    return is_truthy_env("HERMES_NO_CACHE")
```

**Step 4 — update `_tte_cache.py`** (logic only, env var unchanged)

Add `from hermes_cli.tui._env import is_truthy_env` to the module-level imports. Then replace the `_no_cache()` function body (lines 35–37):

```python
# Old body:
    return os.environ.get("HERMES_TTE_NO_CACHE", "").strip().lower() in _NO_CACHE_VALUES

# New body:
    return is_truthy_env("HERMES_TTE_NO_CACHE")
```

Delete the `_NO_CACHE_VALUES: frozenset = frozenset(("1", "true", "yes", "on"))` module-level constant (line 29) from `_tte_cache.py` — it is no longer needed.

### Tests (3)

- `test_truthy_env_returns_true_for_truthy_values` — for each of `"1"`, `"true"`, `"yes"`, `"on"`, `"TRUE"`, `"ON"` set as `os.environ["HERMES_NO_CACHE"]`; call `is_truthy_env("HERMES_NO_CACHE")`; assert return value is `True`.
- `test_truthy_env_returns_false_for_falsy_values` — for each of `""`, `"0"`, `"false"`, `"no"`, `"off"` set as `os.environ["HERMES_NO_CACHE"]` (or unset); call `is_truthy_env("HERMES_NO_CACHE")`; assert return value is `False`. (This specifically guards against the old `not in ("", "0")` bug where `"false"` returned `True`.)
- `test_three_cache_modules_agree_on_truthy_env` — set `HERMES_NO_CACHE=true`; import `is_cache_disabled` from `_banner_data_cache` and `_banner_geo_cache`; assert both return `True`. Set `HERMES_NO_CACHE=false`; assert both return `False`. (Verifies the old discrepancy is gone.)

---

## ANIM-4 — `_refresh_started` clearable

### Fix

**File: `hermes_cli/tui/_banner_data_cache.py`**

`_refresh_started` is a module-level `threading.Event` (line 31). Add a new public function after `schedule_refresh`:

```python
def reset_refresh_flag() -> None:
    """Allow schedule_refresh to re-fire after a manual cache wipe.

    Clears the _refresh_started Event so the next call to schedule_refresh
    will spawn a new daemon thread.
    """
    _refresh_started.clear()
```

Do **not** use `global _refresh_started = False` — that would shadow the module-level `threading.Event` with a bool, breaking the `_refresh_started.is_set()` / `.set()` calls elsewhere.

**Wire-up:** There is no existing cache-wipe path in `services/` or CLI. Expose `reset_refresh_flag` as a public API for future callers (e.g., a `--clear-cache` CLI flag or an admin panel action). No wire-up is required for this spec — callers can import and call it directly.

### Tests (2)

- `test_reset_refresh_flag_allows_re_schedule` — unset `HERMES_NO_CACHE` (monkeypatch); patch `threading.Thread` to record calls; call `schedule_refresh()` once (thread starts, `_refresh_started` set); call `reset_refresh_flag()`; call `schedule_refresh()` again; assert `threading.Thread` was called exactly twice (second call was not a no-op).
- `test_refresh_flag_idempotent_without_reset` — unset `HERMES_NO_CACHE`; patch `threading.Thread`; call `schedule_refresh()` twice without calling `reset_refresh_flag()`; assert `threading.Thread` was called exactly once (second call was silently skipped because `_refresh_started.is_set()` was True).

---

## Implementation order

1. **ANIM-1** — single decorator swap in `sdf_morph.py`; no cross-module dependency.
2. **ANIM-3 step 1** — create `_env.py`; must exist before steps 2–4.
3. **ANIM-3 steps 2–4** — update `_banner_data_cache.py`, `_banner_geo_cache.py`, `_tte_cache.py` (import `_env.py` from step 2).
4. **ANIM-4** — add `reset_refresh_flag` to `_banner_data_cache.py` (touches same file as ANIM-3 step 2; do after).
5. **ANIM-2 steps 1–2** — add `_sdf_failure_reason` to `__init__` and `reset_sdf_failure` method on `AnimOrchestrator`.
6. **ANIM-2 step 3** — wire `reset_sdf_failure` into `ThemeService._do_refresh_runtime_skin_consumers` (no dependency on prior steps; ordered last for safety).
