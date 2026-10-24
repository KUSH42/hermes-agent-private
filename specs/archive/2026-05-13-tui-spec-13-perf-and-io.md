# TUI Spec 13 — Perf, IO, caching, exception discipline cleanup

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit.md` (PRF-1..PRF-17)
**Severity:** MED (PRF-1..PRF-6); LOW (PRF-7..PRF-17)
**Test file:** `tests/tui/test_perf_and_io.py`
**Estimated tests:** 26 (22 functional + 4 invariant)

---

## 1. Problem

17 perf/IO/exception gaps after EXC-V2 and LIFE-V2. Highest-impact first:

| ID     | Sev | Where                                       | Issue                                                                       |
|--------|-----|---------------------------------------------|-----------------------------------------------------------------------------|
| PRF-1  | MED | `services/sessions.py:122-136`              | `poll_session_index` reads full session index on every call; mtime guard missing. |
| PRF-2  | MED | `_banner_data_cache.py:32-55`               | Mtime fingerprint stats dir only, misses SKILL.md content edits.            |
| PRF-3  | MED | `sdf_morph.py:166-176`                      | `_noise_grid` lru_cache pins large numpy arrays across resize.               |
| PRF-4  | MED | `animation.py:89-99`                        | `_SINE_TABLES` dict unbounded; no cap on period size.                       |
| PRF-5  | MED | `_tte_cache.py:104-108`                     | `pickle.load` before version check → RCE risk.                              |
| PRF-6  | MED | `clipboard_cache.py:19-23`                  | Second-resolution filename collisions + module is dead (0 callers).         |
| PRF-7  | LOW | `workspace_tracker.py:444-454`              | `analyze_complexity` no size cap, no mtime memo.                            |
| PRF-8  | LOW | `theme_manager.py:681-699`                  | `_is_changed` sha256s on event loop in equal-mtime fallback path.           |
| PRF-9  | LOW | `desktop_notify.py:78-114`                  | `shutil.which` per notify call.                                             |
| PRF-10 | LOW | `kitty_graphics.py:95-108`                  | `_caps` cache not reset on terminal swap (no public reset API).             |
| PRF-11 | LOW | `overlays/interrupt.py:439-443`             | `on_resolve` exception swallowed silently → caller hangs with no log.      |
| PRF-12 | LOW | `tte_runner.py:129,145,318,332,375,386`     | `importlib.import_module(...)` repeated per animation run.                  |
| PRF-13 | LOW | `app.py:686-687`                            | `remove_class` swallow missing `il-ex-1-exempt` tag.                       |
| PRF-14 | LOW | `path_search.py:169,177`                    | Cancel check missing before final `post_message` calls.                    |
| PRF-15 | LOW | `animation.py:106`                          | `_rgb_cached` not cleared on skin reload.                                   |
| PRF-16 | LOW | `_banner_geo_cache.py:100-109`              | `gc_geo_cache` stat-sorts entire dir each call; not called from `save_geo`. |
| PRF-17 | LOW | `osc52.py:60-65`                            | Truncation WARNING log on every fire (no coalescing).                       |

---

## PRF-1 — Mtime guard for poll_session_index

### Problem

`services/sessions.py:122-136`. `poll_session_index` is called on the event loop every 2s. It delegates to `self.app._session_mgr.index.get_sessions()` and `get_active_id()`, which read from disk. When the session index is unchanged between polls, this IO is wasted.

### Fix

Add a nanosecond-mtime guard on `SessionService` so that `poll_session_index` stat-checks the index file and skips the full read when the file has not changed since the last poll.

1. Add `_last_index_mtime_ns: int = 0` to `SessionService.__init__` (or as a class-level default).
2. Add a helper `_index_path(self) -> Path | None` that returns `self.app._session_mgr.index._path` (or `None` if unavailable); adapt to the actual attribute name in `SessionIndex`.
3. Replace the body of `poll_session_index` so it stat-checks before reading:

```python
def poll_session_index(self) -> None:
    """Event-loop: re-read sessions.json only when mtime changes."""
    if not self.app._session_mgr:
        return
    try:
        idx_path = self.app._session_mgr.index._path   # adjust to actual attr
        st = idx_path.stat()
    except (AttributeError, FileNotFoundError, OSError):
        return
    if st.st_mtime_ns == self._last_index_mtime_ns:
        return
    self._last_index_mtime_ns = st.st_mtime_ns
    try:
        records = self.app._session_mgr.index.get_sessions()
        active_id = self.app._session_mgr.index.get_active_id()
        if records != self.app._session_records_cache or active_id != self.app._session_active_id:
            self.app._session_records_cache = records
            self.app._session_active_id = active_id
            self.app.session_count = len(records)
            self.refresh_session_bar()
            self.app._svc_watchers.sync_compact_visibility()
    except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
        pass
