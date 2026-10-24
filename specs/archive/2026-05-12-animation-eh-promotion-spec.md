# Animation — exception severity promotion + cache invariants spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** ANIM-M2, ANIM-M3, ANIM-M5, ANIM-M6
**Test file:** `tests/tui/test_anim_eh_promotion.py`
**Estimated tests:** 9

---

## Summary

Four exception/severity gaps in the animation pipeline. (1) `TTEWidget._run_animation` swallows producer exceptions at debug — a TTE crash leaves a frozen splash with no log. (2) `tte_runner.iter_frames` and `run_effect_inline` swallow skin/gradient apply at debug — skin regressions mask silently (a recurring class — see `feedback_skin_design_md_overrides_tcss.md`). (3) `_banner_data_cache._do_refresh` daemon thread crashes leave the `_refresh_started` event set forever, blocking retries. (4) `CharacterPacer._start_timer` silently skips timer setup when `app is None`; buffer grows unbounded.

---

## ANIM-M2 — TTEWidget swallows at debug

### Problem

`hermes_cli/tui/widgets/tte_widget.py:88-89`:
```python
except Exception:
    _log.debug("TTEWidget animation error", exc_info=True)
```

Worker exception logged at debug — invisible at default log level. A TTE crash leaves the splash frozen with no log. Project rule: `@work(thread=True)` bodies must log unexpected exceptions at `warning` or above.

Note: the existing `finally` block (lines 90-97) already calls `done_event.set()` and removes the `"active"` CSS class. The fix is a one-line severity promotion only — do not alter or duplicate the `finally` block.

### Fix

Change line 89 only:

```python
except Exception:
    _log.warning("TTEWidget animation error", exc_info=True)
```

### Tests (2)

- `test_tte_widget_run_animation_crash_logs_warning` — monkey-patch `iter_frames` to raise `RuntimeError`; assert `_log.warning` called with `exc_info=True` and `_log.debug` not called for the crash message.
- `test_tte_widget_done_event_still_set_on_crash` — same setup; assert `done_event.is_set()` after the worker exits (verifies the existing `finally` still fires).

---

## ANIM-M3 — tte_runner skin/gradient swallow at debug

### Problem

**Site 1** — `hermes_cli/tui/tte_runner.py:184-185` (inside `iter_frames`):
```python
except Exception:
    _log.debug("tte_runner: skin/gradient apply failed", exc_info=True)
```

**Site 2** — `hermes_cli/tui/tte_runner.py:411-413` (inside `run_effect_inline`):
```python
except Exception:
    _log.debug("tte_runner.run_effect_inline: skin/gradient apply failed", exc_info=True)
    # skin failure is non-fatal; default TTE colours apply
```

Skin regression — the most common bug class in this codebase (see `feedback_skin_design_md_overrides_tcss.md`) — is silently masked at debug. Both sites should warn so regressions surface in the log.

The existing `# skin failure is non-fatal; default TTE colours apply` comment at site 2 explains why execution continues; that comment must be preserved.

### Fix

**Site 1** (line 184-185): promote to `warning` and add cross-reference comment:

```python
except Exception:
    # Skin regression most likely; see feedback_skin_design_md_overrides_tcss.md
    _log.warning("tte_runner: skin/gradient apply failed", exc_info=True)
```

**Site 2** (lines 411-413): promote to `warning`, keep existing explanation comment:

```python
except Exception:
    # skin failure is non-fatal; default TTE colours apply
    # Skin regression most likely; see feedback_skin_design_md_overrides_tcss.md
    _log.warning("tte_runner.run_effect_inline: skin/gradient apply failed", exc_info=True)
```

### Tests (2)

