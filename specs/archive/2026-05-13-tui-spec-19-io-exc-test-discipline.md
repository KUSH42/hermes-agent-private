# TUI Spec 19 — IO / exception / test-suite discipline

**Date:** 2026-05-13
**Status:** IMPLEMENTED
**Branch base:** `feat/textual-migration`
**Parent audit:** `/home/xush/.hermes/2026-05-13-tui-deep-audit-v2.md` (EXC2-1..11, PRF2-1..7, TST-1..4)
**Severity:** HIGH (EXC2-1..4, TST-1); MED (EXC2-5..8, PRF2-1..3, TST-2..3); LOW (EXC2-9..11, PRF2-4..6, TST-4)
**Test file:** `tests/tui/test_io_exc_test_discipline.py`
**Estimated tests:** ~30

---

## Summary

Survivor IO / exception / perf / test issues after Spec 13 + EXC-V2.

Most consequential: (1) `bool(os.environ.get(...))` survives in `sub_agent_panel.py` — same bug class TAUD-11 fixed elsewhere (`HERMES_NO_UNICODE=false` enables accessibility mode); (2) `BashService.kill()` sends SIGINT only — no SIGTERM/SIGKILL escalation; a SIGINT-ignoring child locks the UI permanently; (3) `play_effects_blocking.future.result()` has no timeout, so the `TimeoutError` except branch is unreachable; (4) `_NotifyListener` bare `except OSError: pass` on socket bind — silent feature loss with zero diagnostic; (5) the test suite uses 5853 raw `MagicMock` vs 286 `spec=` (≈95% unconstrained) — production attribute renames silently pass.

Also splits the overloaded `il-ex-1-exempt` tag into `il-ex-1-swallow` (real swallow) vs `il-ex-1-route` (re-raises through callback), tightening the review signal.

---

## EXC2-1 [HIGH] `bool(os.environ.get(...))` env-truthy bug class

### Problem
`sub_agent_panel.py:27-29`. The module has a function `_accessibility_mode()` at line 27:
```python
def _accessibility_mode() -> bool:
    import os
    return bool(os.environ.get("HERMES_NO_UNICODE") or os.environ.get("HERMES_ACCESSIBLE"))
```
`bool(os.environ.get("HERMES_NO_UNICODE"))` returns `True` for `"false"`, `"0"`, `"no"` — same bug class fixed by TAUD-11 elsewhere via `_env.is_truthy_env`. `HERMES_NO_UNICODE=false` incorrectly enables accessibility mode (disables Unicode).

### Fix
In `hermes_cli/tui/sub_agent_panel.py`:
1. Add import at module top: `from hermes_cli.tui._env import is_truthy_env`.
2. Replace `_accessibility_mode()` body with:
   ```python
   def _accessibility_mode() -> bool:
       return is_truthy_env("HERMES_NO_UNICODE") or is_truthy_env("HERMES_ACCESSIBLE")
   ```
   Remove the `import os` inside the function (it is no longer needed there; `os` is not used elsewhere in the module).
3. Add AST sweep gate ILENV-1 (see invariant gates below).

All three call sites of `_accessibility_mode()` (lines 50, 112, 158) are callers of the function, not of `os.environ.get` directly — no other changes needed at those sites.

### Tests (3)
- `test_accessibility_mode_env_false_means_no_accessibility` — patch `hermes_cli.tui.sub_agent_panel.is_truthy_env` to return `False` for both vars; assert `_accessibility_mode()` returns `False`.
- `test_accessibility_mode_hermes_no_unicode_true` — patch `is_truthy_env` to return `True` for `"HERMES_NO_UNICODE"` and `False` for `"HERMES_ACCESSIBLE"`; assert `_accessibility_mode()` returns `True`.
- `test_accessibility_mode_hermes_accessible_true` — patch `is_truthy_env` to return `False`/`True`; assert `_accessibility_mode()` returns `True`.

---

## EXC2-2 [HIGH] BashService no kill escalation

