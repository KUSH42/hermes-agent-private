# Services + Misc — AUD2-SV Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** M-SV-1..7, L-SV-1..9 (16 issues from `/tmp/audit_services_misc.md`)
**Test file:** `tests/tui/test_aud2_sv_services_misc.py`
**Estimated tests:** 19

---

## Summary

Closes 16 issues across `services/{motion,clipboard,watchers,bash_service,spinner,browse,error_taxonomy,desktop_notify}.py`,
`media_player.py`, `content_classifier.py`, `emoji_registry.py`,
`sub_agent_panel.py`, `session_widgets.py`, `partial_json.py`. No HIGH.

---

## M-SV-1 — mpv UNIX socket leak

### Problem
`media_player.py:115, 142-149`. `_ipc_path = "/tmp/hermes-mpv-<hex>.sock"` is created by mpv and never unlinked.

### Fix
Restructure `stop()` (currently `media_player.py:142-149`) to add a `finally` block:
```python
def stop(self) -> None:
    self._ipc_send(["quit"])
    try:
        if self._proc is not None:
            try:
                self._proc.kill()
            except Exception:  # il-ex-1-exempt: process already exited — kill is a no-op
                pass
            self._proc = None
    finally:
        try:
            os.unlink(self._ipc_path)
        except FileNotFoundError:
            pass
        except OSError:
            _log.warning("mpv socket cleanup failed: %s", self._ipc_path, exc_info=True)
```

### Tests (1)
- `test_m_sv_1_stop_unlinks_socket`: creates a real tempfile at the path stored in `_ipc_path` (using `pathlib.Path(_ipc_path).touch()`), calls `stop()`, asserts the file no longer exists. In a second sub-case, calls `stop()` when `_ipc_path` does not exist; asserts no exception propagates (FileNotFoundError is swallowed).

---

## M-SV-2 — `MotionService.register/unregister` thread-safety via `assert`

### Problem
`services/motion.py:119-121, 129-131`. `assert` stripped under `python -O`. Silent cross-thread `set.add/discard` races on `_active`.

### Fix
Replace both `assert` statements (lines 119 and 129) with an explicit `RuntimeError`:
```python
if threading.current_thread() is not threading.main_thread():
    raise RuntimeError("MotionService.register must be called from the event loop thread")
```
Apply the same replacement in `unregister` (line 129).

### Tests (2)
- `test_m_sv_2_worker_thread_register_raises`: calls `register()` from a daemon thread via `threading.Thread`; asserts `RuntimeError` is raised (not `AssertionError`).
- `test_m_sv_2_main_thread_register_ok`: calls `register()` directly (main thread); asserts no exception is raised and `_active` contains the channel.

---

## M-SV-3 — `content_classifier` swallows `MemoryError`

### Problem
`content_classifier.py:145`. `except (json.JSONDecodeError, MemoryError)` — catching `MemoryError` can mask heap corruption; it should propagate.

### Fix
Change line 145 from:
```python
except (json.JSONDecodeError, MemoryError):  # il-ex-1-exempt: swallow
```
to:
```python
except json.JSONDecodeError:  # il-ex-1-exempt: malformed JSON is expected from partial/streaming content; safe to skip
```

### Tests (1)
- `test_m_sv_3_memory_error_propagates`: patches `json.loads` to raise `MemoryError`; calls `classify_content`; asserts `MemoryError` propagates out of the function.

---

## M-SV-4 — Emoji worker writes `_frames`/`_delays` cross-thread

### Problem
`emoji_registry.py:365-366`. Worker thread writes `self._frames = frames` and `self._delays = delays` directly, then schedules `_start_animation` via `safe_call_from_thread`. The attribute writes happen on the worker thread, violating the main-thread-only write contract.

### Fix
Remove lines 365-366 from the worker body. Pass `frames` and `delays` as positional args through `safe_call_from_thread`:
```python
safe_call_from_thread(self.app, self._start_animation, frames, delays)
```
Update `_start_animation` signature to accept them:
```python
def _start_animation(self, frames: list, delays: list) -> None:
    self._frames = frames
    self._delays = delays
    ...
```

