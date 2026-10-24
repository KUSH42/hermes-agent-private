# TUI — TTE Startup Frame Disk Cache

**Status:** IMPLEMENTED
**Date:** 2026-05-02
**Branch base:** `feat/textual-migration`
**Addresses:** startup animation smoothness; repeat-startup cold-start latency
**Test file:** `tests/tui/test_tte_cache.py`
**Estimated tests:** 43

---

## Summary

The TTE startup animation re-generates every frame from scratch on every launch.
`iter_frames()` is a CPU-bound Python loop that typically takes 1–3 s before the
first frame appears (the current `_PREFETCH_FRAMES=15` threshold hides most of it
but still adds latency on slow machines or with complex effects).

This spec adds a **persistent disk frame cache** in
`hermes_cli/tui/_tte_cache.py`.  Raw ANSI frame strings produced by
`iter_frames()` are serialized as gzip+pickle after the first run.  On all
subsequent starts, the cache is loaded in <50 ms and Phase 1+1.5
(splice-or-`Text.from_ansi` → `_wrap_and_format` → `_CachedStripsVisual`) runs
inline — no producer thread, no wait.

The cache key is a SHA-1 of every input that affects the rendered frames:
`effect_name`, sanitized hero text, terminal render width, the three
skin banner colours, effect `params`, the installed TTE library version, and an
internal format version.  Any change to any of those inputs is an automatic cache
miss — no explicit eviction callbacks needed.  A lazy GC trims files older than
7 days and caps the directory at 10 files.

Setting `HERMES_TTE_NO_CACHE` to `1`, `true`, `yes`, or `on` (case-insensitive)
disables both loading and saving (useful in CI and for debugging without modifying
YAML config).  `HERMES_TTE_NO_CACHE=0` or any other value leaves the cache
enabled.

GC runs only on cache-miss write-backs (inside `_write_and_gc`).  A user with a
stable config who never has a cache miss will not have old files cleaned until the
next cache miss.

---

## TFC-1 — `_tte_cache.py` module: key, load, save, GC

### Problem

No cache module exists.  The cache logic is self-contained enough to deserve its
own file for testability and to keep the already-large `cli.py` manageable.

### Fix

Create `hermes_cli/tui/_tte_cache.py`.  Module-level imports:

```python
from __future__ import annotations

import gzip
import hashlib
import json
import logging
import os
import pickle
import time
from pathlib import Path

_log = logging.getLogger(__name__)
```

Module-level names:

```
# Internal constants and helpers (not imported by cli.py):
_TTE_CACHE_FORMAT_VER: int = 1   # bump to nuke all caches at next release
_GC_MAX_AGE_S: int = 7 * 86400  # 7 days
_GC_MAX_FILES: int = 10
_NO_CACHE_VALUES: frozenset = frozenset(("1", "true", "yes", "on"))
def _no_cache() -> bool             # reads HERMES_TTE_NO_CACHE env var
def _tte_version() -> str           # patchable in tests

# Callable API (imported by cli.py Step A):
def tte_cache_dir() -> Path
def tte_cache_key(effect_name, plain_hero, render_width, skin_colors, params) -> str
def load_tte_frames(key: str) -> list[str] | None
def save_tte_frames(key: str, frames: list[str]) -> None   # non-fatal
def gc_tte_cache() -> None                                  # non-fatal, call in thread
```

**`_no_cache()` — env var gate**

```python
def _no_cache() -> bool:
    # _NO_CACHE_VALUES declared at module level (see Module-level names above)
    return os.environ.get("HERMES_TTE_NO_CACHE", "").strip().lower() in _NO_CACHE_VALUES
```

Called at the top of `load_tte_frames` and `save_tte_frames`.  Only the values
`1`, `true`, `yes`, `on` (case-insensitive) disable the cache; `0`, `false`,
or any other string leaves it enabled.

**`tte_cache_dir()`**

```python
def tte_cache_dir() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME", "")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    d = base / "hermes" / "tte"
    d.mkdir(parents=True, exist_ok=True)
    return d
```

Respects `XDG_CACHE_HOME`.  Creates the directory on first call (side effect of
both `load_tte_frames` and `save_tte_frames`).

**`_tte_version()`** — module-level function, not nested, so it can be
monkeypatched in tests:

```python
def _tte_version() -> str:
    try:
        import terminaltexteffects as _m
        # "unknown" is a stable sentinel: a package without __version__ produces
        # the same key on every restart, so caches remain valid across sessions
        # as long as the package is not upgraded (which would change __version__).
        return str(getattr(_m, "__version__", "unknown"))
    except ImportError:
        return "missing"
```

**`tte_cache_key()`**

`effect_name` is normalised with `.strip().lower()` so that config values like
`"Beams"` and `"beams"` resolve to the same key.  `tte_runner.py`'s
`resolve_effect()` independently normalises the name before loading the effect,
so the cache key normalisation has no impact on which frames are generated.

Skin colour strings are normalised to uppercase hex so that `"#ffd700"` and
`"#FFD700"` hash identically.