### Problem
`services/bash_service.py`, `kill()` at lines 53–68. Kill sends only `os.killpg(os.getpgid(proc.pid), signal.SIGINT)` with no fallback. A child ignoring SIGINT (e.g. `trap "" INT`) leaves `_running=True` until `_exec_sync` returns (potentially forever). Also `_exec_sync:115` calls `self._proc.wait()` with no timeout, so a zombie that never exits blocks the bash worker thread.

### Fix
**Part 1 — escalate kill in `kill()`.**  Replace the body of `kill()` (lines 53–68 in `services/bash_service.py`) with three-step escalation that preserves process-group semantics:
```python
def kill(self) -> None:
    """Send SIGINT → SIGTERM → SIGKILL to the process group of the running command."""
    proc = self._proc
    if proc is None:
        return
    try:
        pgid = os.getpgid(proc.pid)
    except ProcessLookupError:
        return  # process already gone
    except OSError:
        _log.warning("BashService.kill: getpgid failed", exc_info=True)
        return
    try:
        os.killpg(pgid, signal.SIGINT)
        try:
            proc.wait(timeout=1.0)
            return
        except subprocess.TimeoutExpired:
            pass
        os.killpg(pgid, signal.SIGTERM)
        try:
            proc.wait(timeout=2.0)
            return
        except subprocess.TimeoutExpired:
            pass
        os.killpg(pgid, signal.SIGKILL)
    except PermissionError:
        # SVC-L1: sandbox/capability blocked the kill; clear _running so new commands
        # aren't refused. The worker's own finally clears _proc/_running eventually.
        _log.warning("BashService.kill: PermissionError — sandbox or capability issue; clearing _running", exc_info=True)
        self._running = False
    except OSError:
        _log.warning("BashService.kill: unexpected OSError during escalation", exc_info=True)
    except Exception:
        _log.exception("BashService.kill: escalation failed unexpectedly")
```

**Part 2 — bounded `wait()` after stdout EOF.**  In `_exec_sync` at line 115, replace `self._proc.wait()` with:
```python
try:
    self._proc.wait(timeout=10.0)
except subprocess.TimeoutExpired:
    _log.warning("BashService._exec_sync: proc.wait timed out after 10s; leaving zombie")
```

### Tests (3)
- `test_kill_sigint_then_sigterm` — mock proc where `wait(timeout=1.0)` raises `subprocess.TimeoutExpired` on first call, succeeds on second; assert `os.killpg` called twice (SIGINT then SIGTERM), `proc.wait` called twice.
- `test_kill_escalates_to_sigkill` — mock proc where both `wait(timeout=1.0)` and `wait(timeout=2.0)` raise `TimeoutExpired`; assert `os.killpg` called three times with SIGINT, SIGTERM, SIGKILL.
- `test_kill_running_flag_clears_on_permission_error` — mock `os.killpg` raising `PermissionError`; assert `_running` set to `False` and `_log.warning` called with `exc_info=True`.

---

## EXC2-3 [HIGH] `play_effects_blocking` unbounded future

### Problem
`services/io.py`, `play_effects_blocking()` at lines 237–258. `future.result()` at line 252 has no `timeout` argument; the `concurrent.futures.TimeoutError` except clause at line 253 is unreachable because `result()` without a timeout blocks forever and never raises `TimeoutError`.

### Fix
In `services/io.py`, add a `timeout` parameter to `play_effects_blocking` and pass it to `future.result()`:
```python
def play_effects_blocking(
    self,
    effect_name: str,
    text: str,
    params: "dict[str, object] | None" = None,
    timeout: float = 30.0,
) -> bool:
    ...
    try:
        return bool(future.result(timeout=timeout))
    except concurrent.futures.TimeoutError:  # il-ex-1-route: logged + returns False
        _log.warning("play_effects_blocking: timed out waiting for effects future")
        future.cancel()
        return False
    except Exception:
        _log.warning("play_effects_blocking: future failed", exc_info=True)
        return False
```
Update the `# il-ex-1-exempt: swallow` tag on the `TimeoutError` branch (line 253) to `# il-ex-1-route: logged + returns False` now that the branch is reachable.

