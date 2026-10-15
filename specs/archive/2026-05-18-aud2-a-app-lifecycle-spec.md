# App / Lifecycle — AUD2-AL Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-AL-1, H-AL-2, H-AL-3, M-AL-1..M-AL-12, L-AL-1..L-AL-8 (23 issues from `/tmp/audit_app_lifecycle.md`)
**Test file:** `tests/tui/test_aud2_al_app_lifecycle.py`
**Estimated tests:** 27

---

## Summary

Closes the 23 issues found by the 2026-05-18 v2 audit against the app
shell (`app.py`, `session_manager.py`, `state.py`, `pane_manager.py`,
`headless_session.py`, `services/sessions.py`, `services/lifecycle_hooks.py`).
Surface targets:

- Cross-thread / TOCTOU races in session writes and notify listeners.
- Modal-stack CSS state hygiene.
- Broad-except narrowings + missing `exc_info` on best-effort swallows.
- Dead code removal (`do_kill_session`).
- Two consistency fixes (`cli._cfg` vs `cli.config`, persistence hint
  text).

No new APIs. No concept-doc edits.

---

## H-AL-1 — `SessionIndex.write` TOCTOU: `app` reference captured outside the lock

### Problem
`hermes_cli/tui/session_manager.py:86-106`. `write()` captures
`app = self._app` at line 86, before entering `_thread_lock`. The
teardown path may set `self._app = None` (and `_unmounting = True`)
between line 86 and line 87. Inside the lock the code checks
`getattr(app, "_unmounting", False)` using the stale local `app`
reference — a concurrent null-out of `self._app` is not seen.

### Fix
Move `app = self._app` capture INSIDE the lock so it reads the final
value after teardown has a chance to null it out:

```python
with self._thread_lock:
    app = self._app          # read under lock (was line 86, before lock)
    self._pending_data = data
    self._dirty = True
    if self._pending_write_timer is not None:
        return
    if app is None or getattr(app, "_unmounting", False):
        self._pending_data = None
        self._dirty = False
        self._write_sync(data)
        return
    # ... existing timer-arm code unchanged ...
```

Remove line 86 (`app = self._app`) and insert `app = self._app` as the
first statement inside the `with self._thread_lock:` block.

### Tests (3)
- `test_h_al_1_write_during_unmount_routes_to_sync` — construct a `SessionIndex` with a stub app whose `_unmounting=True`; call `write("data")`; assert `_write_sync` is called and `_track_timer` is NOT called. (Tests the fixed code path where `app = self._app` is read under the lock and the guard fires immediately.)
- `test_h_al_1_write_normal_uses_timer` — stub app with `_unmounting=False`, call from main thread; assert `_track_timer` called exactly once and `_write_sync` NOT called.
- `test_h_al_1_app_none_routes_to_sync` — construct `SessionIndex` with `_app=None`; call `write("data")`; assert `_write_sync` called and `_track_timer` not called.

---

## H-AL-2 — `on_workspace_updated` references `ov` after swallowed `NoMatches`

### Problem
`hermes_cli/tui/app.py:1421-1430`. Pattern `try: ov = query_one(...); except NoMatches: pass` then `'ov' in locals()`. If the query raises, `ov` is undefined; the `'ov' in locals()` check works only because `pass` falls through — the perf-alarm `detail=` then logs `"overlay_visible=False"` even when the lookup failed (misleading observability).

### Fix
Capture a bool before the try and use it in the `detail=` string instead
of the `'ov' in locals()` expression:

```python
ov_visible = False
try:
    ov = self.query_one(WorkspaceOverlay)
    if ov.has_class("--visible"):
        ov_visible = True
        ov.refresh_data(tracker, event.snapshot)
except NoMatches:  # il-ex-1-exempt: best-effort DOM query; widget may not be mounted
    pass
apply_ms = (_t.perf_counter() - _t0) * 1000.0
if self._workspace_apply_perf_alarm is not None:
    self._workspace_apply_perf_alarm.observe(
        apply_ms,
        detail=f"entries={len(event.snapshot.entries)} overlay_visible={ov_visible}",
    )
```

Remove the `'ov' in locals()` expression entirely.

