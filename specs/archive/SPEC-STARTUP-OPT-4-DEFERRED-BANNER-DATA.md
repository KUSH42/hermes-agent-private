# Startup Optimization — Deferred Banner Data + Disk Cache

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** ~3 s blocking gap between static banner paint and TTE animation start.
The remaining bottleneck after OPT-1/OPT-2/OPT-3: `_render_startup_banner_text`
on the prelaunch worker calls `check_tool_availability` (subprocess forks),
`get_mcp_status` (potential network/IPC), and `get_available_skills`
(filesystem scan) — none of which need to be on the critical path.
**Test file:** `tests/tui/test_startup_banner_data_cache.py`
**Estimated tests:** 24

---

## Summary

The slow inputs to `build_welcome_banner` — `unavailable_toolsets`,
`mcp_status`, `skills_by_category` — are stable on human timescales (toolset
env vars, MCP server config, and installed skills change rarely).  Cache them
to disk on a 24 h TTL.  On startup, `build_welcome_banner` loads the cached
values in ~1 ms and skips the slow live calls.  A daemon thread refreshes the
cache after the TTE animation has started, so the next startup uses fresh
data.  First-ever startup (cache cold) renders the banner with empty defaults
fast, kicks off the same refresh, and both the displayed banner AND the cache
catch up after animation completes.

This converts a 3 s blocking critical-path render into a sub-100 ms one for
all repeat startups, with no loss of correctness — staleness is bounded by
the 24 h TTL and the user can purge with `HERMES_NO_CACHE=1` or a manual
delete of `~/.cache/hermes/banner_data/`.

---

## OPT4-H1 — On-disk cache for slow banner inputs

### Problem

Field log on a warm-cache startup (TTE frame cache and banner geo cache both
hit):

```
PRELAUNCH: width ready t=570ms
TTE: cache hit ... (deferred to post-ensure)
PLAY-TTE: join done +300ms was_alive=True now_alive=True
PRELAUNCH: ensure_artefacts done t=3091ms              ← worker
PLAY-TTE: ensure done +2179ms template=set             ← main thread (race)
```

Both threads spend ~2-3 s in `_render_startup_banner_text`, dominated by:

- `check_tool_availability(quiet=True)` — runs ~30 toolset `check_fn`s
  (`subprocess.run([docker, version, ...], timeout=5)` etc.)  Parallelized in
  `tools/registry.py:507` (commit `110efac40`) but still bounded below by the
  slowest single check.
- `get_mcp_status()` — queries each registered MCP server.
- `get_available_skills()` — scans `~/.hermes/skills` and bundled skills dir.

None of these change between successive `hermes` invocations on the same
machine.  Caching them eliminates them from the critical path entirely.

### Fix

**New module `hermes_cli/tui/_banner_data_cache.py`** (mirrors the existing
`_banner_geo_cache.py` and `_tte_cache.py` pattern):

```python
# format_ver = 1
# key = SHA-1[:12] of (format_ver, sys.executable, hermes-agent install path)
# file = ~/.cache/hermes/banner_data/<key>.json
# {
#   "_v": 1,
#   "_ts": <unix epoch>,
#   "unavailable_toolsets": [...],
#   "mcp_status": [...],
#   "skills_by_category": {...},
# }
```

Public API:

- `is_cache_disabled() -> bool` — honour `HERMES_NO_CACHE`.
- `banner_data_cache_dir() -> Path` — `XDG_CACHE_HOME` aware.
  (Mirrors `geo_cache_dir()` / `tte_cache_dir()` naming convention.)
- `banner_data_cache_key() -> str` — SHA-1[:12] of `(format_ver,
  sys.executable, install_path)` where
  `install_path = str(Path(__file__).resolve().parent)`
  (the `hermes_cli/tui/` directory).  Toolset enable/disable changes the
  inputs to the live calls but does not change the cache *key*; staleness is
  bounded by the 24 h TTL.  Test: patch `__file__` on the module to a
  different value → key changes.
- `load_banner_data() -> dict | None` — None on miss, stale, or
  `is_cache_disabled()`.
- `save_banner_data(unavailable_toolsets, mcp_status, skills_by_category) -> None`
  — atomic write via `.tmp + replace`.  If the process is killed between
  write and rename, the `.tmp` file is orphaned; a `gc_banner_data_cache()`
  helper (analogous to `gc_geo_cache()` / `gc_tte_cache()`) deletes `.tmp`
  files older than `_DEFAULT_TTL` on a daemon thread scheduled from
  `schedule_refresh()`.  `load_banner_data()` ignores `.tmp` files entirely.