No callers pass `timeout=` today; the default of 30.0 preserves existing behaviour. Callers: `play_effects_blocking` is defined on `IOService` and has no production callers outside `services/io.py` (confirmed by `grep -rn "play_effects_blocking" hermes_cli/` — only the definition and its own docstring appear). Test-only callers in `tests/tui/test_skin_var_diagnostics.py` do not pass `timeout=` and are unaffected by the new default.

### Tests (1)
- `test_play_effects_blocking_timeout` — create a `Future` manually; do not set its result (so `result(timeout=0.01)` times out); call `play_effects_blocking` with `timeout=0.01`; assert the method returns `False` and `future.cancel()` was called.

---

## EXC2-4 [HIGH] `_NotifyListener` silent bind failure

### Problem
`session_manager.py`, `_NotifyListener._run()` at lines 293–294:
```python
except OSError:  # il-ex-1-exempt: swallow
    pass
```
This is the outer `try` in `_run()` that wraps `srv.bind(self._socket_path)` / `srv.listen(4)`. On bind/listen failure (port in use, permission denied), the user gets no notifications and no diagnostic. Note: EXC2-4 uses the NEW `il-ex-1-swallow` tag syntax introduced by the tag-split section below. Implementation of EXC2-4 must follow the tag-split section in Phase 2 (see Implementation order).

### Fix
In `session_manager.py`, at lines 293–294, replace:
```python
except OSError:  # il-ex-1-exempt: swallow
    pass
```
with:
```python
except OSError:  # il-ex-1-swallow: socket bind/listen failed; notifications silently disabled; non-fatal
    _log.warning("_NotifyListener: socket bind failed; desktop notifications disabled", exc_info=True)
```
No module-level import change needed (`_log` already exists in `session_manager.py`).

### Tests (1)
- `test_notify_listener_bind_failure_logs_warning` — mock `socket.socket.bind` to raise `OSError("address in use")`; instantiate `_NotifyListener` and call `_run()` in a thread; assert `_log.warning` was called with `exc_info=True`.

---

## TST-1 [HIGH] 95% of mocks unconstrained

### Problem
5853 `MagicMock()` vs 286 `spec=...` across `tests/tui/`. Production attribute renames silently pass tests because `mock_app.something_renamed` returns a Mock.

### Fix
**Phase A (this spec):** create `tests/tui/_mock_factory.py` exporting the following factory functions (each returns a `MagicMock` with the named `spec=`):
- `mock_app()` → `MagicMock(spec=HermesApp)` — import from `hermes_cli.tui.app`
- `mock_panel()` → `MagicMock(spec=OutputPanel)` — import from `hermes_cli.tui.widgets.output_panel`
- `mock_input()` → `MagicMock(spec=HermesInput)` — import from `hermes_cli.tui.input.widget`

Use lazy imports inside each factory function (import the class at call time, not at module import time) to avoid pulling in Textual's full widget hierarchy during test collection.

Migrate 5 hottest test files to use these factories in place of bare `MagicMock()` calls for the three types above:
- `tests/tui/test_war_cascade.py`
- `tests/tui/test_plan_panel_p0.py`
- `tests/tui/test_tte_settle_direction.py`
- `tests/tui/test_response_flow.py`
- `tests/tui/test_streaming_pipeline_gaps.py`

**Phase B (follow-up spec, not this one):** sweep the remaining files.

### Invariant gate: ILMOCK-1
Optional, off by default. AST scan that flags `MagicMock()` calls without `spec=` in the 5 migrated files (anti-regression).

### Tests (2)
- `test_mock_factory_constrained` — call `mock_app()`; access a known non-existent attribute (e.g. `mock_app().nonexistent_xyz`); assert `AttributeError` is raised.
- `test_ilmock1_clean_in_migrated_files` — AST-parse the 5 listed test files; assert zero `MagicMock()` calls without a `spec=` keyword argument for the three factory-covered types.