```python
def tte_cache_key(
    effect_name: str,
    plain_hero: str,   # sanitized by _sanitize_startup_hero_text at line ~4778:
                       # replaces U+2800 braille blanks with spaces and placeholder
                       # marker with '?'. ANSI escapes are NOT stripped; hero text
                       # from config/skin contains no ANSI, so this is safe.
                       # hashed verbatim — different byte strings → different keys
    render_width: int,
    skin_colors: tuple[str, str, str],   # (banner_title, banner_accent, banner_dim)
    params: dict[str, object],
) -> str:
    try:
        params_str = json.dumps(params, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"tte_cache_key: params not JSON-serializable: {exc}") from exc
    tte_ver = _tte_version()
    normed_colors = (
        skin_colors[0].upper(),
        skin_colors[1].upper(),
        skin_colors[2].upper(),
    )
    blob = "\x00".join([
        str(_TTE_CACHE_FORMAT_VER),
        effect_name.strip().lower(),
        plain_hero,
        str(render_width),
        f"{normed_colors[0]},{normed_colors[1]},{normed_colors[2]}",
        params_str,
        tte_ver,
    ])
    # 14 hex chars = 56-bit prefix; collision resistance reduced to 56 bits.
    # Collision risk is explicitly accepted: birthday-paradox probability ≈ N²/2⁵⁷
    # where N is live file count. GC caps N at 10 after each miss write-back, but N
    # may temporarily exceed that before GC runs. Even at N=50: 50²/2⁵⁷ ≈ 1.73×10⁻¹⁴
    # — still negligible.
    # Payload does NOT store the full SHA-1 for post-load collision validation;
    # wrong-key reads are caught by the version-mismatch delete path instead.
    # Shorter than the full 40-char SHA-1 hex to keep filesystem paths readable.
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:14]
```

**What each field guards against:**

| Field | Invalidated when |
|-------|-----------------|
| `_TTE_CACHE_FORMAT_VER` | cache serialization format changes |
| `effect_name` | user switches effect in config |
| `plain_hero` | skin changes `banner_hero`, or default caduceus is replaced |
| `render_width` | terminal is resized between sessions |
| `skin_colors` | skin changes, or user edits `banner_title/accent/dim` in DESIGN.md; normalised to uppercase |
| `params` | user edits `startup_text_effect.params` in config |
| `tte_ver` | `terminaltexteffects` package is upgraded |

**`load_tte_frames(key)`**

As a side effect, creates the cache directory if it does not exist (via the
internal `tte_cache_dir()` call).

```python
def load_tte_frames(key: str) -> list[str] | None:
    if _no_cache():
        return None
    try:
        path = tte_cache_dir() / f"{key}.pkl.gz"
    except Exception:
        _log.debug("tte_cache: load failed (cannot access cache dir)", exc_info=True)
        return None
    try:
        if not path.exists():
            return None
        with gzip.open(path, "rb") as fh:
            data = pickle.load(fh)
        if not isinstance(data, dict) or data.get("v") != _TTE_CACHE_FORMAT_VER:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass  # file may have been deleted between check and unlink — ignore
            return None
        frames = data.get("frames")
        if not isinstance(frames, list) or not frames:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass  # file may have been deleted between check and unlink — ignore
            return None
        # str(f) coercion is intentionally lenient: frames are always written as
        # str by save_tte_frames, so str(f)==f for any valid cache file. The
        # _TTE_CACHE_FORMAT_VER version check above rejects files from future
        # format changes that might use non-string items.
        return [str(f) for f in frames]
    except Exception:
        _log.debug("tte_cache: load failed for key=%s", key, exc_info=True)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass  # file may have been deleted between check and unlink — ignore
        return None
```

Returns `None` on any error — caller always has a fallback path.
Corrupt or version-mismatched files are deleted immediately so they don't
accumulate.  All `unlink` calls are guarded by `try/except OSError`.

**`save_tte_frames(key, frames)`**

```python
def save_tte_frames(key: str, frames: list[str]) -> None:
    if not frames or _no_cache():
        return
    try:
        cache_dir = tte_cache_dir()
    except Exception:
        _log.debug("tte_cache: save failed (cannot create cache dir)", exc_info=True)
        return
    path = cache_dir / f"{key}.pkl.gz"
    tmp = cache_dir / f"{key}.pkl.gz.tmp"
    try:
        data = {"v": _TTE_CACHE_FORMAT_VER, "frames": frames}
        with gzip.open(tmp, "wb", compresslevel=6) as fh:
            pickle.dump(data, fh, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(path)            # atomic rename
    except Exception:
        _log.debug("tte_cache: save failed for key=%s", key, exc_info=True)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass  # tmp file may have been deleted already — ignore
```

`tte_cache_dir()` is called inside a guarded block so a `PermissionError` on
`mkdir` is caught and logged rather than propagating.  Uses an atomic
write-then-rename so a crash during write leaves no corrupt file.
`compresslevel=6` balances speed and ratio — TTE ANSI strings are ~10:1
compressible.

**`gc_tte_cache()`**

```python
def gc_tte_cache() -> None:
    try:
        cache_dir = tte_cache_dir()
        now = time.time()  # wall-clock; correct for mtime comparisons

        # Delete orphaned .tmp files (left by interrupted saves).
        for tmp in cache_dir.glob("*.pkl.gz.tmp"):
            try:
                _st = tmp.stat()
                if (now - _st.st_mtime) > _GC_MAX_AGE_S:
                    tmp.unlink(missing_ok=True)
            except OSError:
                pass  # file deleted by concurrent process — ignore

        files = list(cache_dir.glob("*.pkl.gz"))
        survivors = []
        for f in files:
            try:
                _st = f.stat()
                if (now - _st.st_mtime) > _GC_MAX_AGE_S:
                    f.unlink(missing_ok=True)
                else:
                    survivors.append((_st.st_mtime, f))
            except OSError:
                pass  # file deleted by concurrent process — ignore
        # enforce max file count: keep _GC_MAX_FILES newest
        if len(survivors) > _GC_MAX_FILES:
            survivors.sort()   # ascending mtime; oldest first
            for _mtime, f in survivors[:-_GC_MAX_FILES]:
                try:
                    f.unlink(missing_ok=True)
                except OSError:
                    pass  # file deleted by concurrent process — ignore
    except Exception:
        _log.debug("tte_cache: gc failed", exc_info=True)
```