- `schedule_refresh() -> None` — daemon thread `hermes-banner-data-refresh`
  that runs the live calls and writes the cache.  Thread-safe guard: a
  module-level `threading.Event` (`_refresh_started`) prevents duplicate
  threads; second and subsequent calls within the same process are no-ops.
  Implementation:
  ```python
  _refresh_started = threading.Event()
  def schedule_refresh() -> None:
      if is_cache_disabled() or _refresh_started.is_set():
          return
      _refresh_started.set()
      t = threading.Thread(target=_do_refresh, daemon=True,
                           name="hermes-banner-data-refresh")
      t.start()
  ```

`_do_refresh()` (private, called only from the daemon thread) runs the live
calls and writes the cache:

```python
def _do_refresh() -> None:
    try:
        _, unavailable_toolsets = check_tool_availability(quiet=True)
    except Exception:
        _log.exception("_do_refresh: check_tool_availability failed")
        unavailable_toolsets = []
    try:
        mcp_status = get_mcp_status()
    except Exception:
        # EH-OK: MCP status is cosmetic; cache write continues
        _log.debug("_do_refresh: get_mcp_status failed", exc_info=True)
        mcp_status = []
    try:
        skills_by_category = get_available_skills()
    except Exception:
        _log.exception("_do_refresh: get_available_skills failed")
        skills_by_category = {}
    save_banner_data(unavailable_toolsets, mcp_status, skills_by_category)
    gc_banner_data_cache()
```

TTL = 24 h (`_DEFAULT_TTL = 24 * 60 * 60`).

**`hermes_cli/banner.py:build_welcome_banner` — consume cache on hit**:

Replace the unconditional live calls:

```python
_, unavailable_toolsets = check_tool_availability(quiet=True)
...
mcp_status = get_mcp_status()
...
skills_by_category = get_available_skills()
```

with:

```python
from hermes_cli.tui._banner_data_cache import load_banner_data as _load_banner_data
_cached = _load_banner_data()

if _cached is not None:
    unavailable_toolsets = _cached.get("unavailable_toolsets") or []
    mcp_status = _cached.get("mcp_status") or []
    skills_by_category = _cached.get("skills_by_category") or {}
else:
    try:
        _, unavailable_toolsets = check_tool_availability(quiet=True)
    except Exception:
        logger.exception("check_tool_availability failed in live banner path")
        unavailable_toolsets = []
    try:
        mcp_status = get_mcp_status()
    except Exception:
        # EH-OK: MCP status is cosmetic; banner renders safely with mcp_status=[]
        logger.debug("get_mcp_status failed", exc_info=True)
        mcp_status = []
    try:
        skills_by_category = get_available_skills()
    except Exception:
        logger.exception("get_available_skills failed in live banner path")
        skills_by_category = {}
```

The live-call fallback is reached only on cold cache (first ever startup,
24 h+ since last startup, or `HERMES_NO_CACHE=1`).

The `schedule_refresh()` call is wired in **OPT4-H3** (see below), not here.
H1 only defines the cache module and flips `build_welcome_banner` to consume it.

### Behavior table

| Scenario                                | Cache state | Banner inputs source        | Critical path  |
|-----------------------------------------|-------------|------------------------------|----------------|
| First ever startup                      | cold        | live (slow ~3 s)             | slow (one-off) |
| Repeat startup, <24 h since last        | hit         | cached (~1 ms load)          | fast (<100 ms) |
| Repeat startup, >24 h since last        | stale       | live (slow ~3 s)             | slow           |
| `HERMES_NO_CACHE=1` set                 | disabled    | live every time              | slow           |
| Cache file corrupted / version mismatch | miss        | live + rewrite cache         | slow (one-off) |
| Refresh thread fails                    | unchanged   | next startup uses old cache  | unchanged      |
| MCP server count changes                | hit (stale) | shows old count for ≤ 24 h   | fast, eventually consistent |
| User installs new skill                 | hit (stale) | banner shows old count for ≤ 24 h | fast |
| Toolset env var added (e.g. DOCKER_HOST) | hit (stale) | toolset still shown unavailable for ≤ 24 h | fast |

### Tests (16)