---

## `il-ex-1-exempt` tag split

### Problem
971 occurrences of `# il-ex-1-exempt` mix at least three distinct patterns:
- Real swallows (intentional `pass` — nothing further happens).
- Routing-to-callback (exception routed through `on_error`/`on_timeout` callback).
- Routing-to-fallback (exception causes computed default return value).

All three currently trigger the same gate, making it impossible to distinguish a dangerous silent swallow from an intentional callback-routed handler.

### Fix
Split into three tags. Classification rules:

| Pattern | Tag to use | Example |
|---|---|---|
| `except ...: pass` or `except ...: return` with no further action | `il-ex-1-swallow: <reason ≥ 8 chars>` | `# il-ex-1-swallow: process already gone; expected` |
| Exception passed to callback (`on_error(exc)`, `_safe_callback(...)`) | `il-ex-1-route: <callback_name>` | `# il-ex-1-route: on_error callback` |
| Exception caught and re-raised as different type | `il-ex-1-rethrow: <WrapperClass>` | `# il-ex-1-rethrow: IOBoundaryError` |

**Migration of existing 971 tags:**
- Run `grep -rn "il-ex-1-exempt" hermes_cli/tui/` to enumerate all sites.
- For each site: read the `except` block body. Apply the table above to pick the new tag. Replace the comment in-place.
- Sites where classification is ambiguous: leave as `il-ex-1-swallow: <reason>` and add inline note.
- The existing `il-ex-1-exempt` tag (without suffix) becomes a **deprecated legacy form**: the updated ILEX-3 gate accepts it but emits a warning-level log line `"legacy il-ex-1-exempt tag found at <file>:<line> — reclassify"`. This gives a migration runway; a follow-up spec (not this one) can add a hard-fail on legacy tags.

**ILEX-3 gate update** (in `tests/tui/test_invariants.py`):
1. Accept any of `il-ex-1-swallow`, `il-ex-1-route`, `il-ex-1-rethrow`, or legacy `il-ex-1-exempt`.
2. For the three new-form tags: enforce `rationale ≥ 8 chars` AFTER the colon (wire in the existing `_has_inline_rationale` helper — fixes EXC2-6).
3. For legacy `il-ex-1-exempt`: accept but emit a warning per occurrence (not a failure).
4. Track tag-distribution counts in the gate's output (informational, not a failure criterion).

### Tests (3)
- `test_ilex3_accepts_split_tags` — assert that comments `# il-ex-1-route: dispatched to on_error callback` and `# il-ex-1-swallow: process already gone` each pass the gate's rationale check.
- `test_ilex3_rationale_required` — assert that `# il-ex-1-swallow: x` (1 char after colon) fails the gate with a message citing the minimum length.
- `test_ilex3_legacy_exempt_warns_not_fails` — assert that `# il-ex-1-exempt` passes the gate (does not raise/fail) but that the gate emits at least one warning-level log entry citing "legacy" or "reclassify".

---

## EXC2-5 — EXC2-11 [MED] / [LOW]

### EXC2-5 [MED] osc52 pre-slice loses original byte count
**File:** `hermes_cli/tui/osc52.py`, `copy_to_clipboard()`.  
**Problem:** `input_bytes = text.encode(...)` is called AFTER `text = text[:_MAX_RAW_BYTES]` (line 61). The logged truncation message compares `len(input_bytes)` (post-slice) with `_MAX_RAW_BYTES`; both values are identical when text was sliced, so the warning reads "1000000 → 1000000" and looks like no truncation occurred.  
**Fix:** Insert an encode-and-capture call BEFORE the slice. Concretely, in `copy_to_clipboard()`, before line 60 (`if len(text) > _MAX_RAW_BYTES:`), add:
```python
_pre_slice_bytes = len(text.encode("utf-8", errors="replace"))
```
Then in the truncation warning log call (inside the `if truncated:` block), replace `len(input_bytes)` with `_pre_slice_bytes` as the "before" value. The existing `input_bytes` assignment (after the slice) is unchanged.