### Tests (2)
- `test_h_al_2_no_overlay_marks_not_visible` — patch `query_one` to raise `NoMatches`; call `on_workspace_updated`; assert the `detail=` string passed to `_workspace_apply_perf_alarm.observe` contains `overlay_visible=False`.
- `test_h_al_2_visible_overlay_marks_visible` — provide a stub overlay with `has_class("--visible") == True`; assert the `detail=` string contains `overlay_visible=True`.

---

## H-AL-3 — `_NotifyListener` legacy `app=None` branch bypasses marshalling

### Problem
`session_manager.py:354-367` (`__init__`) and `446-471` (`_handle`).
The `__init__` at lines 361-367 allows `app=None`: when `app is None`,
`self._on_event = on_event` is set directly (line 367). `_handle` at
line 459 calls `self._on_event(json.loads(line))` from a
`ThreadPoolExecutor` worker thread. When `app=None`, `on_event` is
invoked directly on the thread — no marshalling — which is a UI-mutation
footgun. No production caller uses `app=None`.

### Fix
Drop the legacy branch. Either:
1. Require `app` in `__init__` (raise `TypeError` on `None`), OR
2. Keep `app=None` allowed but require `on_event` to be a callable
   marked thread-safe via a sentinel attribute.

Choose (1). Update the docstring and remove the `self._on_event = on_event`
fallback at line 367. In `__init__`, replace:

```python
if app is not None:
    ...
    self._on_event = lambda ev: _scft(_a, _fn, ev)
else:
    self._on_event = on_event   # ← remove this branch
```

with:

```python
if app is None:
    raise TypeError("_NotifyListener requires app; pass app= to enable thread marshalling")
...
self._on_event = lambda ev: _scft(app, on_event, ev)
```

Also remove the `app=None` default from the `__init__` signature and update
the class docstring to remove the "app=None legacy" paragraph (lines 349-351).

There is exactly one production call site (`services/sessions.py:100-101`) and
it already passes `app=self.app` — no call-site changes needed.

### Tests (2)
- `test_h_al_3_app_none_raises` — construction with `app=None` raises `TypeError`.
- `test_h_al_3_app_provided_marshals_via_call_from_thread` — assert handler invoked through `safe_call_from_thread`.

---

## M-AL-1 — `do_kill_session` is dead duplicate

`services/sessions.py:424-443`. `do_kill_session` duplicates `kill_session_prompt`
(line 403) logic but is never called by production code. Delete the method.

Also delete the two test references that only check the method's existence:
- `test_services_wiring.py` — search for `do_kill_session` and remove
  the assertion.
- `test_app_forwarder_removal.py` — same.

Real callers go through `kill_session_prompt` (line 403).

**Tests (1):** `test_m_al_1_do_kill_session_removed` — assert `hasattr(SessionsService, 'do_kill_session') is False` (method was deleted).

---

## M-AL-2 — `pop_modal` leaves `--modal-suppressed` on popped overlay

`app.py:705-722` (`pop_modal`). When an overlay is mid-stack (not the
top), `push_modal` adds `--modal-suppressed` to it. If it is later
popped via `pop_modal` (e.g. dismiss without being re-raised to the top),
the removed overlay retains `--modal-suppressed`. After removal the
overlay may be re-mounted as a non-suppressed widget, leaving stale CSS.

After `self._modal_stack.remove(overlay)` succeeds (line 715), add a
best-effort class cleanup on the popped widget:

```python
try:
    self._modal_stack.remove(overlay)
except ValueError:  # unchanged
    return
try:
    overlay.remove_class("--modal-suppressed")  # ← add this
except Exception:  # il-ex-1-exempt: best-effort CSS class removal on popped overlay; widget may already be unmounted
    logger.debug("pop_modal: failed to clear suppression on popped overlay", exc_info=True)
if self._modal_stack:   # unchanged — restore predecessor
    ...
```

**Tests (1):** `test_m_al_2_popped_overlay_has_clean_classes` — push two overlays; pop the top; assert the popped overlay does NOT have `--modal-suppressed` class.

---

## M-AL-3 — `_flush_resize` not gated on `_unmounting`

