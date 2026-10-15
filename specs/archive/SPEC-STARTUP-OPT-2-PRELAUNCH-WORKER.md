# Startup Optimization — Pre-launch Startup Worker

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** startup latency from blocking `build_welcome_banner()` call on TUI startup path
**Test file:** `tests/tui/test_startup_prelaunch.py`
**Estimated tests:** 18

---

## Summary

`_tui_startup_display()` runs in a daemon thread started from `HermesApp.on_mount()`.
By that point the TUI event loop is already running and the user is staring at a
blank OutputPanel. The bulk of the latency before the first animation frame is
`_render_startup_banner_text()` → `build_welcome_banner()` which calls
`get_tool_definitions()` and `check_tool_availability()` — the same information
already loaded before `HermesApp.run()` is called in `cli.py:14762`.

This spec starts a pre-launch worker thread immediately after `_HApp` is
constructed (before `app.run()`). The worker pre-renders the banner template and
warms the TTE frame list into instance vars. When `_tui_startup_display` fires
from `on_mount`, it joins the worker (with a short timeout) and uses the
pre-rendered artefacts directly, skipping the expensive render entirely.

---

## OPT2-H1 — Pre-launch worker thread for banner artefacts

### Problem

Timeline on current path (time zero = `app.run()` called):

```
t=0      HermesApp constructed, app.run() begins
t≈0.05   on_mount fires → starts daemon thread for _tui_startup_display
t≈0.05   STARTUP_BANNER_READY set (widget mounted)
t≈0.05   OUTPUT_PANEL_WIDTH_READY set (first resize)
t≈0.08   _tui_startup_display: _ensure_startup_banner_artefacts() starts
t≈0.8    _ensure_startup_banner_artefacts() done  ← 720ms of idle wait for user
t≈0.8    TTE producer starts / pre-flight painted
t≈0.8+   First animation frame visible
```

All information needed for `_ensure_startup_banner_artefacts()` is available at
`t=0`: skin, model, enabled_toolsets, session_id, cwd, terminal size. There is
no reason to wait until `on_mount`.

### Fix

**New method `_start_prelaunch_banner_worker()`** (added to `HermesCLI`):

```python
def _start_prelaunch_banner_worker(self) -> None:
    """Start background thread to pre-render startup banner artefacts.

    Called immediately after _HApp construction in run_tui(), before
    app.run().  Stores results in _startup_banner_template and
    _startup_banner_static so _tui_startup_display can skip the render.
    """
    import threading as _t
    self._prelaunch_artefacts_pending = True  # guard: show_banner_with_startup_effect skips resets

    def _work() -> None:
        try:
            from hermes_cli.banner import resolve_banner_hero_assets
            from hermes_cli.tui.widgets import OUTPUT_PANEL_WIDTH_READY
            # Block until OutputPanel reports its width (fires on first resize,
            # typically <100 ms after app.run()).  Fallback: use terminal width.
            OUTPUT_PANEL_WIDTH_READY.wait(timeout=1.5)
            # resolve_banner_hero_assets() reads from the bundled skin assets; it is
            # deterministic and returns the same hero as the later call in
            # _play_startup_text_effect — safe to call independently here.
            _, plain_hero = resolve_banner_hero_assets()
            plain_hero = _sanitize_startup_hero_text(plain_hero)
            if plain_hero.strip():
                self._ensure_startup_banner_artefacts(plain_hero)
        except Exception:
            logger.debug("prelaunch banner worker failed", exc_info=True)

    self._prelaunch_banner_thread = _t.Thread(
        target=_work, daemon=True, name="hermes-banner-prelaunch"
    )
    self._prelaunch_banner_thread.start()
```

**Call site in `cli.py` run_tui block** (after `_tui_app` is fully configured,
before `app.run()`):

```python
_tui_app = _HApp(cli=self, startup_fn=self._tui_startup_display, ...)
# ... existing attribute assignments ...
self._start_prelaunch_banner_worker()   # ← new
_tui_app.run()
```

**`_play_tte_in_output_panel` — join the worker before artefact build**:

Insert immediately before the existing `self._ensure_startup_banner_artefacts(plain_hero)`
call (Step C, ~line 5213 — labelled `# EH-OK: if _ensure_startup_banner_artefacts raises`):

```python
_prelaunch = getattr(self, "_prelaunch_banner_thread", None)
if _prelaunch is not None and _prelaunch.is_alive():
    _prelaunch.join(timeout=0.3)   # almost always done; 300ms cap avoids stall

# _ensure_startup_banner_artefacts is now a no-op if worker finished
self._ensure_startup_banner_artefacts(plain_hero)
```

**`show_banner_with_startup_effect` reset guard**:

The method resets `self._startup_banner_template = None` and
`self._startup_banner_static = None` near its start (current lines 5319-5320).
`show_banner_with_startup_effect(tui=True)` is called from `_tui_startup_display`,
which runs **before** `_play_tte_in_output_panel` (the join site). If the resets run
unconditionally, the pre-built artefacts are destroyed before the join can use them —
eliminating all speedup.

**Fix — `_prelaunch_artefacts_pending` flag**:

Add `self._prelaunch_artefacts_pending: bool = False` (initialized alongside the
existing `_startup_banner_template` / `_startup_banner_static` assignments at ~line
2651).