**Test:** `test_osc52_truncation_log_shows_original_size` — pass a string of length `_MAX_RAW_BYTES + 100`; capture the warning log; assert the "before" value in the log message is `> _MAX_RAW_BYTES` (i.e. not equal to `_MAX_RAW_BYTES`).

---

### EXC2-6 [MED] ILEX-3 `_has_inline_rationale` unused
**File:** `tests/tui/test_invariants.py`, `_ast_walk_workers()` around line 3474.  
**Problem:** `_has_inline_rationale(comment)` is defined but never called; the gate uses a raw substring check `"# il-w1:"` instead.  
**Fix:** Replace the substring check `"# il-w1:" in comment` with `_has_inline_rationale(comment)` in `_ast_walk_workers`. (EXC2-6 is also addressed by the ILEX-3 update in the tag-split section above — they are the same fix delivered via the same code path.)

**Test:** `test_ilw1_rationale_enforced` — synthetic comment `# il-w1:` (no rationale text) should fail the gate; `# il-w1: ok reason` (≥8 chars) should pass.

---

### EXC2-7 [MED] `_tty_unavailable` not cleared on skin reload
**File:** `hermes_cli/tui/kitty_graphics.py`, `_reset_cell_px_cache()` at line 395.  
**Problem:** `_tty_unavailable` is a module-level global in `kitty_graphics.py` (line 27). When `_reset_cell_px_cache()` is called on skin reload (from `app.py:1016`), `_tty_unavailable` stays `True` if it was set by an earlier probe failure. Subsequent kitty probes are permanently skipped until the process restarts.  
**Fix:** At the end of `_reset_cell_px_cache()` in `hermes_cli/tui/kitty_graphics.py`, add:
```python
global _tty_unavailable
_tty_unavailable = False
```
Note: `reset_refresh_flag()` lives in `_banner_data_cache.py` and does not have access to `_tty_unavailable` — do NOT add the reset there. Only `_reset_cell_px_cache` in `kitty_graphics.py` needs this change.

**Test:** `test_tty_unavailable_cleared_on_reset` — import `kitty_graphics`; set `kitty_graphics._tty_unavailable = True`; call `kitty_graphics._reset_cell_px_cache()`; assert `kitty_graphics._tty_unavailable is False`.

---

### EXC2-8 [MED] `desktop_notify._last_fired` cleanup only on overflow
**File:** `hermes_cli/tui/desktop_notify.py`, `notify()` around lines 61–69.  
**Problem:** The cutoff cleanup (`del _last_fired[k]`) only runs when `len(_last_fired) > _MAX_TRACKED`. Entries accumulate unboundedly until the threshold is hit.  
**Fix:** Run the cutoff pass on every insert (move the cleanup block outside the `if len(_last_fired) > _MAX_TRACKED:` guard), keeping only the bounded-size guard for the `_MAX_TRACKED` truncation. Concretely, after updating `_last_fired[key] = now`, always run:
```python
cutoff = now - _DEDUP_WINDOW_S
for k in [k for k, t in _last_fired.items() if t < cutoff]:
    del _last_fired[k]
```

**Test:** `test_desktop_notify_last_fired_cleanup_each_insert` — insert 3 entries with timestamps older than `_DEDUP_WINDOW_S`; call `notify()` once more; assert old entries are gone from `_last_fired` (without needing to exceed `_MAX_TRACKED`).

---

### EXC2-9 [LOW] `io_boundary.py` exempt tags should be route tags
**File:** `hermes_cli/tui/io_boundary.py`.  
**Problem:** Lines 308 and 313 use `# il-ex-1-exempt: swallow` but these handlers route through callbacks, not bare swallows.  
**Fix:** Update the two tags in-place:
- Line 308 (`except subprocess.TimeoutExpired`): `# il-ex-1-route: on_timeout callback`
- Line 313 (`except (OSError, subprocess.SubprocessError)`): `# il-ex-1-route: on_error callback`