`survivors` accumulates `(mtime, path)` tuples so a single `stat()` call per
file serves both the age check and the sort key.  Orphaned `.pkl.gz.tmp` files
(from interrupted saves) are cleaned on the same pass.

Fully non-fatal — an unreachable cache dir must not crash startup.

### Tests (28)

- `test_key_stable` — identical inputs → identical key on repeat call
- `test_key_sensitive_effect` — changed `effect_name` → different key
- `test_key_sensitive_hero` — changed `plain_hero` → different key
- `test_key_sensitive_width` — changed `render_width` → different key
- `test_key_sensitive_skin_colors` — changed any skin color → different key;
  also assert that `"#ffd700"` and `"#FFD700"` produce the same key (case normalisation)
- `test_key_sensitive_params` — changed `params` → different key
- `test_key_sensitive_tte_ver` — monkeypatch `hermes_cli.tui._tte_cache._tte_version`
  to return a different string → different key
- `test_key_params_not_serializable` — `params={"x": object()}` raises `ValueError`
- `test_key_empty_effect_name` — `effect_name=""` does not raise; key is a 14-char hex string
- `test_key_empty_hero` — `plain_hero=""` does not raise; key differs from non-empty hero
- `test_key_sensitive_hero_sanitization` — `plain_hero="hello"` vs `plain_hero="hello\x00"`
  produce different keys (sanitization is the caller's responsibility — the function hashes
  verbatim; this test documents the contract)
- `test_load_miss_nonexistent` — non-existent path → `None` (no exception)
- `test_load_hit_roundtrip` — `save_tte_frames` then `load_tte_frames` → original list
- `test_skin_color_change_busts_key` — save frames under key A (skin color `#FFD700`);
  monkeypatch `hermes_cli.tui._tte_cache._tte_version` to a stable value; change skin
  to `#AABBCC`; recompute key → different key B; `load_tte_frames(key_B)` returns
  `None`; `load_tte_frames(key_A)` returns the original frames (exercises only TFC-1
  functions — does not touch `_play_tte_in_output_panel`)
- `test_load_corrupt_deleted` — truncated gzip → `None`, file removed
- `test_load_version_mismatch_deleted` — `v=99` in payload → `None`, file removed
- `test_load_no_cache_env_disabled` — `@pytest.mark.parametrize("val", ["1", "true",
  "True", "TRUE", "yes", "Yes", "on", "ON"])`: assert each value causes
  `load_tte_frames` to return `None` even when a valid cache file exists (covers lower,
  mixed, and upper case to prove `.strip().lower()` normalisation)
- `test_load_no_cache_env_enabled` — `@pytest.mark.parametrize("val", ["0", "false",
  ""])`: assert each does NOT disable load (cache file returned normally)
- `test_load_mkdir_failure` — monkeypatch `tte_cache_dir` to raise `PermissionError`
  → `load_tte_frames` returns `None`, no exception raised
- `test_save_atomic` — `.tmp` file absent after successful save; dest file present
- `test_save_error_silent` — create `tmp_path / "ro"`, chmod it `0o444`; monkeypatch
  `tte_cache_dir` to return it; assert no exception raised.  Add root guard:
  `if os.getuid() == 0: pytest.skip("unwritable-dir restriction bypassed as root")`
  (Linux/macOS only — Windows does not support `os.getuid`; skip or guard accordingly
  if the test suite runs on Windows)
- `test_save_mkdir_failure` — `tte_cache_dir` raises `PermissionError` →
  `save_tte_frames` returns silently, no exception
- `test_save_no_cache_env_disabled` — `HERMES_TTE_NO_CACHE=1` → `save_tte_frames` is
  a no-op, no file written (single value only; normalisation contract is fully covered
  by `test_load_no_cache_env_disabled` which tests all 8 case variants — both call the
  same `_no_cache()` function, so asymmetric parametrization is intentional)
- `test_save_no_cache_env_enabled` — `HERMES_TTE_NO_CACHE=0` → save proceeds normally
- `test_gc_age` — file with mtime 8 days ago is removed; 1-day file kept
- `test_gc_max_files` — 12 files present → only 10 survive (oldest 2 deleted)
- `test_gc_orphan_tmp` — `.pkl.gz.tmp` file with mtime 8 days ago is removed by GC;
  recent `.pkl.gz.tmp` is kept
- `test_gc_error_silent` — monkeypatch `tte_cache_dir` to raise `PermissionError`
  → `gc_tte_cache()` returns without raising

---

## TFC-2 — Integrate cache into `_play_tte_in_output_panel`

### Problem

`_play_tte_in_output_panel` in `cli.py` unconditionally starts a producer thread
that runs `iter_frames()` from scratch every startup.  There is nowhere that
reads or writes a cache.

### Fix

**Insertion order within `_play_tte_in_output_panel`**

The function already defines several local names that the cache fast-path depends
on.  The insertion points must respect this order:

1. `_CachedStripsVisual` class definition (line ~4845); note: `_Strip` and `_TxtStyle`
   are imported before `_CachedStripsVisual` (lines ~4841–4843)
2. `_Content` import / alias (line ~4871, after `_CachedStripsVisual`)
3. `_render_w` resolution (line ~4872)
4. `_base_style = _TxtStyle()` (line ~4879)
4.5. `_PREFETCH_FRAMES`, `_pre_start`, `anim_frames`, `prefetch_ready`, `producer_done`, `rendered_any_flag` declarations (existing, lines ~4883-4895)  ← **must precede cache-hit block**
5. ← **`_effect_name_norm` + `_raw_for_cache` declarations (unconditional), then Step A (cache key) inserted here**
6. ← **Step B (cache-hit fast path) inserted here**
7. `_produce()` closure definition
8. Existing "TTE: streaming producer starting" log → moved inside cache-miss branch (see Step B)
9. Producer thread start