```

**Note:** Read the actual attribute name for the index path before implementing; `_path` is a likely name but must be verified in `SessionIndex`. If no path attribute is accessible, fall through to the existing full-read logic (stat guard is an optimization, not a contract).

### Behavior table

| mtime unchanged | mtime changed | records changed | Action |
|-----------------|---------------|-----------------|--------|
| yes             | —             | —               | return early; no disk read |
| no              | yes           | no              | update `_last_index_mtime_ns`; no UI update |
| no              | yes           | yes             | update `_last_index_mtime_ns`; update cache + refresh bar |
| stat raises     | —             | —               | return; leave `_last_index_mtime_ns` unchanged |

### Tests (2)

- `test_poll_session_index_no_read_when_mtime_unchanged` — mock `_session_mgr.index._path.stat()` to return the same `st_mtime_ns` twice; assert `index.get_sessions()` is not called on the second poll.
- `test_poll_session_index_reads_when_mtime_changes` — mock stat to return different `st_mtime_ns` on second call; assert `index.get_sessions()` is called and `refresh_session_bar` is called when records differ.

---

## PRF-2 — Banner cache fingerprint by SKILL.md content mtime

### Problem

`_banner_data_cache.py:32-55`. `_mtime_fingerprint()` only stats the skills dir itself (`skills_dir.stat().st_mtime_ns`). A user who edits a `SKILL.md` file in place (without adding/removing files) does not change the dir mtime. The banner cache is not invalidated.

### Fix

In `_mtime_fingerprint()`, after collecting `skills_dir.stat().st_mtime_ns`, also walk one level of subdirectories and collect `(subdir_name, skill_md.stat().st_mtime_ns)` for each `SKILL.md` found. Do this for both `~/.hermes/skills/` (via `hermes_home`) and `~/.claude/skills/` (via `Path.home() / ".claude" / "skills"`). The two sets of mtime values are appended to `parts` before the sha1 hash.

```python
def _mtime_fingerprint() -> str:
    import hashlib as _hashlib
    parts: list[str] = []
    try:
        from hermes_constants import get_hermes_home
        hermes_home = get_hermes_home()
        claude_home = Path.home() / ".claude"
        for skills_root in (hermes_home / "skills", claude_home / "skills"):
            if not skills_root.is_dir():
                continue
            parts.append(str(skills_root.stat().st_mtime_ns))
            for subdir in skills_root.iterdir():
                if not subdir.is_dir():
                    continue
                skill_md = subdir / "SKILL.md"
                if skill_md.is_file():
                    parts.append(f"{subdir.name}:{skill_md.stat().st_mtime_ns}")
        mcp_cfg = hermes_home / "config.yaml"
        if mcp_cfg.is_file():
            parts.append(str(mcp_cfg.stat().st_mtime_ns))
    except Exception:
        _log.debug("_mtime_fingerprint: failed to stat paths", exc_info=True)
    if not parts:
        return "0" * 8
    blob = "\x00".join(parts)
    return _hashlib.sha1(blob.encode()).hexdigest()[:8]
```

The `iterdir()` walk is capped at depth 1 (only immediate subdirs of each skills root). Deeply-nested skills are out of scope (see §6 Risks).

### Tests (2)

- `test_banner_fingerprint_changes_on_skill_md_content_edit` — create a temp skills dir with one `name/SKILL.md`; compute fingerprint; update `SKILL.md` mtime (via `os.utime`); assert fingerprint differs.
- `test_banner_fingerprint_stable_when_skill_md_unchanged` — same setup; recompute fingerprint without touching anything; assert it is equal to the first result.

---

## PRF-3 — Clear _noise_grid lru_cache on resize

### Problem

`sdf_morph.py:166-176`. `_noise_grid` is decorated `@functools.lru_cache(maxsize=200)`. Each unique `(w, h, t_q)` key pins a numpy array in the LRU. After a terminal resize, old `(w, h)` entries accumulate in memory and are never evicted until the LRU fills (200 entries × array size ≈ multi-MB).

### Fix

In `drawbraille_overlay.py`, inside the existing `on_resize` and `on_unmount` handlers, insert a `sdf_morph._noise_grid.cache_clear()` call. The `sdf_morph` module is already imported at the top of `drawbraille_overlay.py` (verify before implementing; add `from hermes_cli.tui import sdf_morph` if not present).

```python
# in DrawbrailleOverlay.on_resize — add BEFORE the existing guard:
def on_resize(self, event: Resize) -> None:
    sdf_morph._noise_grid.cache_clear()       # ← add this line
    if self._anim_params is None:
        return
    # ... rest of existing body unchanged ...