### Tests (1)
- `test_m_sv_4_worker_thread_does_not_mutate_state_directly`: patches `safe_call_from_thread` to a no-op capturing its arguments; runs the GIF-decode worker body synchronously (inline, not in a thread); asserts `widget._frames` and `widget._delays` remain unset (`not hasattr(widget, "_frames")`) at the point `safe_call_from_thread` is called; asserts `safe_call_from_thread` was called with 4 positional args: `(app, self._start_animation, frames_list, delays_list)` — i.e. `call_args[0][2]` is a non-empty list and `call_args[0][3]` is a non-empty list.

---

## M-SV-5 — `SubAgentPanel.child_count` never decrements on unmount

### Problem
`sub_agent_panel.py:225-229, 243-246`. `child_count` increments at line 229 (`self.child_count += 1`) on `add_child_panel` but there is no corresponding decrement when a child is removed. `_notify_child_complete` at line 245 checks `self._completed_child_count >= self.child_count > 0`; if a `ChildPanel` is unmounted before it signals completion, `child_count` stays inflated and `subtree_done` never fires.

### Fix
Add a `decrement_child_count()` method to `SubAgentPanel`:
```python
def decrement_child_count(self) -> None:
    """Called by a ChildPanel on unmount so child_count stays accurate."""
    if self.child_count > 0:
        self.child_count -= 1
```
Add a call to this from `ChildPanel.on_unmount` in `tool_panel/_child.py`. `ChildPanel` inherits `on_unmount` from `ToolPanel` (`tool_panel/_core.py:361`); override it in `ChildPanel`:
```python
def on_unmount(self) -> None:
    try:
        parent = self.parent
        if hasattr(parent, "decrement_child_count"):
            parent.decrement_child_count()
    except Exception:  # il-ex-1-exempt: parent may be unmounted; decrement is best-effort
        pass
    super().on_unmount()
```

### Tests (2)
- `test_m_sv_5_unmount_decrements_count`: instantiates a `SubAgentPanel` directly (no app context required); sets `child_count = 1` on the instance; instantiates a `ChildPanel` with `parent` set to the `SubAgentPanel` instance; calls `child_panel.on_unmount()` directly; asserts `sub_agent_panel.child_count == 0`.
- `test_m_sv_5_subtree_done_works_after_early_unmount`: instantiates a `SubAgentPanel` with `child_count = 2` and `_completed_child_count = 0`; calls `decrement_child_count()` once (simulating one child unmounting before completion); calls `_notify_child_complete("id", False, None)` once; asserts `subtree_done is True` (1 complete out of 1 remaining).

---

## M-SV-6 — Spinner `_helix_frame_cache` unbounded

### Problem
`services/spinner.py:37, 197-200`. `_helix_frame_cache` is a plain `dict[int, tuple[str, ...]]` with no size cap. In a long-running session with repeated terminal resizes, a new entry is added per unique `width_cells`, leaking indefinitely.

### Fix
Change `_helix_frame_cache` from `dict` to `collections.OrderedDict`. In `helix_spinner_frame` (line 197-200), after inserting a new entry, evict the oldest entry if the cache exceeds 32 entries:
```python
from collections import OrderedDict

# in __init__:
self._helix_frame_cache: OrderedDict[int, tuple[str, ...]] = OrderedDict()

# in helix_spinner_frame, after inserting:
if frames is None:
    frames = self.build_helix_frames(width_cells)
    self._helix_frame_cache[width_cells] = frames
    if len(self._helix_frame_cache) > 32:
        self._helix_frame_cache.popitem(last=False)
```

### Tests (1)
- `test_m_sv_6_cache_evicts_at_32_entries`: calls `helix_spinner_frame` with 33 distinct `width_cells` values (stubbing `build_helix_frames` to return a non-empty tuple); asserts `len(_helix_frame_cache) == 32` after the 33rd call and that the first key inserted is no longer present.

---

## M-SV-7 — BashService `exit_code=None` flows into `_finalize` on wait timeout

### Problem
`services/bash_service.py:147-150`. On `TimeoutExpired`, the current handler only logs ("leaving zombie") and does not kill the process. Execution continues to `exit_code = self._proc.returncode` (line 150), which is `None` for a still-running process. `None` then flows into `_finalize` via `safe_call_from_thread` at line 161.