Note: `plain_hero` is a parameter of `_play_tte_in_output_panel` — it is already
sanitized by `_sanitize_startup_hero_text` at line ~4778 before the insertion point.
`template` is a local set at line ~4803.  Both are in scope at positions 5–6; no
new declarations are required for either.

> **Logger name convention:** `_tte_cache.py` (TFC-1) uses `_log = logging.getLogger(__name__)`.
> All log calls in TFC-2 (inside `cli.py`) use `logger`, which is `cli.py`'s existing
> module-level logger (`logger = logging.getLogger(__name__)` at line 37 of `cli.py`).
> Using `_log` in TFC-2 code would raise `NameError` at runtime.

**Step A — Compute cache key early**

First, declare four variables unconditionally at position 5, *before* the outer
`try` block:

```python
# Outside the try block so all four are always bound regardless of import success.
_effect_name_norm = cfg.effect_name.strip().lower()
_raw_for_cache: list[str] = []    # ANSI strings only; not the processed frames
_app_stopped_early: bool = False  # set when not-app.is_running guard fires
_produce_raised: bool = False     # True if _produce()'s except clause fired; suppresses write-back of partial frame list
```

All four are always bound so all downstream references — including the write-back log
in Step C and the info log in Step B — are free of `NameError` risk regardless of
whether the outer `try` block succeeds.

`MAX_FRAMES` and `MAX_WALL_S` are bound from `cfg.max_frames` / `cfg.max_wall_s`
earlier in the function (before position 4.5 in the insertion order) and are already
in scope here; no new declarations are needed.

Then attempt to compute the cache key:

```python
try:
    from hermes_cli.tui._tte_cache import (
        gc_tte_cache,
        load_tte_frames,
        save_tte_frames,
        tte_cache_key,
    )
    try:
        from hermes_cli.skin_engine import get_active_skin
        _skin = get_active_skin()
        _skin_colors = (
            _skin.get_color("banner_title",  "#FFD700"),
            _skin.get_color("banner_accent", "#FFBF00"),
            _skin.get_color("banner_dim",    "#CD7F32"),
        )
    except Exception:
        logger.debug("TTE cache: could not load skin colors; key will use defaults", exc_info=True)
        # Fallbacks match tte_runner.py (not skin_engine.py defaults) so that
        # degraded-skin cache keys remain consistent with the frames generated.
        _skin_colors = ("#FFD700", "#FFBF00", "#CD7F32")
    _cache_key = tte_cache_key(
        _effect_name_norm, plain_hero, _render_w, _skin_colors, cfg.params
    )
except Exception:
    logger.debug("TTE cache: module unavailable, disabling cache", exc_info=True)
    _cache_key = None
```

If `_cache_key is None` (import failure or key computation error), the fast path
in Step B is skipped and the producer thread runs unchanged.

The fallback colour for `banner_dim` is `"#CD7F32"`, matching `tte_runner.py`'s
own fallback at lines 160 and 310.  Using the same value ensures cache hits during
degraded-skin mode (`get_active_skin()` failure) serve frames with colours
consistent with what was generated on the cache-miss run.

The imports are local (inside the function body), consistent with existing import
style in this function.

**Step B — Cache-hit fast path, and cache-miss producer path**

Inserted immediately after Step A (position 6 above).  `prefetch_ready` and
`producer_done` are set at the end of the cache-hit branch so Phase 2 playback
(`_tick`) proceeds on the same code path as a normal producer run.  Do **not**
call `app.call_later(_apply_preflight)` here — it is already called
unconditionally at line ~4836, before this insertion point, and covers both paths.

The existing `logger.info("TTE: streaming producer starting ...")` log (line ~4956)
must be moved **inside the cache-miss `else` branch** below, immediately before
the thread start, so it does not fire on cache hits.  The `effect_name` arg is
intentionally changed from `cfg.effect_name` to `_effect_name_norm` so the log
reflects the same normalised name used in the cache key, making log correlation
unambiguous.