# in DrawbrailleOverlay.on_unmount — add at the end:
def on_unmount(self) -> None:
    self._stop_anim()
    if self._auto_hide_handle is not None:
        self._auto_hide_handle.stop()
        self._auto_hide_handle = None
    sdf_morph._noise_grid.cache_clear()       # ← add this line
```

### Tests (1)

- `test_noise_grid_cache_cleared_on_resize` — patch `sdf_morph._noise_grid.cache_clear`; call `DrawbrailleOverlay.on_resize` via a minimal stub; assert `cache_clear` was called once.

---

## PRF-4 — Bound _SINE_TABLES dict and cap period

### Problem

`animation.py:89-99`. `_SINE_TABLES: dict[int, list[float]] = {}` is unbounded. A caller passing a large period (e.g. 1_000_000) allocates a 1M-element list and stores it indefinitely. No existing eviction.

### Fix

Replace the module-level `_SINE_TABLES` dict and the `_get_sine_table` function with an `lru_cache`-backed function. Cap the period at 2048 to prevent huge array allocation; the lru_cache enforces the slot bound.

```python
# Remove:
_SINE_TABLES: dict[int, list[float]] = {}

def _get_sine_table(period: int) -> list[float]:
    tbl = _SINE_TABLES.get(period)
    if tbl is None:
        two_pi_over_period = 2.0 * math.pi / period
        tbl = [(math.sin(i * two_pi_over_period) + 1.0) / 2.0 for i in range(period)]
        _SINE_TABLES[period] = tbl
    return tbl

# Replace with:
@functools.lru_cache(maxsize=64)
def _get_sine_table(period: int) -> tuple[float, ...]:
    """Return precomputed sine table for period (capped at 2048). LRU-cached."""
    period = min(period, 2048)
    two_pi_over_period = 2.0 * math.pi / period
    return tuple((math.sin(i * two_pi_over_period) + 1.0) / 2.0 for i in range(period))
```

**Caller update:** the return type changes from `list[float]` to `tuple[float, ...]`. Audit all callers of `_get_sine_table` in `animation.py` and update index access — tuple indexing is identical to list indexing so no functional change is needed, but update the annotation on any caller that type-annotates the return.

**Deletion instruction:** delete the module-level `_SINE_TABLES: dict[int, list[float]] = {}` line entirely.

### Tests (2)

- `test_sine_table_period_capped_at_2048` — call `_get_sine_table(1_000_000)`; assert `len(result) == 2048` (period is capped before allocation).
- `test_sine_table_lru_returns_same_object` — call `_get_sine_table(32)` twice; assert `result1 is result2` (lru_cache hit).

---

## PRF-5 — Replace pickle with json+gzip in _tte_cache

### Problem

`_tte_cache.py:104-108`. `pickle.load(fh)` is called on a file from disk. Pickle deserialization executes arbitrary code. An attacker who can write to `~/.cache/hermes/tte/` can achieve RCE. The version check at line 109 runs **after** `pickle.load`, so it cannot prevent exploitation.

### Fix

Replace pickle serialization/deserialization with `json`. The file extension changes from `.pkl.gz` to `.json.gz`. Bump `_TTE_CACHE_FORMAT_VER` to `2` so all existing `.pkl.gz` caches are abandoned (users see one slow startup after upgrade).

**Step 1 — bump format version and change extension constant:**
```python
_TTE_CACHE_FORMAT_VER: int = 2   # was 1; bump forces cache invalidation
_TTE_CACHE_EXT = ".json.gz"      # new constant; replaces inline ".pkl.gz"
```

**Step 2 — update `load_tte_frames`:**
```python
def load_tte_frames(key: str) -> list[str] | None:
    if _no_cache():
        return None
    if _CACHE_DISABLED_FOR_RUN.is_set():
        return None
    try:
        path = tte_cache_dir() / f"{key}{_TTE_CACHE_EXT}"
    except Exception:
        _log.debug("tte_cache: load failed (cannot access cache dir)", exc_info=True)
        return None
    try:
        if not path.exists():
            return None
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or data.get("v") != _TTE_CACHE_FORMAT_VER:
            try:
                path.unlink(missing_ok=True)
            except OSError:  # il-ex-1-exempt: race with concurrent delete — ignore
                pass
            return None
        frames = data.get("frames")
        if not isinstance(frames, list) or not frames:
            try:
                path.unlink(missing_ok=True)
            except OSError:  # il-ex-1-exempt: race with concurrent delete — ignore
                pass
            return None
        return [str(f) for f in frames]
    except Exception:
        _log.debug("tte_cache: load failed for key=%s", key, exc_info=True)
        try:
            path.unlink(missing_ok=True)
        except FileNotFoundError:  # il-ex-1-exempt: raced with another process — fine
            pass
        except OSError:
            _log.warning(
                "tte_cache: cannot unlink corrupt cache file %s; disabling cache for this run",
                path, exc_info=True,
            )
            _CACHE_DISABLED_FOR_RUN.set()
        return None