- `_start_prelaunch_banner_worker()` sets `self._prelaunch_artefacts_pending = True`
  immediately before starting the thread.
- `show_banner_with_startup_effect` replaces the two inline reset lines with:
  ```python
  _pending = self._prelaunch_artefacts_pending
  self._prelaunch_artefacts_pending = False  # one-shot; always clear regardless of TTE path
  if not _pending:
      self._startup_banner_template = None
      self._startup_banner_static = None
  ```
  Initial TUI startup: flag is True → clear it → skip resets → pre-built artefacts
  preserved for both TTE and TTE-disabled paths.
  `/reload` and all subsequent calls: flag is False → clear it (no-op) → resets execute
  normally.

  Clearing the flag here (not inside `_play_tte_in_output_panel`) ensures the flag is
  always reset regardless of whether TTE runs, avoiding a leak where TTE is disabled on
  first startup but a subsequent `/reload` still sees `_pending = True`.

### Behavior table

| Scenario | Before | After |
|----------|--------|-------|
| First run, cache miss | Artefact build at t≈0.08; user waits ~720ms | Build starts at t≈0; by t≈0.05 (on_mount) build is ~600ms ahead |
| Repeat run, cache hit | Artefact build + cache load at t≈0.08 | Same, worker finishes in <50ms; join is instant |
| Worker fails (exception) | N/A | `_ensure_startup_banner_artefacts` called as fallback; no regression |
| `/reload` or re-show-banner | `show_banner_with_startup_effect` resets artefacts | `_prelaunch_artefacts_pending` is False on reload; resets execute normally; fresh build happens |
| TTE disabled (compact terminal or config) | N/A | `show_banner_with_startup_effect` clears flag; `_set_tui_startup_banner_static` renders fresh (pre-built artefacts unused); no regression |
| `_start_prelaunch_banner_worker` called before `OUTPUT_PANEL_WIDTH_READY` | N/A | Worker waits up to 1.5s for panel width, falls back to terminal width |

### Tests (18)

**TestPrelaunchWorker (10)**
- `test_worker_starts_before_app_run` — verify `_prelaunch_banner_thread.is_alive()` immediately after construction
- `test_worker_sets_template_before_on_mount` — wait for worker; assert `_startup_banner_template` is dict
- `test_worker_failure_leaves_template_none` — mock `resolve_banner_hero_assets` to raise; assert template still None; no crash
- `test_worker_exception_logged_as_debug` — verify `logger.debug` called with `exc_info=True` on exception
- `test_ensure_artefacts_noop_after_worker` — if template already set, `_build_startup_banner_template` not called again
- `test_join_with_timeout` — worker still alive at join time; join with 300ms cap; assert proceed even if not done
- `test_join_instant_when_worker_done` — worker finishes before join; join returns immediately
- `test_pending_flag_set_before_thread_start` — `_prelaunch_artefacts_pending` is True immediately after `_start_prelaunch_banner_worker()` returns
- `test_pending_flag_cleared_by_show_banner` — after `show_banner_with_startup_effect` runs (TTE or no-TTE path), flag is False
- `test_thread_is_daemon` — verify daemon=True so it doesn't block process exit

**TestPrelaunchIntegration (8)**
- `test_artefact_build_skipped_in_tte_path` — with pre-built template and pending flag True, `_build_startup_banner_template` call count = 0
- `test_show_banner_skips_reset_when_flag_set` — `show_banner_with_startup_effect(tui=True)` with flag=True; template not reset to None
- `test_show_banner_resets_when_flag_clear` — `show_banner_with_startup_effect(tui=True)` with flag=False (reload path); template reset to None; flag stays False
- `test_show_banner_clears_flag_on_tte_disabled_path` — TTE disabled (compact banner); flag=True on entry; flag=False after return; template NOT reset (pre-built artefact preserved for static path)
- `test_output_panel_width_wait` — simulate `OUTPUT_PANEL_WIDTH_READY` firing at 200ms; worker uses panel width
- `test_output_panel_width_timeout` — `OUTPUT_PANEL_WIDTH_READY` never fires; worker falls back to terminal width
- `test_worker_plain_hero_sanitized` — `⠀` in hero replaced before `_ensure_startup_banner_artefacts`
- `test_no_double_build_on_cache_hit` — cache hit path + pre-built template; `_render_startup_banner_text` called 0 times

---

## Implementation order

1. OPT2-H1 — `_prelaunch_artefacts_pending` flag init + `_start_prelaunch_banner_worker()` + call site in run_tui + reset guard in `show_banner_with_startup_effect` + join + flag clear in `_play_tte_in_output_panel`

---

## Dependencies

OPT1 (parallel producer) and OPT2 (pre-launch worker) are independent and can be
applied in any order. Combined they eliminate all sequential banner-build latency
from the visible startup path.

---

## Test file layout

```python
# tests/tui/test_startup_prelaunch.py

class TestPrelaunchWorker:       # 10 tests
    ...

class TestPrelaunchIntegration:  # 8 tests
    ...

# Total: 18 tests
```

All tests stub `_ensure_startup_banner_artefacts`, `_build_startup_banner_template`,
and `resolve_banner_hero_assets`. No full Textual app instantiation required.