**Test:** `test_exc2_9_io_boundary_route_tags` — AST-parse `io_boundary.py`; assert lines 308 and 313 contain `il-ex-1-route` not `il-ex-1-exempt`.

---

### EXC2-10 [LOW] BashService run watchdog
**File:** `hermes_cli/tui/services/bash_service.py`, `run()` at lines 43–51.  
**Problem:** If `_start_bash_worker` fails to actually start the worker (e.g. Textual worker queue is full or raises silently), `_running` stays `True` with no timeout, blocking all subsequent bash invocations.  
**Fix:** After calling `self.app._start_bash_worker(cmd, block)`, schedule a one-shot timer via `self.app.set_timer(1.5, self._watchdog_running)`. Implement `_watchdog_running` as:
```python
def _watchdog_running(self) -> None:
    if self._running and self._proc is None:
        _log.warning("BashService: watchdog fired — _running=True but no proc after 1.5s; clearing")
        self._running = False
```
The watchdog is a no-op if `_proc` is set (normal case).

**Test:** `test_bash_service_watchdog_clears_stuck_running` — set `_running = True` and leave `_proc = None`; call `_watchdog_running()`; assert `_running is False` and `_log.warning` called.

---

### EXC2-11 [LOW]
Covered by the tag-split section above (no additional code change).

---

## PRF2-1 — PRF2-6 [MED] / [LOW]

### PRF2-1 [MED] Kitty ID allocation no collision guard
**File:** `hermes_cli/tui/kitty_graphics.py`, `KittyRenderer._alloc_id()` at line 506.  
**Problem:** IDs are allocated with a simple counter wrapping at 4,294,967,295 with no tracking of in-use IDs. If old images are not deleted promptly, a slow client could receive a reused ID while the old image is still live.  
**Fix:** Add `_active_ids: set[int]` to `KittyRenderer.__init__`. In `_alloc_id()`, skip IDs already in `_active_ids` (loop up to 256 attempts, then fall through — avoid infinite loop if all IDs are live). Add `_active_ids.add(image_id)` in `render_image()` after allocation. Add `_active_ids.discard(image_id)` in `delete_sequence()`.

**Test:** `test_kitty_alloc_id_skips_active` — add IDs 1 and 2 to `_active_ids`; set `_next_id = 1`; call `_alloc_id()`; assert returned ID is 3 (skips 1 and 2).

---

### PRF2-2 [MED] `SessionIndex.write` synchronous on every update
**File:** `hermes_cli/tui/session_manager.py`, `SessionIndex.write()`.  
**Problem:** `write()` is called synchronously on the event loop on every session update, doing a full JSON serialise + file write.  
**Fix:** Introduce a debounce in `SessionIndex`. Change the constructor signature from `__init__(self, path: Path)` to `__init__(self, path: Path, app: "HermesApp | None" = None)`. Track `_dirty: bool = False` and `_pending_write_timer: Timer | None = None`. On `write(data)`, stash `data` in `self._pending_data = data`, set `_dirty = True`, and if no timer is pending and `app` is not None, call `app.set_timer(0.2, self._flush_index)` to schedule a flush. `_flush_index()` performs the actual write (existing logic) and clears `_dirty`. Add a `teardown()` method that calls `_flush_index()` synchronously (bypasses the timer). Update `SessionManager.__init__` (line ~133) to pass `app=self.app` when constructing `SessionIndex`. If `app` is `None` (headless path in `headless_session.py:141`), `write()` falls through to the existing synchronous path immediately.

**Test:** `test_session_index_debounce_defers_write` — patch `json.dump` (the actual write call inside `SessionIndex.write`); call `write()` twice with an `app` mock that captures `set_timer` calls; assert `json.dump` is not called yet (deferred), and only one `set_timer` call is scheduled (not two).

---