```

**Step 3 — update `save_tte_frames`:** change `gzip.open(path, "wb")` + `pickle.dump` to `gzip.open(path, "wt", encoding="utf-8")` + `json.dump`; use `f"{key}{_TTE_CACHE_EXT}"` for the filename.

**Step 4 — set file permissions on write:** after the `gzip.open` context manager closes, call `path.chmod(0o600)` to restrict the file to owner-only read/write.

**Step 5 — remove unused import:** delete `import pickle` from `_tte_cache.py`. The `gzip` and `json` imports are already present.

**Deletion instruction:** remove the `import pickle` line (line 18 as of audit date).

### Tests (2)

- `test_tte_cache_load_rejects_pickle_payload` — write a valid gzip file containing actual pickle bytes at the expected path; call `load_tte_frames(key)`; assert it returns `None` (json.load raises, caught, returns None) and does not execute any code from the pickle payload.
- `test_tte_cache_round_trip_json` — call `save_tte_frames(key, ["frame1", "frame2"])`; call `load_tte_frames(key)`; assert result equals `["frame1", "frame2"]` and the cache file exists with `.json.gz` extension.

---

## PRF-6 — Delete clipboard_cache.py (dead module)

### Problem

`clipboard_cache.py:19-23`. `write_html` generates filenames using `int(time.time())` (second-resolution), causing collision when called twice within the same second. Additionally, `grep -rn "from .clipboard_cache\|import clipboard_cache" hermes_cli/` returns 0 results — the module has no callers.

### Fix

**Delete `hermes_cli/tui/clipboard_cache.py` entirely.** There are no callers; deletion is safe.

If a caller is discovered before implementation, use `time.time_ns()` for collision-free filenames and route writes through a `safe_write_file` helper consistent with the rest of the codebase.

**Deletion instruction:** remove the file `hermes_cli/tui/clipboard_cache.py`. Check `hermes_cli/tui/__init__.py` for any re-export of `clipboard_cache` and remove it if present.

### Tests (1)

- `test_clipboard_cache_module_absent` — assert that `importlib.util.find_spec("hermes_cli.tui.clipboard_cache")` returns `None` (module is gone).

---

## PRF-7 — Size cap and mtime memo in analyze_complexity

### Problem

`workspace_tracker.py:444-454`. `analyze_complexity` reads and parses every `.py` file passed to it, with no size limit. Large generated files (>512 KiB) cause unnecessary CPU/IO on the event loop thread. No mtime memo means the same file is re-analyzed on every workspace poll.

### Fix

Add an `_analyze_complexity_memo: dict[tuple[str, int], str | None]` instance attribute to the containing class (initialized in `__init__`). At the top of `analyze_complexity`, use a single `stat()` call and short-circuit on both size and memo hit:

```python
def analyze_complexity(path: str) -> str | None:
    if not path.endswith(".py"):
        return None
    try:
        st = Path(path).stat()
    except OSError:
        return None
    if st.st_size > 512 * 1024:
        return None
    key = (path, st.st_mtime_ns)
    cached = self._analyze_complexity_memo.get(key)
    if key in self._analyze_complexity_memo:
        return cached
    # ... existing parse + analysis logic ...
    result = ...   # existing result
    self._analyze_complexity_memo[key] = result
    return result
```

The memo is bounded informally by the number of files in the workspace; no explicit eviction is needed for typical repos. If the memo grows unbounded (pathological repos), cap at 2048 entries by evicting the oldest key when `len(self._analyze_complexity_memo) >= 2048`.

Note: the current `analyze_complexity` at line 444 is a module-level function, not a method. Before implementing, confirm whether it is a method or standalone function; if standalone, the memo must be a module-level dict keyed by `(path, mtime_ns)` with a `functools.lru_cache` alternative being acceptable.

### Tests (2)

- `test_analyze_complexity_skips_large_file` — create a temp `.py` file with `st_size > 512*1024` (patch `stat`); assert `analyze_complexity` returns `None` without calling `ast.parse`.
- `test_analyze_complexity_mtime_memo_hit` — call `analyze_complexity` twice on the same path with the same mtime; assert `ast.parse` is called only once (via mock).

---

## PRF-8 — Event-loop sha256 in theme_manager._is_changed

### Problem

`theme_manager.py:681-699`. `_is_changed` is called from `check_for_changes()` on the event loop (via `set_interval`). When `st_mtime_ns == self._source_mtime_ns`, the fallback path reads the full file and computes `sha256` on the event loop, blocking the UI for large TCSS files.

### Fix

Move the sha256 fallback out of the event-loop path. The current `check_for_changes()` calls `self._is_changed(self._source_path)`, which computes sha256 when mtime is unchanged on the same tick. Replace this call with an inline mtime-only check so no file read occurs on the event loop when mtime is equal.

```python
def check_for_changes(self) -> bool:
    """Poll source mtime only (event-loop safe). Returns True if a reload was triggered."""
    if self._source_path is None:
        return False
    try:
        stat = self._source_path.stat()
    except OSError:  # il-ex-1-exempt: swallow
        return False
    if stat.st_mtime_ns == self._source_mtime_ns:
        return False   # mtime equal — no sha256 on the event loop
    # mtime changed → update stored mtime, then reload
    self._source_mtime_ns = stat.st_mtime_ns
    try:
        self._load_path(self._source_path)
        self.apply()
        return True
    except Exception:
        _log.warning("[THEME] hot-reload failed", exc_info=True)
        return False