```python
if _cache_key is not None:
    _cached_ansi = load_tte_frames(_cache_key)
else:
    _cached_ansi = None

_cache_hit = _cached_ansi is not None

if _cache_hit:
    logger.info(
        "TTE: cache hit effect=%s key=%s frames=%d",
        _effect_name_norm, _cache_key, len(_cached_ansi),
    )
    # Phase 1 + 1.5 inline — fast, no thread needed.
    # MAX_FRAMES and MAX_WALL_S are both bound from cfg.max_frames/max_wall_s earlier
    # in the function (before position 4.5 in the insertion order); already in scope
    # at positions 5–6. Patch MAX_FRAMES via _StartupTteConfig(max_frames=N) in tests.
    # max_wall_s is NOT applied on a cache hit — only the MAX_FRAMES slice applies.
    # Typical max_frames is ≤120; Phase 1+1.5 per frame takes <0.1 ms → ≤12 ms total,
    # which is safe on the daemon thread (this function is called in a @work daemon
    # thread, not the event loop). If max_frames could be set to 500+, revisit.
    # No app.is_running guard in this loop — the loop completes in ≤12 ms regardless,
    # so an app-stop races the loop and is harmless. This is intentional.
    for raw_frame in _cached_ansi[:MAX_FRAMES]:
        rich_frame = (
            self._splice_startup_banner_frame(template, raw_frame)
            if template is not None
            else Text.from_ansi(raw_frame)
        )
        rich_frame.no_wrap = True
        rich_frame.overflow = "ignore"
        try:
            content = _Content.from_rich_text(rich_frame, console=None)
        except Exception:
            # EH-OK: content fallback renders correctly; isinstance(_Content) guard
            # below skips Phase 1.5, mirroring the producer-path no-op except.
            content = rich_frame  # type: ignore[assignment]
        frame: object = content
        if _render_w > 0 and isinstance(content, _Content):
            try:
                _lines = content._wrap_and_format(_render_w, no_wrap=True, overflow="fold")
                _strips = [_Strip(*_ln.to_strip(_base_style)) for _ln in _lines]
                frame = _CachedStripsVisual(_strips, _render_w, source=content)
            except Exception:
                # EH-OK: content fallback renders correctly without Phase 1.5;
                # matches existing no-op except at producer-path line ~4929
                pass
        anim_frames.append(frame)
    # Append static terminal frame.
    # _build_static() is an existing closure defined at line ~4809 (before the
    # insertion point) — already in scope, requires no new definition.
    _static = _build_static()
    try:
        _static_c = _Content.from_rich_text(_static, console=None)
        if _render_w > 0:
            try:
                _sl = _static_c._wrap_and_format(_render_w, no_wrap=True, overflow="fold")
                _ss = [_Strip(*_ln.to_strip(_base_style)) for _ln in _sl]
                _static_c = _CachedStripsVisual(_ss, _render_w, source=_static_c)  # type: ignore
            except Exception:
                pass  # EH-OK: content fallback renders correctly without Phase 1.5
        anim_frames.append(_static_c)
    except Exception:
        anim_frames.append(_static)  # raw Text is acceptable if Content fails
    rendered_any_flag[0] = True
    producer_done.set()
    prefetch_ready.set()
    # fall through to Phase 2 playback — same path as the producer-thread case
else:
    logger.debug("TTE: cache miss effect=%s key=%s", _effect_name_norm, _cache_key)
    # ↓ existing "TTE: streaming producer starting" log moved here (was unconditional)
    logger.info(
        "TTE: streaming producer starting effect=%s max_frames=%d max_wall_s=%.1f",
        _effect_name_norm, MAX_FRAMES, MAX_WALL_S,
    )
    # ↓ existing producer thread start (unchanged)
    ...
```

Do **not** start the producer thread on a cache hit.  Phase 2 playback is
unchanged — it still reads `anim_frames` via `_tick`.

`STARTUP_TTE_SKIP` is cleared at line ~4785, which precedes the insertion point,
so Phase 2 skip handling is unaffected on cache hits.

The existing `prefetch_ready.wait()` + `rendered_any_flag[0]` guard +
`logger.info("TTE: prefetch ready frames=%d elapsed=%.2fs", ...)` block at
line ~4973 is **outside** `_produce()` and fires unconditionally whenever
`prefetch_ready` is set — including cache hits.  To suppress it on cache hits,
gate that block with the `_cache_hit` flag introduced above:

```python
# Existing code at line ~4973, now guarded — both return-False early-exits preserved:
if not _cache_hit:
    if not prefetch_ready.wait(timeout=MAX_WALL_S):
        logger.warning("TTE: prefetch timed out after %.1fs; aborting", MAX_WALL_S)
        return False
    if not rendered_any_flag[0]:
        return False
    logger.info("TTE: prefetch ready frames=%d elapsed=%.2fs", ...)
```

The `prefetch_ready.wait()` call, both `return False` guards, and the `logger.info`
line are all inside `if not _cache_hit:` and are excluded entirely on a cache hit —
they only run for the producer-thread path.  On a cache hit,
`logger.info("TTE: cache hit ...")` (TFC-2; uses `logger`, not `_log`) already provides
the equivalent signal.

**Step C — Cache miss: collect raw strings for write-back**

`_raw_for_cache` was declared unconditionally before the outer `try` block in
Step A.  In `_produce()`'s per-frame loop, place the append **after the three
early-break guards** — (1) `app.is_running`, (2) `STARTUP_TTE_SKIP`, and
(3) the combined `i >= MAX_FRAMES or (time.monotonic() - _pre_start) >= MAX_WALL_S`
guard — and before Phase 1 (the `rich_frame = (self._splice_startup_banner_frame(...) if template is not None else Text.from_ansi(...))` assignment — both branches constitute Phase 1):

```python
_raw_for_cache.append(raw_frame)
```

This ensures only frames that would have been rendered are cached.  A
`STARTUP_TTE_SKIP`-aborted run appends nothing after the skip fires, so an
interrupted write-back does not produce a permanently-short animation on the next
startup.

`_app_stopped_early` was declared in Step A above; no additional declaration needed.

Add `nonlocal` declarations at the top of the `_produce()` body (position 7 in
the insertion order is where `_produce()` is defined; `nonlocal` must be inside
`_produce()`'s body, not outside it) so assignments inside the nested function
mutate the enclosing scope's variables rather than creating new locals:

```python
def _produce() -> None:
    nonlocal _app_stopped_early   # ← required so the assignment in the loop
                                  #   propagates out to the write-back guard
    nonlocal _produce_raised      # ← required so the except-clause assignment
                                  #   propagates out to the write-back guard
    ...
```

In `_produce()`'s `except` clause (which calls `_handle_tte_producer_exc` and
then falls through to `finally`), set the flag as the **first** statement in the
except clause, before calling `_handle_tte_producer_exc(exc)`, so the flag is
`True` when `finally` runs even if `_handle_tte_producer_exc` is later modified
to re-raise — if the call raised before the flag was set, `finally` would see
`_produce_raised=False` and incorrectly attempt a write-back of the partial frame list:

```python
_produce_raised = True
_handle_tte_producer_exc(exc)
```