- `test_iter_frames_gradient_apply_failure_logs_warning` — patch `_apply_skin_gradient` to raise `ValueError`; call `iter_frames("matrix", "X")`; assert `_log.warning` called with `exc_info=True` and `_log.debug` not called for the skin-failure message.
- `test_run_effect_skin_apply_failure_logs_warning` — patch `get_active_skin` (or the skin's `get_color`) to raise inside `run_effect_inline`; assert `_log.warning` called with `exc_info=True` and function returns without raising.

---

## ANIM-M5 — banner daemon thread leaves `_refresh_started` set on crash

### Problem

`hermes_cli/tui/_banner_data_cache.py:112-149`.

`_refresh_started` is a `threading.Event` (not a bool). `schedule_refresh` (lines 136-149) calls `_refresh_started.set()` before spawning the daemon thread. If `_do_refresh` crashes with an unhandled exception after `set()` but before `save_banner_data` runs, the event stays set forever — subsequent calls to `schedule_refresh` see `_refresh_started.is_set()` and return immediately, so the cache is never repopulated. The only reset path is `reset_refresh_flag()`, which is only called from the explicit user-wipe path.

Current `_do_refresh` (lines 112-133) already handles partial failures per import (`_log.exception` / `EH-OK` debug swallow) and always reaches `save_banner_data`. An unhandled crash could still escape those guards (e.g. if `save_banner_data` itself raises, or a future refactor breaks the import guards). The fix adds a `finally` that clears the flag only on abnormal exit, making the flag a reliable "save succeeded" sentinel.

### Fix

Wrap the `_do_refresh` body in a try/except/finally. Clear the event in the `except` branch (abnormal exit) so a retry is possible. Do not clear on success — the event remaining set is the "cache is fresh" signal.

```python
def _do_refresh() -> None:
    _completed = False
    try:
        # --- existing body unchanged: tool_availability, mcp_status, skills ---
        try:
            from model_tools import check_tool_availability
            _, unavailable_toolsets = check_tool_availability(quiet=True)
        except Exception:
            _log.exception("_do_refresh: check_tool_availability failed")
            unavailable_toolsets = []
        try:
            from tools.mcp_tool import get_mcp_status
            mcp_status = get_mcp_status()
        except Exception:
            # EH-OK: MCP status is cosmetic; cache write continues with empty list
            _log.debug("_do_refresh: get_mcp_status failed", exc_info=True)
            mcp_status = []
        try:
            from hermes_cli.banner import get_available_skills
            skills_by_category = get_available_skills()
        except Exception:
            _log.exception("_do_refresh: get_available_skills failed")
            skills_by_category = {}
        save_banner_data(unavailable_toolsets, mcp_status, skills_by_category)
        gc_banner_data_cache()
        _completed = True
    except Exception:
        _log.exception("_do_refresh: unexpected crash")
    finally:
        if not _completed:
            _refresh_started.clear()   # allow retry
```

The key invariants:
- `_completed = True` is only set after `save_banner_data` returns without raising.
- `finally` clears the event iff save was never reached, enabling `schedule_refresh` to retry.
- On success the event stays set — existing behaviour preserved.

### Tests (3)

- `test_do_refresh_resets_flag_on_crash` — set `_refresh_started` event; patch `save_banner_data` to raise `OSError`; call `_do_refresh()` directly (no thread); assert `_refresh_started.is_set()` is `False` afterward.
- `test_do_refresh_keeps_flag_on_success` — set `_refresh_started` event; patch all three imports and `save_banner_data` to succeed (no-ops); call `_do_refresh()` directly; assert `_refresh_started.is_set()` is still `True` (flag not cleared on success).
- `test_schedule_refresh_after_crash_can_retry` — patch `save_banner_data` to raise; call `schedule_refresh()` (first call: sets event, starts thread); join all `threading.Thread` instances named `"hermes-banner-data-refresh"`; assert `_refresh_started.is_set()` is `False` (crash cleared the flag); call `schedule_refresh()` again; assert `_refresh_started.is_set()` is `True` (proves the second call was not a no-op — it set the event). Join the second thread and verify it completed without error as a sanity check.

---

## ANIM-M6 — CharacterPacer silent no-op when app is None

### Problem

`hermes_cli/tui/character_pacer.py:83-86`:
```python
def _start_timer(self) -> None:
    app = self._app
    if app is not None:
        self._timer = app.set_interval(1 / 60, self._tick)
```

When `app` is `None`, the method returns silently. `feed()` (line 44-57) buffers characters and calls `_start_timer()` on the first char, but the timer is never started. Characters accumulate in `self._buf` indefinitely; `flush()` is the only drain path. A consumer that never flushes (e.g. a response-flow that resets state mid-stream) grows the buffer unbounded with no diagnostic.

### Fix

Add `_warned_no_app: bool = False` initialization to `__init__` (after `self._reveal_failure_count = 0`, line 43), then restructure `_start_timer` to warn once when `app` is `None`:

```python
# In __init__, add after self._reveal_failure_count = 0:
self._warned_no_app: bool = False
```

```python
def _start_timer(self) -> None:
    app = self._app
    if app is None:
        if not self._warned_no_app:
            _log.warning(
                "CharacterPacer: no app provided — pacing disabled, buffer will grow unbounded"
            )
            self._warned_no_app = True
        return
    self._timer = app.set_interval(1 / 60, self._tick)
```

One-warning-per-instance to avoid log spam on repeated `feed()` calls.

### Tests (2)

- `test_character_pacer_no_app_logs_warning_once` — instantiate `CharacterPacer(cps=20, on_reveal=lambda s: None)` with no `app`; call `feed("abc")` three times; assert `_log.warning` called exactly once (not three times).
- `test_character_pacer_no_app_still_buffers` — same setup; assert that after three `feed("x")` calls `len(pacer._buf) == 3`; then call `flush()` and assert `pacer._buf` is empty (drain path still works).

---

## Implementation order

1. ANIM-M2 first — one-line change; zero risk; establishes pattern for ANIM-M3.
2. ANIM-M3 second — two-site promotion in the same module; independent of banner or pacer.
3. ANIM-M5 third — wraps `_do_refresh` body; independent of TTE widget and pacer.
4. ANIM-M6 last — adds `__init__` field + restructures `_start_timer`; independent of all above.

---

## Test file layout

```python
# tests/tui/test_anim_eh_promotion.py

class TestTTEWidgetSeverity: ...        # 2 tests
class TestTteRunnerSkinSeverity: ...    # 2 tests
class TestBannerCacheCrashReset: ...    # 3 tests
class TestCharacterPacerWarning: ...    # 2 tests
# Total: 9 tests
```

All tests use `unittest.mock.patch` / `types.SimpleNamespace` / targeted mocks. No full app
runs — `TTEWidget` tests mock `iter_frames` before the worker starts; banner tests call
`_do_refresh()` directly (no thread); `CharacterPacer` tests instantiate without an app.