```

The sha256 same-tick fallback in `_is_changed` is retained for `_watch_loop` use only (background thread where blocking is acceptable). `_is_changed` is no longer called from `check_for_changes`.

### Behavior table

| caller | mtime changed | digest changed | Action |
|--------|---------------|----------------|--------|
| `check_for_changes` (event loop) | no | any | return False immediately (no sha256) |
| `check_for_changes` (event loop) | yes | — | call `_load_path()` + `apply()`; return True |
| `_watch_loop` (background) | no | yes | call `_apply_hot_reload_payload` via `_is_changed` |
| `_watch_loop` (background) | yes | — | call `_apply_hot_reload_payload` via `_is_changed` |

### Tests (1)

- `test_check_for_changes_no_sha256_on_equal_mtime` — patch `hashlib.sha256`; set up `_source_mtime_ns` equal to the stat result; call `check_for_changes()`; assert `hashlib.sha256` is not called.

---

## PRF-9 — Cache shutil.which in desktop_notify

### Problem

`desktop_notify.py:78-114`. `shutil.which("osascript")`, `shutil.which("notify-send")`, `shutil.which("canberra-gtk-play")`, and `shutil.which("paplay")` are called on every notification. `shutil.which` is a filesystem scan; for `notify-send` and `canberra-gtk-play` it runs on every message that triggers a notification.

### Fix

Add a module-level `lru_cache`-backed helper at the top of `desktop_notify.py`:

```python
@functools.lru_cache(maxsize=8)
def _which(cmd: str) -> str | None:
    return shutil.which(cmd)
```

Replace all `shutil.which(...)` calls in `_notify_macos`, `_notify_linux`, and `_play_linux_sound` with `_which(...)`.

Add `import functools` if not already present.

### Tests (1)

- `test_which_cached` — patch `shutil.which`; call `_which("notify-send")` twice; assert `shutil.which` is called exactly once.

---

## PRF-10 — Public reset_kitty_caps for terminal swap

### Problem

`kitty_graphics.py:95-108`. `_caps: GraphicsCap | None = None` is set once on first `get_caps()` call. After a terminal swap (e.g. SIGCONT after background/foreground) the terminal may have different graphics capabilities, but `get_caps()` returns the cached stale value for the lifetime of the process. The existing `_reset_caps()` function is marked test-only.

### Fix

1. Rename `_reset_caps()` to `reset_kitty_caps()` (remove the leading underscore to make it the public API). Update the docstring to remove "Test-only".
2. Add a call to `reset_kitty_caps()` in `HermesApp.on_resize` (or the SIGCONT handler if one exists). If no SIGCONT handler exists, add one via `signal.signal(signal.SIGCONT, ...)` in `HermesApp.__init__` or `on_mount`; the handler should call `self.call_from_thread(reset_kitty_caps)` (or `call_later` if already on the event loop).
3. Update any existing test references from `_reset_caps` to `reset_kitty_caps`.

**Caller audit:** grep `hermes_cli/` for `_reset_caps` before renaming; update all call sites. Expected: only test files.

### Tests (1)

- `test_reset_kitty_caps_clears_cache` — call `get_caps()` to populate `_caps`; call `reset_kitty_caps()`; assert `_caps is None` (module-level, via `kitty_graphics._caps`).

---

## PRF-11 — Log on_resolve exceptions in InterruptOverlay

### Problem

`overlays/interrupt.py:439-443`. When `payload.on_resolve(value)` raises, the exception is caught and silently swallowed with `pass`. The caller that registered `on_resolve` has no way to know the callback failed; this can cause silent hangs or incorrect state.

Current code:
```python
try:
    payload.on_resolve(value if value is not None else "")
except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
    pass
```

The `il-ex-1-exempt` tag is present but the exception is genuinely not silent from a logging standpoint — it should emit a log. The ILEX-1 gate allows tagged swallows, but the intent of `il-ex-1-exempt` is that the swallow is *documented as correct*. Here it is not correct: the caller may hang.

### Fix

Replace the silent swallow with a logged exception. Keep `il-ex-1-exempt` tag since re-raising from teardown would crash the overlay, but add `_log.exception(...)`:

```python
try:
    payload.on_resolve(value if value is not None else "")