In the producer loop, immediately before the `break` in the
`not getattr(app, "is_running", True)` early-exit branch:

```python
_app_stopped_early = True
```

In `_produce()`'s `finally` block, after `prefetch_ready.set()` (the last statement in
the existing `finally` block, ensuring both events are already set before the write-back
thread is spawned):

```python
if (_raw_for_cache
        and _cache_key is not None
        and not STARTUP_TTE_SKIP.is_set()
        and not _app_stopped_early
        and not _produce_raised):
    def _write_and_gc() -> None:
        save_tte_frames(_cache_key, _raw_for_cache)
        gc_tte_cache()   # runs after write so the new file is counted in the cap

    _threading.Thread(
        target=_write_and_gc,
        daemon=True,
        name="hermes-tte-cache-writer",
    ).start()
    logger.info(
        "TTE: cache write-back scheduled effect=%s key=%s frames=%d",
        _effect_name_norm, _cache_key, len(_raw_for_cache),
    )
```

`save_tte_frames` and `gc_tte_cache` are imported in the Step A `try` block — they are
bound in `_play_tte_in_output_panel`'s local namespace (`try` blocks do not create a
new scope in Python; names bound inside `try` belong to the enclosing function's local
scope), so the `_write_and_gc` closure captures them correctly via normal closure
semantics.

The combined guard prevents caching a partial frame set from three abort scenarios:
- `STARTUP_TTE_SKIP` fires (user explicitly skips mid-animation)
- `app.is_running` becomes False (app quits while animation is running)
- `iter_frames()` raises mid-stream (`_produce_raised` is True)

In all three cases the truncated or exception-aborted list would produce a
permanently-short animation on all future startups.  `_app_stopped_early` and
`_produce_raised` are declared in the outer function scope so they remain readable
after `_produce()` returns.

`_threading` is the existing alias from `import threading as _threading` at line ~4772
of `cli.py`, consistent with the rest of `_play_tte_in_output_panel`.  Do not
introduce a second `import threading` near the insertion point.

`_raw_for_cache` stores raw ANSI strings, not `_CachedStripsVisual` objects.
Raw strings are decoupled from Textual internals: if Textual changes `Strip` or
`Style` internals, the cache stays valid.

GC runs sequentially after `save_tte_frames` returns inside `_write_and_gc`, so
the newly-written file is counted when the file-count cap is enforced.  The
`_cache_key is not None` guard prevents `save_tte_frames(None, ...)` when the
cache module failed to import.

### Behavior table

| Scenario | Outcome |
|----------|---------|
| First startup (cache miss) | Producer thread runs; "TTE: streaming producer starting" log fires; write-and-gc thread saves ANSI strings then runs GC |
| Subsequent startup, no changes | Cache hit; Phase 1+1.5 inline; no producer thread; no "streaming producer starting" log; no "prefetch ready" log; "TTE: cache hit" log fires instead |
| Cache hit: `max_wall_s` vs `max_frames` | Only `max_frames` slice applies; `max_wall_s` is not checked. Frame count may differ from a producer run that was wall-clock-terminated |
| Cache contains fewer frames than `max_frames` | `_cached_ansi[:MAX_FRAMES]` is a no-op slice; all cached frames + 1 static are served. Frame count < `max_frames` is expected when the original run was wall-clock-truncated. This is intentional — the count perpetuates consistently until config changes. Note: neither `max_frames` nor `max_wall_s` is part of the cache key; changing either value alone produces a cache hit with the old frame count. To force regeneration, change one of the keyed inputs (effect name, hero text, terminal width, skin colors, or effect params) or manually delete the cache file. |
| Skin changed since last run | Different `skin_colors` → different key → cache miss → fresh generation |
| Logo/hero changed (skin `banner_hero`) | Different `plain_hero` → different key → cache miss |
| TTE upgraded | Different `_tte_version()` → different key → cache miss |
| Effect or params changed in config | Different key → cache miss |
| Terminal resized (width change) | Different `render_width` → different key → cache miss |
| Cache file corrupt | `load_tte_frames` returns `None`, deletes file → cache miss → fresh generation |
| Cache dir unwritable | `save_tte_frames` logs DEBUG, returns silently; startup unaffected |
| Cache write-back crashes | Exception caught inside `save_tte_frames`; daemon thread exits; startup unaffected |
| `_tte_cache` module fails to import | `_cache_key = None`; fast path skipped; producer thread runs normally |
| `HERMES_TTE_NO_CACHE=1` (or `true`/`yes`/`on`) | `load_tte_frames` returns `None`; `save_tte_frames` is no-op; producer thread runs normally. On a cache miss the write-back thread still starts and calls `gc_tte_cache()` after the no-op save — GC runs regardless of `HERMES_TTE_NO_CACHE`. This is intentional: the env var disables read/write, not directory maintenance. |
| `STARTUP_TTE_SKIP` received during cache-hit Phase 2 playback | Handled identically to the producer-thread path — `STARTUP_TTE_SKIP` is cleared at line ~4785 before the cache-hit block; Phase 2 `_tick` observes it on the first tick and short-circuits playback |
| `STARTUP_TTE_SKIP` fires during producer run (user interrupts mid-animation) | Producer exits early; write-back is suppressed because `STARTUP_TTE_SKIP.is_set()` is `True` at the `finally` check; partial frame list is discarded; next startup will be a cache miss |
| `MAX_WALL_S` time budget expires during producer run | Producer exits via wall-clock guard; `STARTUP_TTE_SKIP` is NOT set; `_app_stopped_early` is NOT set; write-back proceeds with however many frames were generated. This is **intentionally accepted**: the wall-clock-truncated frame count is consistent across runs on the same machine, and future cache hits replay exactly that many frames. The frame count may be < `MAX_FRAMES` and the cache perpetuates this. To force regeneration with more frames, change `max_wall_s` or `max_frames` **and** change at least one keyed input (effect name, hero text, width, skin colors, or params) — config-only changes to `max_wall_s`/`max_frames` do not bust the key. |
| App quits during producer run (`app.is_running` becomes False) | `_app_stopped_early = True`; write-back is suppressed; partial frame list is discarded |
| `iter_frames()` raises mid-stream (producer exception) | `_produce_raised = True` in `_produce()`'s except clause; write-back is suppressed; partial frame list is discarded; exception is handled by `_handle_tte_producer_exc` as before |