### PRF2-3 [MED] `_cached_classify` key includes full truncated text
**File:** `hermes_cli/tui/content_classifier.py`, `_cached_classify()` at line 47.  
**Problem:** The `@lru_cache` key is `(output_raw, tool_name, arg_query)` where `output_raw` is the full (potentially multi-KB) truncated string. String equality on large strings is slow; the inner `classify_content` call at line 167 does a second slice `output_raw[:_CLASSIFY_MAX_BYTES]` that is redundant if `_cached_classify` already receives the truncated text.  
**Fix:** Add `import hashlib` to the imports in `content_classifier.py`. Change the cache key to `(hashlib.md5(output_raw.encode()).hexdigest(), tool_name, arg_query)` — replace the `@lru_cache` decorator with a module-level manual dict `_classify_cache: dict[tuple, ClassificationResult] = {}` and a manual cache lookup before the classifier call. Remove the redundant inner slice at line 167 (the truncation already happens in `classify_content` at the call site). Expose `_classify_cache.clear` as `classify_content.cache_clear` (preserving the existing public interface on line 171).

**Test:** `test_cached_classify_hits_on_same_hash` — call `_cached_classify` twice with the same large string; assert the underlying classifier function is called only once (cache hit on second call).

---

### PRF2-4 [LOW] `_get_sine_table` no repeat-log guard
**File:** `hermes_cli/tui/animation.py`, `_get_sine_table()` at line 111.  
**Problem:** If a large period is requested, no logging exists to alert developers. A once-per-unique-period log helps detect misconfiguration.  
**Fix:** Add a module-level `_warned_sine_periods: set[int] = set()`. On entry to `_get_sine_table`, if `period > _SINE_TABLE_WARN_THRESHOLD` (define as `_SINE_TABLE_WARN_THRESHOLD: int = 360` at module level) and `period not in _warned_sine_periods`, log a warning once: `_log.warning("_get_sine_table: unusually large period %d", period)` and add `period` to the set.

**Test:** `test_get_sine_table_warns_large_period_once` — call `_get_sine_table(500)` twice; assert `_log.warning` called exactly once (not twice).

---

### PRF2-5 [LOW] Redundant `_subscriber_failures.pop` guard
**File:** `hermes_cli/tui/animation.py`, `AnimationClock.tick()` at line 271.  
**Problem:** `.pop(sub_id, None)` on an empty dict is safe (O(1), no-op). The proposed guard `if self._subscriber_failures:` adds a branch for no measurable gain. This item is informational — document the existing behaviour and close without a code change.  
**Fix:** No code change. Add a comment at line 271: `# PRF2-5: dict.pop with default is safe on empty dict; no guard needed.`

**Test:** `test_animation_clock_subscriber_failure_pop_empty` — create an `AnimationClock`; assert `_subscriber_failures` is empty; call `tick()` without raising; verify no exception and `_subscriber_failures` remains empty.

---

### PRF2-6 [LOW] Hot-path callers still use `lerp_color` (hex round-trip)
**File:** `hermes_cli/tui/animation.py`.  
**Problem:** `lerp_color(hex1, hex2, t)` round-trips through hex strings on every call. `lerp_color_rgb` operates on pre-decoded RGB tuples and avoids the decode overhead. 2–3 hot-path callers still use the slower form.  
**Fix:** Identify the 2–3 callers that call `lerp_color` in tight animation loops (search `animation.py` and `anim_engines/` for `lerp_color(` — exclude `lerp_color_rgb`). For each: decode once before the loop with `_parse_hex_color(hex)` and replace `lerp_color(a, b, t)` with `lerp_color_rgb(rgb_a, rgb_b, t)` inside the loop.

**Test:** `test_lerp_color_rgb_same_result_as_lerp_color` — assert `lerp_color("#ff0000", "#0000ff", 0.5)` equals `"#" + format(lerp_color_rgb((255,0,0), (0,0,255), 0.5)...)` (i.e., both produce identical output, validating the migration is safe).