`app.py:1132-1159`. `_flush_resize` runs after the debounce timer fires.
There is no guard against teardown — the timer can fire after `_unmounting`
is set, causing `_maybe_reload_emoji` and pane-layout mutations to run
against a dying app.

Add as the first statement in `_flush_resize` (line 1133, before the
`event = self._pending_resize` read):

```python
def _flush_resize(self) -> None:
    if getattr(self, "_unmounting", False):  # ← add this guard
        return
    event = self._pending_resize
    ...
```

`_unmounting` is set by Textual before `on_unmount`; `getattr` guard is
defensive in case a subclass omits the field.

**Tests (1):** `test_m_al_3_flush_resize_no_op_during_unmount` — set `app._unmounting=True` on a stub HermesApp; call `_flush_resize()`; assert `_pending_resize` is untouched and `_pane_manager.update_for_size` is NOT called.

---

## M-AL-4 — Hand-curated `wire_hooks` loop drift

`app.py:1792-1795`. The loop iterates a hardcoded tuple of services. If a
new service is registered in `_service_registry` but not added to this
tuple, its `wire_hooks` is silently skipped.

Replace lines 1792-1795:

```python
# Before
for _svc in (self._svc_lifecycle, self._svc_io, self._svc_tools,
             self._svc_sessions, self.feedback):
    if hasattr(_svc, "wire_hooks"):
        _svc.wire_hooks(h)
```

```python
# After
for _svc in self._service_registry.values():
    if hasattr(_svc, "wire_hooks"):
        _svc.wire_hooks(h)
```

All five services (`_svc_lifecycle`, `_svc_io`, `_svc_tools`,
`_svc_sessions`, `feedback`) are registered via `register_service()` at
app startup (lines 619, 641–644, 649), so the registry-driven loop covers
them all.

**Tests (1):** `test_m_al_4_wire_hooks_iterates_registry` — build a stub service with `wire_hooks`, insert it into a mock `_service_registry`; call `_register_lifecycle_hooks()`; assert `stub.wire_hooks` was called.

---

## M-AL-5 — `auto_mini_mode` toggle not persisted

`app.py:2218-2224` (`action_enable_auto_mini`). The method writes
`cli._cfg["display"]["auto_mini_mode"] = True` (in-memory dict only) but
the flash hint says `"Auto-mini ON  (/density full to disable)"` — no
"this session only" qualifier. Users may expect the setting to survive
restart.

Two options: persist via CLI config API, OR rename hint text. Choose
hint-text rename (smaller blast radius).

Change line 2224 from:
```python
self._flash_hint("Auto-mini ON  (/density full to disable)", 2.0)
```
to:
```python
self._flash_hint("Auto-mini ON  (this session only — /density full to disable)", 2.0)
```

**Tests (1):** `test_m_al_5_hint_text_session_only` — call `action_enable_auto_mini()` on a stub app; capture the string passed to `_flash_hint`; assert it contains `"this session only"`.

---

## M-AL-6 — `_emoji_reload_worker` ignores `_unmounting`

`app.py:1123-1130`. The inner `_emoji_reload_worker` function runs in a
`thread=True` worker. It calls `registry.reload_normalized(cpw, cph)` and
can post results back to the app, but there is no guard against
`_unmounting=True`. If teardown races with the debounce, the worker posts
to a dead app.

Add the unmounting guard as the first statement of `_emoji_reload_worker`
(inside the `@work(thread=True)` closure, before `registry = ...`):

```python
def _emoji_reload_worker() -> ...:
    if getattr(self, "_unmounting", False):  # ← add this
        return None
    try:
        registry = ...
```

**Tests (1):** `test_m_al_6_worker_skips_after_unmount` — set `app._unmounting=True`; call the worker; assert `registry.reload_normalized` is NOT called and return value is `None`.

---

## M-AL-7 — Startup error message dangles "see log for details"

`app.py:1285`. Current flash: `"Startup error — see log for details"`.
The phrase "see log for details" promises a log location without providing
one — a dead-end for users. Per CLAUDE.md exception-handling contract,
"see log for details" requires `_log.exception(...)` above it (which
already exists as `logger.exception("_startup_fn crashed")` at line 1282)
but the UX hint is still unhelpful.