### Tests (15)

- `test_cache_hit_skips_producer_thread` — when `load_tte_frames` returns frames,
  `iter_frames` is never called; no producer `threading.Thread` is created;
  `anim_frames` is non-empty after the fast path
- `test_cache_hit_respects_max_frames` — construct
  `_StartupTteConfig(effect_name="beams", max_frames=3, max_wall_s=30.0, fps=30, params={})`;
  10 cached frames; force `template = None` inside the function by monkeypatching
  `self._startup_banner_template` to `None` (or to `_TEMPLATE_FAILED`) so the splice
  path is skipped; monkeypatch `_Content.from_rich_text` to raise `Exception` (forcing
  the `except` fallback path for both the per-frame and static-frame calls — raw
  `Rich.Text` objects are appended); assert `len(anim_frames) == 4` (3 capped animation
  frames + 1 static, all raw Text)
- `test_cache_miss_starts_producer` — `load_tte_frames` returns `None` → producer
  thread is started
- `test_cache_miss_triggers_writeback` — after producer finishes, `save_tte_frames`
  is called; assert `isinstance(save_tte_frames_mock.call_args[0][1], list)` and
  `all(isinstance(f, str) for f in save_tte_frames_mock.call_args[0][1])` (raw ANSI
  strings, not `_CachedStripsVisual` objects); run `captured['hermes-tte-cache-writer']()`
  synchronously via the by-name constructor-capture pattern in the Test file layout
  section below before asserting
- `test_cache_miss_triggers_gc` — after producer finishes, `gc_tte_cache` is called;
  run `captured['hermes-tte-cache-writer']()` synchronously via the by-name
  constructor-capture pattern in the Test file layout section before asserting
  `gc_tte_cache_mock.called`
- `test_cache_key_uses_active_skin` — mock `get_active_skin` to return a skin where
  `get_color("banner_title", ...)="#AABBCC"`, `banner_accent="#DDEEFF"`,
  `banner_dim="#112233"`; call the function; assert the key passed to
  `load_tte_frames` equals
  `tte_cache_key(effect_name, plain_hero, render_w, ("#AABBCC", "#DDEEFF", "#112233"), params)`
- `test_cache_hit_sets_events_and_flag` — after fast path, `producer_done` is set,
  `prefetch_ready` is set, `rendered_any_flag[0]` is `True`
- `test_cache_hit_appends_static_frame` — last entry of `anim_frames` on cache hit
  is the static banner (not an animation frame)
- `test_cache_disabled_env` — with `HERMES_TTE_NO_CACHE=1`, `load_tte_frames` is
  called (Step B reaches it when `_cache_key is not None`) but returns `None` due
  to `_no_cache()`; the producer thread starts normally; after the producer finishes,
  run `captured['hermes-tte-cache-writer']()` synchronously and assert `gc_tte_cache`
  IS called (per behavior table: the env var disables read/write, not GC) and that
  `save_tte_frames` is called but writes nothing (the no-op inside `save_tte_frames`
  due to `_no_cache()` means no file is created)
- `test_cache_hit_no_prefetch_ready_log` — on cache hit, assert (a) `logger.info`
  was not called with a message containing `"prefetch ready"`, (b) `logger.info` was
  not called with a message containing `"streaming producer starting"`, and (c)
  `logger.info` WAS called with a message containing `"TTE: cache hit"`:
  ```python
  info_msgs = [c.args[0] for c in logger_mock.info.call_args_list]
  assert not any("prefetch ready" in m for m in info_msgs)
  assert not any("streaming producer starting" in m for m in info_msgs)
  assert any("TTE: cache hit" in m for m in info_msgs)
  ```
- `test_cache_miss_no_writeback_on_app_stop` — simulate producer exiting via
  `not app.is_running` by having the `app.is_running` mock return `False` after N
  frames; assert `save_tte_frames` is NOT called even though `_raw_for_cache` is
  non-empty.  Note: `_produce()` must declare `nonlocal _app_stopped_early` (see
  Step C); without it the write-back guard never sees the flag set and the test fails.
- `test_cache_miss_no_writeback_on_producer_exception` — configure the
  `iter_frames` mock to yield 3 frames then raise `RuntimeError`; run the
  function; assert `save_tte_frames` is NOT called even though 3 raw frames
  were collected into `_raw_for_cache` before the exception
- `test_cache_miss_no_writeback_on_tte_skip` — configure `iter_frames` to yield
  N frames then set `STARTUP_TTE_SKIP` (simulating a user pressing the skip key
  mid-animation); run the function; assert `save_tte_frames` is NOT called because
  `STARTUP_TTE_SKIP.is_set()` is `True` at the `finally` write-back guard
- `test_cache_hit_phase15_produces_cached_strips_visual` — supply cached frames
  and do NOT monkeypatch `_Content.from_rich_text` to fail; let Phase 1+1.5 succeed
  normally; assert that the animation frames appended to `anim_frames` are instances
  of `_CachedStripsVisual` (confirms the `_render_w > 0` + Phase 1.5 success branch
  on the cache-hit path is exercised)