**TestBannerDataCache (9)**
- `test_save_then_load_roundtrip` — write a payload, read it back, fields match.
- `test_load_returns_none_on_missing_file` — empty cache dir → None.
- `test_load_returns_none_when_stale` — _ts older than TTL → None.
- `test_load_returns_none_on_format_version_mismatch` — `_v=99` → None.
- `test_save_atomic_via_tmp_rename` — kill mid-write does not leave partial; assert `.tmp` not visible after.
- `test_load_disabled_via_env` — `HERMES_NO_CACHE=1` → load returns None even when file exists.
- `test_save_disabled_via_env` — `HERMES_NO_CACHE=1` → save no-op.
- `test_cache_key_stable_across_calls` — `banner_data_cache_key()` returns same value twice.
- `test_cache_key_depends_on_install_path` — patch `__file__` to a different path → key changes.

**TestBuildWelcomeBannerWithCache (7)**
- `test_build_welcome_uses_cached_data_when_available` — pre-populate cache; assert that `check_tool_availability`, `get_mcp_status`, AND `get_available_skills` are all NOT called during render.
- `test_build_welcome_falls_back_to_live_on_cache_miss` — empty cache; assert `check_tool_availability`, `get_mcp_status`, `get_available_skills` ARE called.
- `test_build_welcome_uses_live_when_cache_disabled` — `HERMES_NO_CACHE=1` → live calls fire.
- `test_build_welcome_swallows_check_tool_availability_exception` — live `check_tool_availability` raises → `unavailable_toolsets` falls back to `[]`; render does not crash.
- `test_build_welcome_swallows_get_mcp_status_exception_in_live_path` — live `get_mcp_status` raises → `mcp_status` falls back to `[]`; render does not crash.
- `test_build_welcome_swallows_get_available_skills_exception` — live `get_available_skills` raises → `skills_by_category` falls back to `{}`; render does not crash.
- `test_build_welcome_treats_corrupted_cache_as_miss` — write `{ malformed json` → `load_banner_data()` returns None → live calls fire.

---

## OPT4-H2 — Concurrency: prelaunch worker vs TUI startup display

### Problem

Even with the data cache in place, two threads still call
`_ensure_startup_banner_artefacts` racing each other:

1. The prelaunch worker started by `_start_prelaunch_banner_worker()`
   (`cli.py:5457`).
2. The `_tui_startup_display` daemon thread started by `HermesApp.on_mount()`,
   reaching `_play_tte_in_output_panel` → join → `_ensure_startup_banner_artefacts`.

Both threads see `self._startup_banner_template is None` and start
`_build_startup_banner_template(plain_hero)` concurrently.  After OPT4-H1
each call is ~50 ms, so the race is no longer expensive — but it is still
wasted work and the second thread to finish overwrites the first thread's
result, which is harmless but ugly.

### Fix

Replace the `if self._startup_banner_template is None: ...` guard in
`HermesCLI._ensure_startup_banner_artefacts` (`cli.py:4797`) with an
event-based barrier:

```python
def _ensure_startup_banner_artefacts(self, plain_hero: str) -> None:
    # Fast path: already built.
    if self._startup_banner_template is not None:
        return
    # Initialise / claim the event under self._artefacts_lock.
    with self._artefacts_lock:
        if self._startup_banner_template is not None:
            return  # double-check: another thread won the race
        if self._artefacts_built_event is None:
            # First caller — claim the build.
            self._artefacts_built_event = threading.Event()
            claimed = True
        else:
            claimed = False
    if claimed:
        try:
            result = self._build_startup_banner_template(plain_hero)
            self._startup_banner_template = result if result is not None else _TEMPLATE_FAILED
            if (
                self._startup_banner_static is None
                and self._startup_banner_template is _TEMPLATE_FAILED
            ):
                self._startup_banner_static = self._render_startup_banner_text(print_hero=True)
        except Exception:
            # If build raises, guarantee template is never left as None so that
            # waiters don't race again.  Static fallback fires if no static yet.
            logger.exception("_build_startup_banner_template raised; using static fallback")
            self._startup_banner_template = _TEMPLATE_FAILED
            if self._startup_banner_static is None:
                self._startup_banner_static = self._render_startup_banner_text(print_hero=True)
        finally:
            self._artefacts_built_event.set()
    else:
        # Wait for the claiming thread.  After this returns, template is either
        # a dict (success) or _TEMPLATE_FAILED (build failed); never None.
        self._artefacts_built_event.wait(timeout=10.0)
```

Add `self._artefacts_lock = threading.Lock()` and
`self._artefacts_built_event: threading.Event | None = None` to the same
`__init__` block where the existing artefacts state lives (`cli.py:2651`).