### Fix
Replace lines 147-150:
```python
# before:
try:
    self._proc.wait(timeout=10.0)
except subprocess.TimeoutExpired:  # il-ex-1-exempt: leaving zombie is best-effort; returncode already captured
    _log.warning("BashService._exec_sync: proc.wait timed out after 10s; leaving zombie")
exit_code = self._proc.returncode
```
```python
# after:
try:
    self._proc.wait(timeout=10.0)
except subprocess.TimeoutExpired:
    self._proc.kill()
    _log.warning("BashService._exec_sync: proc.wait timed out after 10s; SIGKILL sent")
exit_code = self._proc.returncode
if exit_code is None:
    exit_code = -1
```
Remove the `il-ex-1-exempt` comment from the `TimeoutExpired` handler — the block now explicitly kills the process and logs, so it is not a swallow and needs no exemption tag.

### Tests (2)
- `test_m_sv_7_wait_timeout_escalates_to_kill`: patches `proc.wait` to raise `subprocess.TimeoutExpired`; asserts `proc.kill()` is called exactly once.
- `test_m_sv_7_none_returncode_becomes_minus_one`: patches `proc.wait` to raise `TimeoutExpired` and `proc.returncode` to remain `None` after kill; asserts `_finalize` is called with `exit_code=-1` (not `None`).

---

## L-SV-1 — `desktop_notify.py`: strip control chars before AppleScript

### Problem
`desktop_notify.py:93-99`. `json.dumps(body)` and `json.dumps(title)` do not strip ASCII control characters (U+0000–U+001F, excluding `\t`, `\n`, `\r` which `json.dumps` escapes). Raw control characters inside the JSON string literals are legal JSON but cause `osascript` to fail with a parse error on some macOS versions.

### Fix
Add a helper before line 93:
```python
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

def _strip_ctrl(s: str) -> str:
    return _CTRL_CHARS_RE.sub("", s)
```
Apply to both `title` and `body` at lines 93-97:
```python
sound_clause = f" sound name {json.dumps(_strip_ctrl(sound_name))}" if sound else ""
script = (
    f"display notification {json.dumps(_strip_ctrl(body))} "
    f"with title {json.dumps(_strip_ctrl(title))}"
    f"{sound_clause}"
)
```

### Tests (1)
- `test_l_sv_1_control_chars_stripped`: calls `_notify_macos` with a `body` containing `"\x01hello\x0bworld"`; patches `safe_run` to capture the osascript argument; asserts the captured script does not contain `\x01` or `\x0b`.

---

## L-SV-2 — `session_widgets.py`: unguarded `int()` on button id

### Problem
`session_widgets.py:122-123`. `idx = int(btn_id.split("-")[-1])` raises `ValueError` if `btn_id` does not end with a digit (e.g. malformed id from a future layout change). The `on_button_pressed` handler has no surrounding `try/except`.

### Fix
Wrap the conversion at line 123:
```python
try:
    idx = int(btn_id.split("-")[-1])
except ValueError:
    _log.warning("SessionBar: unexpected button id format %r", btn_id)
    return
```

### Tests (1)
- `test_l_sv_2_malformed_btn_id_returns`: calls `on_button_pressed` with `btn_id="sess-btn-abc"`; asserts no exception is raised and `switch_to_session` is not called.

---

## L-SV-3 — `services/clipboard.py`: cancel queued futures on spawn

### Problem
`services/clipboard.py:116-118`. `_spawn` captures `old_fut` but only logs when it is still running — it never calls `old_fut.cancel()`. For futures still queued (not yet started) on `_probe_executor`, `cancel()` prevents them from starting and frees a worker slot.

### Fix
Call `old_fut.cancel()` unconditionally after the log statement (line 118):
```python
old_fut = self._in_flight
if old_fut is not None and not old_fut.done():
    _log.debug("ClipboardService: previous probe still running; proceeding")
    old_fut.cancel()
```
No change to `_probe_executor`'s `max_workers=1` — it is already correct (single probe slot, `cancel_in_flight` guards re-entry).

### Tests (1)
- `test_l_sv_3_old_fut_cancel_called`: creates a `ClipboardService`, plants a mock `Future` as `_in_flight` with `done()` returning `False`; calls `_spawn`; asserts `future.cancel()` was called.

---

## L-SV-4 — `services/watchers.py`: overly broad `except Exception` on git subprocess