- `test_cache_module_import_failure` — inject
  `monkeypatch.setitem(sys.modules, 'hermes_cli.tui._tte_cache', None)` before
  calling the function; assert `iter_frames` was called (producer ran normally);
  the import failure means `load_tte_frames` is never resolved — there is no mock
  to assert against, so `iter_frames` being called is the sole observable signal
  that `_cache_key is None` and the fast path was skipped

---

## Implementation order

1. **TFC-1** first — pure utility module, no dependencies on cli.py state; all tests
   can be written and verified in isolation.
2. **TFC-2** second — integrates the module into the live startup path; relies on
   TFC-1's public API being stable.

---

## Test file layout

```python
# tests/tui/test_tte_cache.py

class TestCacheKey:            # 11 tests (stable, sensitive per-field incl. tte_ver, non-serializable,
                               #           empty effect/hero, hero-sanitization contract)
class TestLoadSave:            # 13 tests (miss, roundtrip, color-busts-key, corrupt,
                               #           version-mismatch, atomic-save, save-error,
                               #           load-mkdir-failure, save-mkdir-failure,
                               #           no-cache-env load×2 fns, no-cache-env save×2 fns)
class TestGC:                  # 4 tests  (age, max-files, orphan-tmp, error-silent)
class TestIntegration:         # 15 tests (hit/miss paths in _play_tte_in_output_panel)
# Total: 43 tests (function names; parametrized functions expand to more items in pytest collection)
```

Tests use `tmp_path` (pytest fixture) for the cache directory via
`monkeypatch.setattr("hermes_cli.tui._tte_cache.tte_cache_dir", lambda: tmp_path)`.
Integration tests mock `iter_frames`, `load_tte_frames`, `save_tte_frames`, and
`gc_tte_cache` — no real TTE installed required.  No full app runs.

**`TestIntegration` fixture baseline** — each test in this class needs at minimum:

```python
import cli as cli_module  # or wherever _play_tte_in_output_panel lives
from hermes_cli.tui.widgets import STARTUP_BANNER_READY, OUTPUT_PANEL_WIDTH_READY

# self / instance stub
mock_self = MagicMock()
mock_self._startup_banner_template = None  # override per test if template path needed

# default config for most tests (override max_frames/max_wall_s per test)
cfg = _StartupTteConfig(effect_name="beams", max_frames=5, max_wall_s=30.0, fps=30, params={})

# app stub — is_running=True by default; override to False after N frames for app-stop tests
mock_app = MagicMock()
mock_app.is_running = True
mock_app._startup_output_panel_width = 0  # forces _render_w=80 via shutil.get_terminal_size

# call_from_thread must invoke the callable synchronously so that _install_timer fires
# and the Phase 2 ticker runs; otherwise playback_done.wait() blocks until timeout.
# Use the _install_draining_set_interval helper from test_startup_banner_polish.py
# (lines 48-80) or wire it manually:
mock_app.call_from_thread.side_effect = lambda fn: fn()

# pre-wired shared objects (matches what the real function passes as locals)
anim_frames: list = []
prefetch_ready = threading.Event()
producer_done = threading.Event()
rendered_any_flag = [False]
```

Critical setup (without these the function returns `False` before any cache logic runs):
- **`_hermes_app` global:** `with patch.object(cli_module, "_hermes_app", mock_app):` — the first
  two lines of `_play_tte_in_output_panel` are `app = _hermes_app; if app is None: return False`.
  Without this patch, `app` is `None` and no cache path executes.
- **Ready events:** call `STARTUP_BANNER_READY.set()` and `OUTPUT_PANEL_WIDTH_READY.set()` before
  invoking the function; clear them in teardown. Without `STARTUP_BANNER_READY.set()`, the
  function waits 2 s then returns `False`.
- **`call_from_thread` must not be a plain no-op:** if `_install_timer` is never called,
  `playback_done.wait(timeout=MAX_WALL_S + 5.0)` blocks 35 s per test.

Thread synchronization in tests: capture the `target` kwarg from
`threading.Thread.__init__` and call it directly before asserting mock call counts
in `test_cache_miss_triggers_writeback` and `test_cache_miss_triggers_gc`.
Patching `Thread.start` with a `side_effect` that calls `target(*args)` does **not**
work because `start` receives no args — `target` is stored in `__init__`, not passed
to `start`. Correct pattern:

```python
captured = {}
orig_init = threading.Thread.__init__
def _capture_init(self, *a, **kw):
    # Key by thread name so producer and write-back are unambiguous.
    captured[kw.get('name', '')] = kw.get('target')
    orig_init(self, *a, **kw)
monkeypatch.setattr(threading.Thread, '__init__', _capture_init)
monkeypatch.setattr(threading.Thread, 'start', lambda self: None)
# ... call function under test ...
# 1. Run producer synchronously so _raw_for_cache is populated and prefetch_ready is set.
#    Without this step, prefetch_ready.wait() blocks and the write-back thread is never
#    spawned — captured['hermes-tte-cache-writer'] would raise KeyError.
captured['hermes-tte-producer']()
# 2. Run write-back synchronously so save/gc mocks are called.
captured['hermes-tte-cache-writer']()
assert save_tte_frames_mock.called
```

Note: patching `Thread.start` globally prevents ALL threads from starting (both producer and
write-back). The producer must be run synchronously via `captured['hermes-tte-producer']()` first,
then the write-back via `captured['hermes-tte-cache-writer']()`. If the `_play_tte_in_output_panel`
call also blocks at `playback_done.wait`, ensure `call_from_thread` invokes `_install_timer`
synchronously (see fixture baseline above) so `_tick` drains and `playback_done` is set.