Change line 1285 from:
```python
self, self._flash_hint, "Startup error — see log for details"
```
to:
```python
self, self._flash_hint, "Startup error — check ~/.hermes/logs/hermes.log"
```

**Tests (1):** `test_m_al_7_message_omits_dangling_phrase` — trigger the startup error path with a stub that raises; capture the string passed to `_flash_hint`; assert it does NOT contain `"see log for details"` and DOES contain `"hermes.log"`.

---

## M-AL-8 — `lc_session_resume_reset` swallows broad `Exception`

`services/sessions.py:672-681`. Two `except Exception` blocks swallow all
errors silently:

- Lines 673-676: `_timer.stop()` — only `AttributeError` is expected
  (timer may lack `.stop()` depending on version).
- Lines 678-681: `app.status_error = ""` — only `AttributeError` is
  expected (reactive may be absent during teardown).

Both blocks have `il-ex-1-exempt: ... intentional_fire_and_forget` but
emit no log. Fire-and-forget is only acceptable with a debug log.

Change both blocks:

```python
# block 1 (lines 673-676)
except AttributeError:  # il-ex-1-exempt: timer.stop() absent on some timer types; best-effort
    _log.debug("lc_session_resume_reset: timer.stop() failed", exc_info=True)

# block 2 (lines 678-681)
except AttributeError:  # il-ex-1-exempt: status_error reactive absent during teardown; best-effort
    _log.debug("lc_session_resume_reset: status_error reset failed", exc_info=True)
```

**Tests (1):** `test_m_al_8_logs_narrow_except` — provide a stub app with `status_error` that raises `AttributeError` when set; call `lc_session_resume_reset()`; assert `_log.debug` was called with `exc_info=True` and no `Exception` (non-AttributeError) propagates.

---

## M-AL-9 — `lc_session_switch_cleanup` swallow on agent.interrupt

`services/sessions.py:661-666`. The `except Exception: pass` block for
`app.cli.agent.interrupt()` (line 665) is tagged
`il-ex-1-exempt: ... intentional_fire_and_forget` but emits no log.
Per the exception-handling contract, fire-and-forget requires a debug log.

Change lines 664-666 from:
```python
            except Exception:  # il-ex-1-exempt: non-critical; failure is safe to ignore, intentional_fire_and_forget
                pass
```
to:
```python
            except Exception:  # il-ex-1-exempt: non-critical; agent.interrupt() may fail during shutdown — safe to skip
                _log.debug("lc_session_switch_cleanup: agent.interrupt() failed", exc_info=True)
```

**Tests (1):** `test_m_al_9_logs_interrupt_failure` — provide a stub `app.cli.agent` whose `interrupt()` raises `RuntimeError`; call `lc_session_switch_cleanup()`; assert `_log.debug` was called with `exc_info=True` and the exception did NOT propagate.

---

## M-AL-10 — `OutputJSONLWriter.load_lines` reads whole file

`headless_session.py:113-128`. `load_lines` calls `self._path.read_text().splitlines()`
which loads the entire file into memory. For a rotating JSONL log that can
reach `_MAX_ROWS` (2000) lines, the whole file is read before any line
is discarded.

Replace lines 117-118 with a streaming read capped at `_MAX_ROWS`:

```python
import itertools as _it
try:
    with self._path.open() as f:
        raw_lines = list(_it.islice(f, self._MAX_ROWS))
except OSError:
    logger.debug("HeadlessSession: failed to read output.jsonl", exc_info=True)
    return []
```

Then iterate `raw_lines` in place of the current inner loop. Remove the
outer `try/except OSError` block (it now wraps the file open). Note:
`self._MAX_ROWS` (not `self._max_lines` — that field does not exist;
the cap is stored as `_MAX_ROWS` per `__init__` line 38).

**Tests (1):** `test_m_al_10_streaming_read_caps_memory` — write a temp JSONL file with `_MAX_ROWS + 100` lines; call `load_lines()`; assert `len(result) <= _MAX_ROWS` and only the first `_MAX_ROWS` lines are returned.

---

## M-AL-11 — `pane_manager._apply_layout` broad-except