### Problem
`services/watchers.py:70`. The inner `except Exception` (lines 63-72) guards only the `subprocess.check_output(["git", "rev-parse", ...])` call. Catching bare `Exception` means a programmer error in that call path (e.g. incorrect `check_output` call signature) is silently swallowed and treated as "git not found". The expected failure modes for this block are `subprocess.CalledProcessError` (non-zero exit), `subprocess.TimeoutExpired` (timeout=5 exceeded), and `FileNotFoundError` (git binary not installed).

### Fix
Change line 70:
```python
# before:
except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore
```
```python
# after:
except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):  # il-ex-1-exempt: expected failure modes when git is absent or slow; safe to ignore
```
Note: the outer `except Exception` at line 77 (wrapping `WorkspaceTracker` construction and `safe_call_from_thread`) remains broad and logs with `exc_info=True` — this is correct and unchanged.

### Tests (1)
- `test_l_sv_4_unexpected_exception_propagates`: patches `subprocess.check_output` to raise `RuntimeError("unexpected")`; calls `_init_workspace_tracker()` on a `WatchersService` stub; asserts `_log.warning` (the outer handler) is called with `exc_info=True` — confirming `RuntimeError` propagated past the inner `except` tuple (where it was NOT caught) and was caught and logged by the outer `except Exception` at line 77.

---

## L-SV-5 — `services/browse.py`: `InlineMediaWidget` import inside loop

### Problem
`services/browse.py:268-269`. `from hermes_cli.tui.widgets import InlineMediaWidget as _IMW` and `from hermes_cli.tui.media_player import _short_url as _su` appear inside the `for widget in widgets:` loop body (inside the `else` branch of `rebuild_browse_anchors`). Python caches module imports after the first call but the `from ... import` statement incurs a dict lookup and attribute access on every iteration.

### Fix
Hoist the two imports to the top of `rebuild_browse_anchors` (before the widget loop), alongside the existing lazy imports for `_TH`, `_tool_group_cls`, etc.:
```python
try:
    from hermes_cli.tui.widgets import InlineMediaWidget as _IMW
    from hermes_cli.tui.media_player import _short_url as _su
except ImportError:
    _IMW = None  # type: ignore[assignment]
    _su = None
```
Remove lines 267-278's inner `try/except (ImportError, AttributeError)` block and replace with a simple `if _IMW is not None and isinstance(widget, _IMW):` guard.

### Tests (1)
- `test_l_sv_5_import_not_repeated_in_loop`: patches `hermes_cli.tui.browse.InlineMediaWidget` (the module-level name after hoisting) with `unittest.mock.patch`; calls `rebuild_browse_anchors` with a list of three widget stubs where none is an instance of the patched class; asserts the patched name is defined at the start of the call (i.e. `_IMW is not None`) and that `isinstance` is called exactly three times (once per widget) — not that the import statement is executed multiple times. This confirms the import does not repeat inside the loop.

---

## L-SV-6 — `services/spinner.py`: perf-alarm measure not in `try/finally`

### Problem
`services/spinner.py`: `_t0 = _time.perf_counter()` at line 46 starts a timing measurement, and the delta `_dt` is computed at line 123. If an exception is raised between those lines (e.g. inside the overlay update at line 112), `_dt` is never computed and `app._spinner_perf_alarm.observe(...)` at line 127 is skipped — the alarm silently stops tracking.

### Fix
Wrap lines 47-122 (the spinner body before the existing `_dt` computation) in a `try/finally` that always records the observation. The early `return` statements at lines 48-53 (no agent running, status streaming) will trigger the `finally` with a near-zero `_dt`, which is harmless. Keep the `_dt` computation and alarm call exclusively in the `finally` block; remove the current inline computation at line 123:
```python
_t0 = _time.perf_counter()
try:
    # ... existing body lines 47-122 (all code up to but not including _dt) ...
    pass
finally:
    _dt = (_time.perf_counter() - _t0) * 1000
    if _dt > 16:
        _log_lag(f"_tick_spinner took {_dt:.1f}ms")
    if app._spinner_perf_alarm is not None:
        app._spinner_perf_alarm.observe(
            _dt,
            detail=f"agent_running={app.agent_running} command_running={app.command_running}",
        )
```
Delete lines 123-130 (the current standalone `_dt` computation + alarm call) since they are now inside `finally`.

### Tests (1)
- `test_l_sv_6_perf_alarm_recorded_on_exception`: patches `overlay.update` to raise `RuntimeError`; calls `tick_spinner`; asserts `app._spinner_perf_alarm.observe` was still called with a non-negative `_dt` value.