---

## TST-2 — TST-4 [MED] / [LOW]

### TST-2 [MED] `pytest.skip("deferred")` hides test rot
**Problem:** Sites using `pytest.skip("…deferred")` are never re-evaluated — tests silently pass the suite forever.  
**Fix:** In each of the 5+ flagged files, replace `pytest.skip(reason)` with `pytest.xfail(strict=True, reason=reason)`. `strict=True` means if the test unexpectedly passes, the suite fails, forcing reclassification. Do not change the reason strings.  
**Scope:** Run `grep -rn 'pytest.skip.*defer' tests/tui/` to enumerate sites; apply to all matches.

**Test:** `test_tst2_no_deferred_skips` — AST-parse `tests/tui/` recursively; assert zero `pytest.skip` calls whose reason string contains "defer" or "deferred".

---

### TST-3 [MED] PIL optional dep causes silent skip in CI
**Problem:** `pytest.importorskip("PIL")` at module level silently skips entire test modules when PIL is not installed.  
**Fix:** Add `Pillow` to `pyproject.toml` under `[project.optional-dependencies] test = [...]` (or `[tool.pytest.ini_options]` required markers). Update CI to install `pip install -e ".[test]"`. After the dep is declared hard, replace `pytest.importorskip("PIL", ...)` with a direct `import PIL` (letting ImportError propagate as a real error).

**Test:** `test_tst3_pil_importskip_absent` — AST-parse all `tests/tui/` files; assert zero `pytest.importorskip` calls with `"PIL"` or `"Pillow"` (i.e., the soft-skip form is gone after PIL becomes a hard dep).

---

### TST-4 [LOW] `test_dead_code_sweep` skip → positive assertion
**File:** `tests/tui/test_dead_code_sweep.py` (or wherever dead-code skips live — confirm file with `grep -rn "live consumer" tests/tui/`).  
**Problem:** Tests skipped with "live consumers" annotations never verify the consumers actually exist — if the consumer is removed the test still skips.  
**Fix:** For each skipped item with a "live consumer" note, replace the `pytest.skip(...)` with:
```python
assert hasattr(module, symbol_name), f"{symbol_name} must exist (live consumer)"
```
where `module` and `symbol_name` are the module and attribute named in the skip reason.

**Test:** `test_tst4_no_live_consumer_skips` — AST-parse `test_dead_code_sweep.py`; assert zero `pytest.skip` calls whose reason string contains "live consumer".

---

## Invariant gates summary

- **ILEX-3 (extended):** accepts `il-ex-1-swallow|route|rethrow`; enforces 8-char rationale.
- **ILENV-1 (new):** AST sweep flagging `bool(os.environ.get(...))` and `os.environ.get(X, "0") in (...)` patterns. Exemption tag: `# il-env-exempt: <reason>`.
- **ILMOCK-1 (scoped):** AST scan flagging unconstrained `MagicMock()` in the 5 migrated test files.

---

## Implementation order

**Phase 1 (HIGH):** EXC2-1 (+ ILENV-1), EXC2-2, EXC2-3, TST-1 (Phase A only).

**Phase 2 (tag split first, then MED IO):**
1. Tag split + ILEX-3 gate update — defines the three new tags and the gate that validates them. Must precede EXC2-4, EXC2-9, and any other fix that uses `il-ex-1-swallow/route/rethrow`.
2. EXC2-4 (uses new `il-ex-1-swallow` tag — depends on tag split being implemented first).
3. EXC2-5, EXC2-6, EXC2-7, EXC2-8.
4. EXC2-9 (updates io_boundary.py tags — depends on tag split).
5. EXC2-10.
6. EXC2-11 — no code change (covered by tag split).

**Phase 3 (MED perf):** PRF2-1, PRF2-2, PRF2-3.

**Phase 4 (MED test):** TST-2, TST-3.

**Phase 5 (LOW):** PRF2-4, PRF2-5 (comment-only), PRF2-6, TST-4.