`pane_manager.py:293-309`. Two `except Exception` blocks cover DOM queries
that can only raise `NoMatches` (Textual query contract):

- Line 295: `app.query_one("#pane-row")` — only `NoMatches` expected.
- Line 307: `app.query_one("#pane-left/center/right")` — only `NoMatches` expected.

Change both:
```python
except Exception:   # line 295
```
→ `except NoMatches:`

```python
except Exception as exc:  # line 307
```
→ `except NoMatches as exc:`

**Tests (1):** `test_m_al_11_narrow_except` — verify that an unrelated `ValueError` raised by a patched `query_one` propagates out of `_apply_layout` (i.e., is NOT swallowed by the narrowed `except NoMatches`).

---

## M-AL-12 — `focus_pane_widget` two broad-excepts

`pane_manager.py:328-356`. Two `except Exception` blocks:

- Line 340: wraps `app.query_one(...)` + `child.focus()` — can raise
  `NoMatches` (query) or `AttributeError` (child without `.can_focus`).
- Line 355: wraps `app.feedback.flash(...)` — `FeedbackService.flash` can
  raise `NoMatches` (DOM) or `AttributeError` (service not yet set).

Change line 340:
```python
except Exception:
```
→ `except (NoMatches, AttributeError):`

Change line 355:
```python
except Exception:
```
→ `except (NoMatches, AttributeError):`

**Tests (1):** `test_m_al_12_narrow_except_focus` — verify that an unrelated `TypeError` raised by a patched `query_one` propagates out of `focus_pane_widget` (i.e., is NOT swallowed by the narrowed except).

---

## LOW (8) — individual fixes

### L-AL-1 — `refresh_known_skills` raises `AssertionError` instead of `ValueError`

`app_constants.py:54`. The function raises `AssertionError(f"skill name collides...")`.
`AssertionError` is conventionally reserved for programming errors caught by
`-O` optimised runs; callers expecting a clean collision signal should get
`ValueError`.

Change line 54:
```python
raise AssertionError(...)
```
→ `raise ValueError(f"skill name collides with built-in slash command: {overlap!r}")`

**Test:** `test_l_al_1_refresh_raises_value_error` — call `refresh_known_skills` with a name that collides with a built-in; assert `ValueError` is raised (not `AssertionError`).

---

### L-AL-2 — `_log_lag` opens a new file handle on every call

`app_utils.py:35`. `_log_lag` calls `open(log_dir / "lag.log", "a")` inside the
function body, allocating a new file descriptor per invocation. Convert to a
module-level `logging.FileHandler` that is initialised lazily on first call and
reused:

```python
_LAG_HANDLER: logging.FileHandler | None = None
_lag_logger = logging.getLogger("hermes.lag")

def _log_lag(msg: str) -> None:
    global _LAG_HANDLER
    try:
        if _LAG_HANDLER is None:
            from hermes_constants import get_hermes_home
            log_dir = get_hermes_home() / "logs"
            log_dir.mkdir(parents=True, exist_ok=True)
            _LAG_HANDLER = logging.FileHandler(log_dir / "lag.log")
            _lag_logger.addHandler(_LAG_HANDLER)
            _lag_logger.setLevel(logging.DEBUG)
        _lag_logger.debug(msg)
    except OSError:  # il-ex-1-exempt: best-effort lag logger; OSError on log dir creation skipped
        pass
```

Keep the `except OSError: pass` swallow (best-effort semantics unchanged).

Note: `_LAG_HANDLER` lazy init has a benign double-init race — if two
threads call `_log_lag` concurrently before `_LAG_HANDLER` is set, both
create a handler and only one wins. This is acceptable for a best-effort
diagnostics logger; adding a lock for a lag logger is not worth it.
The `global _LAG_HANDLER` write is atomic on CPython due to GIL, so the
only consequence is a brief window where two handlers are added to
`_lag_logger` — both will write, producing a duplicate line at most once.

**Test:** `test_l_al_2_lag_reuses_file_handle` — call `_log_lag` twice; assert `_LAG_HANDLER` is the same object after both calls (file handle reused, not reallocated on second call).

---