---

## L-SV-7 — `services/error_taxonomy.py`: timeout regex matches substrings

### Problem
`services/error_taxonomy.py:31`. Current pattern `r"timed out|timeout"` (no word boundary) matches substrings such as `"timeouts"` or `"not-timeout-related"`. The correct intent is whole-word matching.

### Fix
Change line 31:
```python
# before:
(re.compile(r"timed out|timeout",         re.I), ErrorCategory.TIMEOUT),
```
```python
# after:
(re.compile(r"\b(?:timed out|timeout)\b", re.I), ErrorCategory.TIMEOUT),
```

### Tests (1)
- `test_l_sv_7_timeout_regex_word_boundary`: asserts `classify_error("connection timeouts exceeded", None) != ErrorCategory.TIMEOUT` (substring `"timeout"` inside `"timeouts"` must not match); asserts `classify_error("timed out", None) == ErrorCategory.TIMEOUT` (exact phrase still matches).

---

## L-SV-8 — `services/desktop_notify.py`: unnecessary `>= 32` sweep gate

### Problem
`desktop_notify.py:65-69`. The sweep that removes expired entries from `_last_fired` is guarded by `if len(_last_fired) >= 32`. This means the dict can hold up to 31 expired entries indefinitely (until the 32nd notification arrives). The guard was a micro-optimisation that adds complexity without measurable benefit — on every notify call the dict is already accessed for the dedup check, so an unconditional O(N) sweep with N ≤ `_MAX_TRACKED` is negligible.

### Fix
Remove the `if len(_last_fired) >= 32:` guard at line 66, making the sweep unconditional:
```python
# before:
if len(_last_fired) >= 32:
    cutoff = now - _DEDUP_WINDOW_S
    for k in [k for k, t in _last_fired.items() if t < cutoff]:
        del _last_fired[k]
```
```python
# after:
cutoff = now - _DEDUP_WINDOW_S
for k in [k for k, t in _last_fired.items() if t < cutoff]:
    del _last_fired[k]
```
The hard cap at line 71 remains unchanged.

### Tests (1)
- `test_l_sv_8_expired_entries_swept_below_32`: adds 10 entries to `_last_fired` with timestamps in the past (beyond `_DEDUP_WINDOW_S`); triggers one notification; asserts all 10 expired entries are removed (sweep fires regardless of dict length).

---

## L-SV-9 — `partial_json.py`: high-surrogate → literal → low-surrogate sequence

### Problem
`partial_json.py:184-187`. The sequence `\uD800` (high surrogate) followed by a literal character (not `\uDCxx`) clears `_pending_high` and emits U+FFFD (the replacement character, `�`). Then if `\uDC00` (low surrogate) follows, it arrives with no `_pending_high`, so it also emits U+FFFD. The total output is `�` + literal_char + `�`. This is correct behavior (the surrogate pair is broken by a literal), but it is not covered by a test.

Add a test to pin this contract. No production code change needed.

### Tests (1)
- `test_l_sv_9_high_surrogate_literal_low_surrogate`: feeds the parser the JSON string `'"\\uD800x\\uDC00"'` (a JSON string containing high surrogate, literal `x`, then low surrogate); calls `feed()` and collects the parsed result; asserts the output equals `'�x�'` (three code points: U+FFFD replacement char, literal `x`, U+FFFD replacement char) — not a combined surrogate pair codepoint.

---

## Implementation order

1. **M-SV-1, M-SV-7** — process/file resource fixes.
2. **M-SV-2, M-SV-4** — thread-safety fixes.
3. **M-SV-3** — narrow except.
4. **M-SV-5, M-SV-6** — counter/cache hygiene.
5. **L-SV-1..9** — batch.

---

## Test file layout

```python
class TestMSVResourceCleanup: ...      # M-SV-1 (1), M-SV-7 (2)  → 3
class TestMSVThreadSafety: ...         # M-SV-2 (2), M-SV-4 (1)  → 3
class TestMSVCorrectness: ...          # M-SV-3 (1), M-SV-5 (2), M-SV-6 (1)  → 4
class TestLSVPolish: ...               # L-SV-1..8 (1 each)  → 8
class TestLSVPartialJSON: ...          # L-SV-9 (1)  → 1
# Total: 19
```