except Exception:  # il-ex-1-exempt: teardown; re-raise would crash overlay — log and continue
    _log.exception(
        "InterruptOverlay: on_resolve(%r) raised — callback registered by caller may leave state inconsistent",
        payload.kind,
    )
```

Verify `_log = logging.getLogger(__name__)` is present in `overlays/interrupt.py` (it should be; confirm before implementing).

### Tests (1)

- `test_on_resolve_exception_is_logged` — create a payload whose `on_resolve` raises `ValueError`; call `_teardown_current(resolve=True, value="x")` on a stub overlay; assert `_log.exception` was called with a message containing "on_resolve".

---

## PRF-12 — Memo importlib.import_module calls in tte_runner

### Problem

`tte_runner.py:129,145,318,332,375,386`. `importlib.import_module(...)` is called on every animation run. `importlib.import_module` acquires the import lock and checks `sys.modules`; while it is not as expensive as a full import, calling it at 6+ sites per run is unnecessary.

### Fix

Add a module-level memo dict and a single accessor:

```python
# tte_runner.py — module level
import types as _types

_TTE_MODS: dict[str, _types.ModuleType] = {}

def _get_tte_module(name: str) -> _types.ModuleType:
    """Import and cache TTE module by dotted name."""
    mod = _TTE_MODS.get(name)
    if mod is None:
        mod = importlib.import_module(name)
        _TTE_MODS[name] = mod
    return mod
```

Replace all `importlib.import_module(name)` call sites in `tte_runner.py` with `_get_tte_module(name)`. The existing `ImportError` handler at line 131 wraps the first `import_module` call — keep the try/except around `_get_tte_module` at that site; the memo is only populated on success, so a failed import does not poison the cache.

**All sites to update:** lines 129, 145, 318, 332, 375, 386 (as of audit date; verify against current file before implementing).

### Tests (2)

- `test_get_tte_module_caches_result` — patch `importlib.import_module` to return a sentinel; call `_get_tte_module("foo")` twice; assert `importlib.import_module` is called exactly once.
- `test_get_tte_module_failed_import_not_cached` — patch `importlib.import_module` to raise `ImportError`; call `_get_tte_module("foo")` in a try/except; call again; assert `importlib.import_module` is called twice (failure is not cached).

---

## PRF-13 — Tag remove_class swallow in pop_modal

### Problem

`app.py:686-687`. In `pop_modal`, the `remove_class("--modal-suppressed")` call is wrapped in `except Exception:` with a `logger.debug(...)` log but no `il-ex-1-exempt` tag. The ILEX-1 invariant gate requires every `except Exception:` block that swallows to be tagged.

Current code (approximate):
```python
except Exception:
    logger.debug("pop_modal: failed to clear predecessor suppression", exc_info=True)
```

### Fix

Add the `il-ex-1-exempt` tag as a comment on the `except` line:

```python
except Exception:  # il-ex-1-exempt: best-effort CSS class removal on predecessor overlay
    logger.debug("pop_modal: failed to clear predecessor suppression", exc_info=True)
```

### Tests (1)

- `test_pop_modal_exempt_tag_present` — AST-parse `app.py`; locate the `except Exception` block inside `pop_modal`; assert the comment text contains `il-ex-1-exempt`.

---

## PRF-14 — Cancel check before final post_message in path_search

### Problem

`path_search.py:169,177`. The cancel check at line 147 is inside the `for dirpath` loop (directory granularity). After the loop exits, `post_message(self.Batch(..., final=True))` at line 177 can still fire after the worker was cancelled. Similarly, the mid-loop batch `post_message` at line 169 does not re-check cancellation after the buffer fills.

### Fix

Add cancellation checks immediately before each `post_message` call:

```python
# Before line 169 (mid-loop batch):
if worker.is_cancelled:
    return
self.post_message(self.Batch(query, buf, final=False))

# Before line 177 (final batch):
if worker.is_cancelled:
    return