### L-AL-3 — `OverlayState.remaining` returns `int`, should return `float`

`state.py:27-29`. `remaining` returns `max(0, int(self.deadline - time.monotonic()))`.
The `int()` truncation discards sub-second resolution; callers that format the
value lose precision.

Change the property:
```python
@property
def remaining(self) -> float:
    """Seconds left before auto-dismiss (clamped to 0)."""
    return max(0.0, self.deadline - time.monotonic())
```

Update annotation from `-> int` to `-> float`. Callers that display the value
should call `int(...)` themselves.

**Test:** `test_l_al_3_remaining_returns_float` — construct an `OverlayState` with `deadline = time.monotonic() + 1.5`; assert `isinstance(state.remaining, float)` is True and `0.0 <= state.remaining <= 1.5`.

---

### L-AL-4 — `OverlayState.response_queue` has no `maxsize`

`state.py:24`. `response_queue: queue.Queue = field(repr=False)` — no
`maxsize`, so the queue is unbounded. Only one answer is ever put;
`maxsize=1` makes the intent explicit and prevents accidental double-put
from going undetected (second put would raise `queue.Full` rather than
silently enqueue a spurious answer that unblocks the next waiter).

Two parts to this fix:

1. Update ALL call sites that pass `response_queue=queue.Queue()` to pass
   `response_queue=queue.Queue(maxsize=1)`. Verified sites:
   - `services/commands.py:895` — `UndoOverlayState(...)` call
   - `services/commands.py:965` — second `UndoOverlayState(...)` call
   - `cli.py:12281, 12367, 12456, 12574` — `ChoiceOverlayState` /
     `SecretOverlayState` instantiations (outside tui/)
   - `hermes_cli/callbacks.py:85` — `response_queue=response_queue` (this
     is a pass-through from the agent; verify the `response_queue` origin
     and update there)

2. Add a comment on the field in state.py:
   ```python
   response_queue: queue.Queue = field(repr=False)  # caller must pass Queue(maxsize=1)
   ```
   (Do NOT add `default_factory` — `response_queue` is a required field
   and making it optional would hide missing call-site updates.)

**Test:** `test_l_al_4_queue_maxsize_is_one` — instantiate `UndoOverlayState` with `response_queue=queue.Queue(maxsize=1)`; assert `state.response_queue.maxsize == 1`; assert a second `put_nowait` raises `queue.Full`.

---

### L-AL-5 — `PaneHost` has `@runtime_checkable` but no isinstance probes use it

`pane_manager.py:30`. `@runtime_checkable` on the `PaneHost` Protocol adds
runtime overhead and signals to readers that `isinstance(x, PaneHost)` checks
exist. No callers perform such a check.

Remove the `@runtime_checkable` decorator (line 30) and the `runtime_checkable`
import from the `from typing import ...` line (line 8).

**Test:** `test_l_al_5_pane_host_not_runtime_checkable` — import `PaneHost`; assert `not getattr(PaneHost, "_is_runtime_protocol", False)` (or use `typing.get_protocol_members` — the concrete check is that `isinstance(object(), PaneHost)` raises `TypeError` rather than returning `False`).

---

### L-AL-6 — `init_sessions` uses `cli.config` while rest of codebase uses `cli._cfg`

`services/sessions.py:57`. Line 57: `cli_cfg = getattr(..., "config", None)`.
The attribute name `config` is inconsistent; all other service code accesses
`cli._cfg` for the config dict.

Change line 57:
```python
cli_cfg = getattr(getattr(self.app, "cli", None), "config", None) or {}
```
→
```python
cli_cfg = getattr(getattr(self.app, "cli", None), "_cfg", None) or {}
```

**Test:** `test_l_al_6_init_sessions_uses_cfg` — construct a stub app with `cli._cfg = {"sessions": {"enabled": True, "session_dir": "/tmp"}}` and `cli.config` absent; call `init_sessions()`; assert `_sessions_enabled` is True (cfg was found via `_cfg`).

---

### L-AL-7 — `_MAX_SOCK_PATH` ceiling is OS-dependent but unnecessarily high