`_TEMPLATE_FAILED` is the module-level sentinel `object()` defined at
`cli.py:201`; it signals that `_build_startup_banner_template` returned None
or raised, allowing downstream code to distinguish "not yet built" (None)
from "build attempted but failed" (_TEMPLATE_FAILED).

### Tests (4)

- `test_ensure_artefacts_event_signals_completion` — first call sets the
  event; second call waits and returns once event fires.
- `test_ensure_artefacts_no_double_build` — two threads enter concurrently;
  `_build_startup_banner_template` is called exactly once.
- `test_ensure_artefacts_third_caller_uses_cached_template` — after first
  call completes, a third call hits the fast path (template not None) and
  does not touch the event.
- `test_ensure_artefacts_build_exception_releases_waiters` — claiming
  thread raises during build; second caller does not deadlock.

---

## OPT4-H3 — Background refresh of banner data after animation

### Problem

The cache will go stale within 24 h.  Without a refresh trigger, every 25th
hour startup would re-pay the ~3 s cost.  We want the refresh to happen on
*every* startup (so the cache is always fresh for the next), but **not on the
critical path**.

### Fix

In `cli.py:HermesCLI.run_tui` (or wherever `_start_prelaunch_banner_worker`
is invoked, before `_tui_app.run()`), call `schedule_refresh()`:

```python
self._start_prelaunch_banner_worker()
from hermes_cli.tui._banner_data_cache import schedule_refresh
schedule_refresh()  # writes the cache for next startup; off the critical path
_tui_app.run()
```

The refresh runs in a daemon thread so it does not block process exit.  It
runs `check_tool_availability` (parallelized — see commit `110efac40`),
`get_mcp_status`, `get_available_skills`, and writes the cache file.

If hermes is shut down before the refresh completes, the cache simply isn't
updated this time — next startup will load whatever was there before, refresh
again, and so on.  No deadlock, no orphaned state.

### Tests (4)

- `test_schedule_refresh_runs_daemon_thread` — mock all three live calls
  (`check_tool_availability`, `get_mcp_status`, `get_available_skills`) to
  return known values; verify daemon thread starts and `save_banner_data()` is
  called with those exact values.
- `test_schedule_refresh_called_in_run_tui` — patch `schedule_refresh`;
  invoke `run_tui` (with full mocking); assert called exactly once.
- `test_schedule_refresh_thread_writes_cache` — mock the live calls to
  return known values; trigger `schedule_refresh()`; wait for the daemon
  thread; assert the cache file contains the mocked values.
- `test_schedule_refresh_swallows_live_call_failures` — make
  `get_mcp_status` raise; `schedule_refresh()` does not propagate;
  cache write proceeds with `mcp_status=[]`.

---

## Implementation order

1. **OPT4-H1** first — defines the cache module + flips `build_welcome_banner`
   to use it.  Covers the bulk of the latency win.
2. **OPT4-H3** second — wires `schedule_refresh()` into `run_tui` so the
   cache stays fresh.  Without H3, only the first startup-with-config gets
   slow; without H1, H3 has nothing to feed.
3. **OPT4-H2** third — concurrency clean-up.  Not user-visible after H1
   (each call is fast) but prevents wasted CPU and a small race.

---

## Dependencies / interactions

- OPT-1 (parallel TTE producer), OPT-2 (prelaunch worker + pre-produce TTE
  frames), OPT-3 (banner geo cache) are independent and remain in force.
- OPT-4 stacks on top of OPT-2: the prelaunch worker still calls
  `_ensure_startup_banner_artefacts`, but now that call returns in <100 ms
  on cache hit instead of ~3 s.
- The 30 s TTL `_check_fn_cached` and the parallel `check_tool_availability`
  pool from commit `110efac40` are unaffected — they apply to the
  refresh-thread's live calls (still nice to have), not the critical path.
- `HERMES_NO_CACHE=1` already disables the TTE frame cache and the geo
  cache; it now also disables the banner data cache, keeping a single
  user-facing knob for "always render fresh."

---

## Test file layout

```python
# tests/tui/test_startup_banner_data_cache.py

class TestBannerDataCache:                # 9 tests
    ...

class TestBuildWelcomeBannerWithCache:    # 7 tests
    ...

class TestEnsureArtefactsEventBarrier:    # 4 tests
    ...

class TestScheduleRefresh:                # 4 tests
    ...

# Total: 24 tests
```

All tests use `tmp_path` for the cache dir (via `monkeypatch.setenv` on
`XDG_CACHE_HOME`) and `MagicMock` for the live banner-data calls.  No
Textual app instantiation required.