self.post_message(self.Batch(query, buf, final=True))
```

### Tests (1)

- `test_path_search_no_post_message_after_cancel` — mock `worker.is_cancelled` to return `True` after the loop; assert `self.post_message` is not called for the final batch.

---

## PRF-15 — Clear _rgb_cached on skin reload

### Problem

`animation.py:106`. `_rgb_cached` is an `@functools.lru_cache(maxsize=256)` function. When the user reloads the skin, hex color strings in the cache map to the old skin's colors. New renders correctly use new hex values as keys, but if a color token produces the same hex string for two skins, the stale entry may be returned.

The actual risk is narrow (the cache key is the hex string itself, so if the hex changes, the old entry is not hit), but clearing on reload is cheap insurance and consistent with the pattern established in LIFE-V2.

### Fix

In `theme_manager.py`, add the cache clear to the two reload paths. There is no single shared `_reload` helper; the two paths are:

1. `check_for_changes` (event-loop path) — after `self._load_path(...)` + `self.apply()`.
2. `_apply_hot_reload_payload` (background-watcher path) — after updating `self._css_vars` and calling `self._app.refresh_css()`.

In both locations, add:

```python
from hermes_cli.tui import animation as _animation
_animation._rgb_cached.cache_clear()
```

Alternatively, add the clear inside `ThemeManager.apply()` if it is the single choke-point for `refresh_css()` calls. Verify that `apply()` is always called in both reload paths before placing the clear there.

Note: `_color_utils.py` has no LRU caches of its own; it is not in scope for this fix.

### Tests (1)

- `test_rgb_cached_cleared_on_skin_reload` — populate `animation._rgb_cached` with a test call; trigger the skin reload path in `ThemeManager`; assert `animation._rgb_cached.cache_info().currsize == 0`.

---

## PRF-16 — gc_geo_cache: short-circuit + call from save_geo

### Problem

`_banner_geo_cache.py:100-109`. `gc_geo_cache` calls `sorted(..., key=lambda p: p.stat().st_mtime)` on every invocation, which stats every file in the dir. It is never called from `save_geo`, so it only runs if a caller explicitly invokes it (none do currently).

### Fix

1. Add a short-circuit inside `gc_geo_cache` when the file count is at or below the cap:

```python
def gc_geo_cache(cap: int = 20) -> None:
    if cap <= 0:
        return
    try:
        files = list(geo_cache_dir().glob("*.json"))
        if len(files) <= cap:          # ← new short-circuit; skip stat-sort
            return
        files.sort(key=lambda p: p.stat().st_mtime)
        for old in files[:-cap]:
            old.unlink(missing_ok=True)
    except Exception:
        _log.debug("banner geo gc failed", exc_info=True)
```

2. Call `gc_geo_cache()` at the end of `save_geo`:

```python
def save_geo(key: str, geo: dict[str, int | None]) -> None:
    if is_cache_disabled():
        return
    try:
        p = geo_cache_dir() / f"{key}.json"
        payload = {k: v for k, v in geo.items() if v is not None}
        p.write_text(json.dumps({**payload, "_v": _GEO_CACHE_FORMAT_VER}))
    except Exception:
        _log.debug("banner geo cache save failed", exc_info=True)
    gc_geo_cache()    # ← add this line; runs after save, short-circuits if under cap
```

### Tests (2)

- `test_gc_geo_cache_short_circuits_below_cap` — create 5 `.json` files in a temp dir; call `gc_geo_cache(cap=20)`; assert no files are deleted and `stat()` is not called (patch `Path.stat`).
- `test_gc_geo_cache_deletes_oldest_when_over_cap` — create 25 `.json` files; call `gc_geo_cache(cap=20)`; assert 5 files deleted (the oldest by mtime).

---

## PRF-17 — Coalesce OSC52 truncation warnings

### Problem

`osc52.py:60-65`. When `copy_to_clipboard` is called repeatedly with oversized payloads (e.g. during streaming output), a WARNING is logged on every call. On a busy session this can flood the log.

### Fix

Add module-level coalescing state:

```python
import time as _time

_last_truncate_warn_at: float = 0.0
_TRUNCATE_WARN_INTERVAL_S: float = 30.0
```

In `copy_to_clipboard`, replace the unconditional `_log.warning(...)` with a coalesced version:

```python
if truncated:
    global _last_truncate_warn_at
    now = _time.time()
    if now - _last_truncate_warn_at >= _TRUNCATE_WARN_INTERVAL_S:
        _last_truncate_warn_at = now
        _log.warning(
            "OSC 52 payload truncated: %d bytes → %d (terminal base64 cap)",
            len(input_bytes),
            _MAX_RAW_BYTES,
        )