`session_manager.py:242`. Current: `_MAX_SOCK_PATH = 104 if platform.system() == "Darwin" else 108`.
The `sockaddr_un.sun_path` limit is 104 bytes on macOS and 108 on Linux, but
leaving 4–8 bytes for the null terminator and separator is not accounted for.
A conservative safe ceiling of 100 bytes applies across all platforms and makes
the value self-documenting.

Replace line 242:
```python
_MAX_SOCK_PATH = 104 if platform.system() == "Darwin" else 108
```
→
```python
# POSIX sockaddr_un.sun_path: 104 bytes on macOS, 108 on Linux.
# Use 100 as a safe cross-platform ceiling with room for null terminator.
_MAX_SOCK_PATH = 100
```

Remove the `platform` import if it is only used for this constant (check with
`grep -n "^import platform\|platform\." session_manager.py`).

**Test:** `test_l_al_7_max_sock_path_ceiling` — assert `session_manager._MAX_SOCK_PATH == 100`; assert `SessionManager.validate_socket_path` raises `ValueError` for a path of length 101.

---

### L-AL-8 — `_get_branch` broad-except

`headless_session.py:183`. `except Exception` catches anything; only
`subprocess.SubprocessError` (covers `CalledProcessError`, `TimeoutExpired`) and
`OSError` (covers `FileNotFoundError` when `git` is absent) are expected.

Change line 183:
```python
except Exception:
```
→ `except (subprocess.SubprocessError, OSError):`

**Test:** `test_l_al_8_get_branch_narrow_except` — patch `subprocess.run` to raise `ValueError`; call `_get_branch()`; assert `ValueError` propagates (NOT swallowed by the narrowed except).

---

## Implementation order

1. **H-AL-1, H-AL-3** — race-class bugs, do first (independent files:
   `session_manager.py` only).
2. **H-AL-2, M-AL-3, M-AL-6, M-AL-2, M-AL-4, M-AL-5, M-AL-7** — all
   `app.py` changes in one edit pass. M-AL-3 and M-AL-6 are guards (add
   early returns). M-AL-4 requires verifying all five services are in
   `_service_registry` before replacing the tuple.
3. **M-AL-1** — delete `do_kill_session` from `services/sessions.py` and
   remove the two test references.
4. **M-AL-8/9** — `services/sessions.py` except narrowings (same file, do
   together).
5. **M-AL-10** — `headless_session.py` streaming read.
6. **M-AL-11/12** — `pane_manager.py` except narrowings (same file).
7. **L-AL-1** — `app_constants.py` (single line change).
8. **L-AL-2** — `app_utils.py` (new module-level handler).
9. **L-AL-3/4** — `state.py` (same class, do together).
10. **L-AL-5** — `pane_manager.py` (decorator + import removal).
11. **L-AL-6** — `services/sessions.py` (attribute name change).
12. **L-AL-7** — `session_manager.py` (constant + import check).
13. **L-AL-8** — `headless_session.py` (except narrowing).

---

## Test file layout

```python
# tests/tui/test_aud2_al_app_lifecycle.py

class TestHAL1WriteTimerTOCTOU: ...           # 3 (app ref captured outside lock)
class TestHAL2WorkspaceUpdatedOvLocals: ...   # 2 (ov_visible bool replaces locals())
class TestHAL3NotifyListenerAppRequired: ...  # 2 (TypeError on app=None)
class TestMALDeadCode: ...                    # 1 (do_kill_session removed)
class TestMALModalCSS: ...                    # 1 (popped overlay cleaned)
class TestMALFlushResizeGuard: ...            # 1 (unmounting guard)
class TestMALWireHooksRegistry: ...           # 1 (registry-driven loop)
class TestMALAutoMiniHint: ...                # 1 (session-only hint text)
class TestMALWorkerUnmountGuard: ...          # 1 (emoji worker guard)
class TestMALStartupMessage: ...              # 1 (log path hint)
class TestMALExceptNarrow: ...                # 4 (M-AL-8/9/11/12)
class TestMALStreamingRead: ...               # 1 (M-AL-10)
class TestLALPolish: ...                      # 8 (L-AL-1..8, one each)
# Total: 27
```

Mocks per existing AUD pattern (no full app runs).