```

Note: `time` is not currently imported at the top of `osc52.py` (verify); add `import time` if absent. The `_time` alias avoids shadowing the stdlib name.

### Tests (1)

- `test_osc52_truncation_warning_coalesced` — patch `time.time` to return 0.0 on first call and 10.0 on second; call `copy_to_clipboard` twice with oversized payloads; assert `_log.warning` is called only once (second call is within the 30s window).

---

## 3. Scope (in)

~12 files:
- `services/sessions.py`
- `_banner_data_cache.py`
- `sdf_morph.py` (clear call site only)
- `drawbraille_overlay.py` (clear call site)
- `animation.py`
- `_tte_cache.py`
- `clipboard_cache.py` (deleted)
- `workspace_tracker.py`
- `theme_manager.py`
- `desktop_notify.py`
- `kitty_graphics.py`
- `overlays/interrupt.py`
- `tte_runner.py`
- `app.py`
- `path_search.py`
- `_banner_geo_cache.py`
- `osc52.py`

---

## 4. Implementation order

1. **PRF-6** first — delete `clipboard_cache.py`; no dependencies.
2. **PRF-5** — replace pickle; requires bumping `_TTE_CACHE_FORMAT_VER` (done atomically with the json switch). Do before PRF-7/PRF-9 etc. to unblock cache invalidation.
3. **PRF-13** — tag-only change; zero risk.
4. **PRF-1** — mtime guard; isolated to `sessions.py`.
5. **PRF-2** — fingerprint walk; isolated to `_banner_data_cache.py`.
6. **PRF-3** — noise grid clear; small addition to existing handlers.
7. **PRF-4** — sine table; changes return type from list→tuple; audit callers first.
8. **PRF-11** — log on_resolve; isolated to `interrupt.py`.
9. **PRF-12** — TTE module memo; audit all 6 call sites before replacing.
10. **PRF-7**, **PRF-8**, **PRF-9**, **PRF-10**, **PRF-14**, **PRF-15**, **PRF-16**, **PRF-17** — remaining LOW items; independent; can be done in any order.

---

## 5. Invariant gates

`TestILPRF1` — assert all of the following in `tests/tui/test_perf_and_io.py`:

1. **No `pickle.load` / `pickle.loads` in `hermes_cli/tui/`** outside test files. AST-walk all `.py` files; assert zero `pickle.load` / `pickle.loads` call nodes.
2. **No `import pickle` in `hermes_cli/tui/_tte_cache.py`** after PRF-5 is applied.
3. **`clipboard_cache.py` absent** — `importlib.util.find_spec("hermes_cli.tui.clipboard_cache")` returns `None`.
4. **Every `except Exception:` in `app.py:pop_modal` is tagged `il-ex-1-exempt`** — AST check on the `pop_modal` function body.

---

## 6. Test file layout

```python
# tests/tui/test_perf_and_io.py

class TestPRF1SessionMtimeGuard:        # 2 tests
    ...

class TestPRF2BannerFingerprint:        # 2 tests
    ...

class TestPRF3NoiseGridClear:           # 1 test
    ...

class TestPRF4SineTableBound:           # 2 tests
    ...

class TestPRF5TteCacheJsonReplacement:  # 2 tests
    ...

class TestPRF6ClipboardCacheDeleted:    # 1 test
    ...

class TestPRF7ComplexityMemo:           # 2 tests
    ...

class TestPRF8ThemeMtimeOnly:           # 1 test
    ...

class TestPRF9WhichCache:               # 1 test
    ...

class TestPRF10KittyCapsReset:          # 1 test
    ...

class TestPRF11OnResolveLogged:         # 1 test
    ...

class TestPRF12TteModuleMemo:           # 2 tests
    ...

class TestPRF13PopModalExemptTag:       # 1 test
    ...

class TestPRF14PathSearchCancel:        # 1 test
    ...

class TestPRF15RgbCacheClear:           # 1 test
    ...

class TestPRF16GeoCacheGc:              # 2 tests
    ...

class TestPRF17Osc52WarnCoalesce:       # 1 test
    ...

class TestILPRF1:                       # 4 invariant assertions
    ...

# Total: 26 tests (22 functional + 4 invariant)
```

All tests use targeted mocks (`unittest.mock.patch`, `MagicMock(spec=...)`, `types.SimpleNamespace`). No full app runs unless a widget requires a mounted DOM (none of these do).

---

## 7. Risks

- **PRF-2** walk depth = 1; if a user has deeply-nested skills, SKILL.md content edits at deeper levels are not detected. Acceptable — convention is `<root>/<name>/SKILL.md`.
- **PRF-5** changes cache format (version 1 → 2); all existing `.pkl.gz` TTE caches are abandoned. Users see one slow startup after upgrade. Documented in §8.
- **PRF-4** period cap at 2048 changes the return value for any caller passing `period > 2048`. If a legitimate caller needs a table longer than 2048, the cap is incorrect. Audit callers before implementing; the current codebase has no such caller.

---

## 8. Cache invalidation

`rm -rf ~/.cache/hermes/tte` after landing (PRF-5 format change; `.pkl.gz` files are inert but stale).

---

## 9. Acceptance

- 22 functional tests pass.
- 4 ILPRF-1 invariant assertions pass.
- `clipboard_cache.py` deleted.
- No `pickle.load` / `import pickle` in `hermes_cli/tui/_tte_cache.py`.
- PRF-4 caller audit completed; no caller uses `len(result)` expecting > 2048.
