# Spec TDB-H: Input / Composer Exception Discipline
**Status:** IMPLEMENTED  
**Refs:** tui_audit_report.md §H-IN-1..H-IN-10

---

## Problem

Ten HIGH defects in the input/composer subsystem, primarily around silent data loss and wrong exception handling:

1. **H-IN-1** — `_stash_draft_before_inject`: all exceptions swallowed at debug; user's draft text silently lost on stash failure.
2. **H-IN-2** — `_restore_draft_after_dismiss`: `_draft_before_inject = None` runs unconditionally; restore failure destroys the stash, preventing any retry.
3. **H-IN-3** — Drop-detection `except Exception` at Enter falls through to text-submit with only debug log; file-drop intent silently becomes plain text.
4. **H-IN-4** — Drag-paste `_on_paste` resolution exception swallowed with no log.
5. **H-IN-5** — `_load_history` `OSError: pass`; history silently emptied on disk error.
6. **H-IN-6** — History rollback on write failure catches `IndexError`/`ValueError` silently; in-memory history can be left corrupt.
7. **H-IN-7** — `_resolve_assist` PICKER rollback calls `_dismiss_skill_picker()` explicitly then routes through `_resolve_assist_to_none()` which calls `_dismiss_skill_picker()` a second time; double teardown.
8. **H-IN-8** — `_cached_wd`/`_cached_wd_key` are class-level; all instances share the initial `None`/`""` state, enabling false cache hits across instances (e.g., in test environments with multiple widget stubs).
9. **H-IN-9** — On `run_worker` failure, `_write_fn()` called synchronously on event loop (disk I/O blocks). DA-F criterion 3 violated.
10. **H-IN-10** — Enter-with-overlay swallows completion `accept_autocomplete` exception; `/cmd` text submits as chat message.

---

## Success Criteria

- Draft stash/restore failures log at `_log.warning` with `exc_info=True`; restore failure does NOT clear the stash.
- Drop-detection and drag-paste failures log at `_log.warning`; the fallback behavior is documented.
- History load failure logs at `_log.warning` with `exc_info=True`; no silent empty.
- History rollback failure logs at `_log.warning`; in-memory history is not left corrupt.
- `_resolve_assist` PICKER rollback does not double-invoke overlay teardown.
- `_cached_wd`/`_cached_wd_key` moved to instance scope in `__init__`; cache already invalidated per-call via `cache_key = f"{cursor}:{fragment}"` — no additional KIND-change invalidation needed.
- History write fallback does not perform disk I/O on the event loop; on `run_worker` failure the error is logged and the write is skipped.
- Completion `accept_autocomplete` exception logs at `_log.warning` before falling through to submit.
- Targeted tests green.

---

## Issues Catalogue

### H-1 (HIGH) — _stash_draft debug-level swallow
**File:** `hermes_cli/tui/_composer_shared.py:34` (stash except) and `:45` (restore `_draft_before_inject = None`)  
**Problem:**
```python
def _stash_draft_before_inject(self):
    try:
        ...
    except Exception:
        _log.debug("_stash_draft_before_inject: HermesInput not found", exc_info=True)
        self._draft_before_inject = None
```
Debug-only log means stash failures are invisible in production. Restore clears `_draft_before_inject` unconditionally:
```python
def _restore_draft_after_dismiss(self):
    if self._draft_before_inject is not None:
        try:
            from hermes_cli.tui.input.widget import HermesInput
            inp = self.app.query_one(HermesInput)
            inp.load_text(self._draft_before_inject)
        except Exception:
            _log.debug("_restore_draft_after_dismiss: HermesInput not found", exc_info=True)
    self._draft_before_inject = None  # WRONG: runs unconditionally — clears stash even on failure
```
**Fix (stash):**
```python
def _stash_draft_before_inject(self):
    try:
        from hermes_cli.tui.input.widget import HermesInput
        inp = self.app.query_one(HermesInput)  # note: self.app.query_one, not self.query_one
        history_idx = getattr(inp, "_history_idx", None)
        text = getattr(inp, "text", None)
        if history_idx == -1 and text is not None:
            self._draft_before_inject = text
        else:
            self._draft_before_inject = None
    except Exception:
        _log.warning("_stash_draft_before_inject failed; draft not stashed", exc_info=True)
        self._draft_before_inject = None
```
**Fix (restore):**
```python
def _restore_draft_after_dismiss(self):
    draft = self._draft_before_inject
    try:
        if draft is not None:
            from hermes_cli.tui.input.widget import HermesInput
            inp = self.app.query_one(HermesInput)  # note: self.app.query_one
            inp.load_text(draft)
        self._draft_before_inject = None  # only clear on success path
    except Exception:
        _log.warning("_restore_draft_after_dismiss failed; stash preserved for retry", exc_info=True)
        # Do NOT clear _draft_before_inject — preserve for potential retry
```
**Test:** `test_restore_draft_preserves_stash_on_failure` — mock `query_one` to raise; call `_restore_draft_after_dismiss`; assert `_draft_before_inject` is not None after failure.

### H-2 (HIGH) — Drop-detection fallthrough with no log
**File:** `hermes_cli/tui/input/widget.py:694`  
**Problem:** Enter keypress runs `detect_file_drop_text(raw)` inside `except Exception` with only a `_log.debug` (line 695). Falls through to submit, treating raw path text as a message — debug-only log means the failure is invisible unless debug logging is on.  
**Fix:**
```python
try:
    drop_info = detect_file_drop_text(raw)
    if drop_info is not None:
        ...handle drop...
        return
except Exception:
    _log.warning("detect_file_drop_text failed; treating as plain submit", exc_info=True)
    # No flash — this is a background detect call; user may not know it was a drop
```
**Test:** `test_drop_detection_failure_logged` — mock `detect_file_drop_text` to raise; press Enter; assert warning logged; assert submit called (fallthrough is correct).

### H-3 (HIGH) — Drag-paste resolution no log
**File:** `hermes_cli/tui/input/widget.py:860`  
**Problem:** `_on_paste` catches `Exception` from `resolve_dropped_paths` with `# il-ex-1-exempt: drag parse failed — fallback to plain text paste` and sets `resolution = None`. No log at any level — silent swallow. The exempt comment must be updated to reference the new warning log.  
**Fix:**
```python
except Exception:
    _log.warning("resolve_dropped_paths failed; treating as plain text paste", exc_info=True)
    resolution = None
```
Update the `il-ex-1-exempt` comment to: `# il-ex-1-exempt: drag parse failed — fallback to plain text paste; logged above`.  
**Test:** `test_drag_paste_failure_logged` — mock `resolve_dropped_paths` to raise `ValueError`; call `_on_paste` with a paste event; assert `_log.warning` called with `exc_info=True`; assert `resolution` falls through to the plain-paste path.

### H-4 (HIGH) — _load_history OSError silent empty
**File:** `hermes_cli/tui/input/_history.py:111`  
**Problem:** `except OSError: self._history = []` with `# il-ex-1-exempt: swallow` — no log at any level. History silently becomes empty on any disk error (permission denied, I/O error, etc.). Also: the `except` only catches `OSError`, but `read_text` on a corrupt file may raise `UnicodeDecodeError`; the existing `errors="replace"` argument handles that, so `OSError` scope is correct.  

Note: `_history.py` already imports `os` at the top (line 5) — do NOT add a second `import os` inside the except block.  
**Fix:**
```python
except OSError:
    _log.warning("failed to load history from %s; starting fresh", _HISTORY_FILE, exc_info=True)
    # Optionally rename to .bak to preserve corrupted file for inspection
    try:
        os.rename(_HISTORY_FILE, str(_HISTORY_FILE) + ".bak")
    except OSError:
        pass
    self._history = []
```
Remove the existing `# il-ex-1-exempt: swallow` comment; it is no longer accurate.  
**Test:** `test_load_history_oserror_logged` — mock `Path.read_text` (or `_HISTORY_FILE.read_text`) to raise `PermissionError`; call `_load_history`; assert `_log.warning` called with `exc_info=True`; assert `self._history == []`.

### H-5 (HIGH) — History rollback silent corrupt
**File:** `hermes_cli/tui/input/_history.py:165-166`  
**Problem:** `except (IndexError, ValueError): pass` with `# il-ex-1-exempt: swallow` — no log. The rollback can fail (e.g. if `_history.pop()` raises `IndexError` because a concurrent writer already mutated the list), leaving in-memory history with a duplicate or missing entry.  
**Fix:**
```python
except (IndexError, ValueError):
    _log.warning("history rollback failed; resetting in-memory history to avoid corruption", exc_info=True)
    # Reset to empty to guarantee a clean state; the next save will rebuild from scratch.
    self._history = []
```
The recovery strategy is **reset to empty** — `list(self._history)` would only create a shallow copy of the already-corrupt list and would not fix the corruption. Resetting to `[]` is the only guaranteed clean state after a partial mutation.  
Remove the existing `# il-ex-1-exempt: swallow` comment.  
**Test:** `test_history_rollback_failure_logged` — set `_self._history = []` before the test so `_history.pop()` raises `IndexError`; call the inner `_write_fn()` directly (captured via closure inspection or by injecting a stub `_write_fn`); trigger the rollback block; assert `_log.warning` called; assert `self._history == []`.

### H-6 (HIGH) — _resolve_assist PICKER rollback double _dismiss_skill_picker
**File:** `hermes_cli/tui/input/widget.py:538-556`  
**Problem:** In the PICKER rollback path (`if not opened:`), `_dismiss_skill_picker()` is called at line 541, then `_resolve_assist_to_none()` is called at line 543. `_resolve_assist_to_none()` calls `_resolve_assist(AssistKind.NONE)`, which, because `self.assist` is still `AssistKind.PICKER` at that point (the single write site at line 560 was not reached), enters the `elif current is AssistKind.PICKER:` tear-down branch at line 494 and calls `_dismiss_skill_picker()` a second time.

Adding a guard `if self.assist == AssistKind.NONE: return` to `_resolve_assist_to_none` would NOT fix this — `self.assist` is still PICKER when `_resolve_assist_to_none` is called, so the guard never fires.

**Fix:** Remove the explicit `self._dismiss_skill_picker()` call at line 541 from the rollback path; `_resolve_assist_to_none()` (→ `_resolve_assist(NONE)`) will perform the PICKER tear-down (including `_dismiss_skill_picker()`) as part of its normal tear-down logic. The comment about "defensively dismiss any partially-mounted picker" was the original rationale for the explicit call; if this defensive behavior is still required, it must be added inside `_dismiss_skill_picker()` itself (idempotent guard), not duplicated at call sites.

```python
if not opened:
    # CMO4-7: _resolve_assist_to_none handles PICKER tear-down (incl. _dismiss_skill_picker)
    # Do NOT call _dismiss_skill_picker() here — it would cause a double-dismiss.
    self._resolve_assist_to_none()
    # CO-4: clear _path_overlay_pending ...
    ...
```
**Test:** `test_resolve_assist_picker_rollback_no_double_teardown` — mock `_dismiss_skill_picker`; mock `_open_skill_picker` to return False; call `_resolve_assist(AssistKind.PICKER)`; assert `_dismiss_skill_picker` called exactly once.

### H-7 (HIGH) — _cached_wd class-level, not per-instance
**File:** `hermes_cli/tui/input/_path_completion.py:143-144`  
**Problem:** `_cached_wd` and `_cached_wd_key` are declared as class-level attributes (lines 143-144). All instances share the same cache until one instance writes to `self._cached_wd`, at which point Python creates an instance attribute — but the initial shared state can produce false cache hits in tests and any environment where multiple `_PathCompletionMixin` instances coexist.

Note: `_PathCompletionMixin` has NO `__init__` currently. The fix must create one. Since `_PathCompletionMixin` participates in MRO with Textual widget classes, the new `__init__` must call `super().__init__(*args, **kwargs)` to preserve cooperative multiple inheritance.

**Caller audit:** `_PathCompletionMixin` is used in the `HermesInput` class hierarchy. Verify that `HermesInput.__init__` calls `super().__init__()` so the new `_PathCompletionMixin.__init__` is reached. If not, add the `super()` call to `HermesInput.__init__`.

**Fix:** Add `__init__` to `_PathCompletionMixin`:
```python
def __init__(self, *args: object, **kwargs: object) -> None:
    super().__init__(*args, **kwargs)
    self._cached_wd: "Path | None" = None
    self._cached_wd_key: str = ""
```
Remove the class-level declarations at lines 143-144.

**Invalidation:** The existing `_working_directory()` method already invalidates the cache by comparing `cache_key = f"{cursor}:{fragment}"` on every call — no additional invalidation is required on `_path_search_token` bump. The class-level declaration is the only problem.

**Test:** `test_cached_wd_per_instance` — create two `_PathCompletionMixin` instances (or subclass stubs); set `_cached_wd` on one; assert the other's `_cached_wd` is still `None`.

### H-8 (HIGH) — History write fallback does disk I/O on event loop
**File:** `hermes_cli/tui/input/_history.py:170-178`  
**Problem:** The existing `except Exception` on `app.run_worker(...)` (line 177) has `# il-ex-1-exempt: app not attached in tests — fall back to synchronous write` and calls `_write_fn()` synchronously. The comment acknowledges this is a test-only path, but the fallback is still synchronous disk I/O on the event loop, violating DA-F criterion 3.

The synchronous fallback path must be removed for production code. Test code that needs history persistence should either use a mocked `run_worker` or call `_write_fn()` directly from the test setup.

**Fix:**
```python
try:
    self.app.run_worker(  # type: ignore[attr-defined]
        _write_fn,
        thread=True,
        group="history-save",
        exclusive=True,
    )
except Exception:
    _log.warning(
        "history write worker scheduling failed; history not persisted this cycle",
        exc_info=True,
    )
    # Do NOT fall back to synchronous write — that blocks the event loop (DA-F criterion 3).
    # The in-memory rollback in _write_fn's OSError handler will not run; the in-memory
    # history is left with the appended entry, which is acceptable.
```
Remove the `# il-ex-1-exempt` comment from the except block; replace with the new log+skip pattern.  
**Test:** `test_history_write_worker_failure_no_sync_io` — mock `self.app.run_worker` to raise `RuntimeError`; call `_save_to_history("x")`; assert `_write_fn` is NOT called synchronously; assert `_log.warning` called.

### H-9 (HIGH) — Completion accept exception falls through to submit silently
**File:** `hermes_cli/tui/input/widget.py:698-711`  
**Problem:** The `action_accept_autocomplete()` call at line 708 is inside a `try` block (lines 698-711) whose `except Exception` at line 710 has `# il-ex-1-exempt: VirtualCompletionList absent — fallback to submit, intentional_fire_and_forget`. The exception handler catches ALL exceptions from the entire `try` block (including the `screen.query_one(VirtualCompletionList)` call AND `action_accept_autocomplete()`), logging nothing. If `action_accept_autocomplete` raises, the intent is silently discarded and `action_submit()` fires instead.

**Fix:** Split the try/except so the overlay query and the accept call are handled separately:
```python
if self._completion_overlay_active_for_navigation():
    try:
        from hermes_cli.tui.completion_list import VirtualCompletionList
        clist = self.screen.query_one(VirtualCompletionList)
        is_exact_slash = raw.startswith("/") and raw in getattr(self, "_slash_commands", [])
        highlighted_is_typed = False
        if is_exact_slash and 0 <= clist.highlighted < len(clist.items):
            item = clist.items[clist.highlighted]
            if hasattr(item, "command"):
                highlighted_is_typed = item.command.strip() == raw.strip()
        if clist.highlighted >= 0 and not highlighted_is_typed:
            try:
                self.action_accept_autocomplete()
                return
            except Exception:
                _log.warning(
                    "action_accept_autocomplete failed; falling through to submit",
                    exc_info=True,
                )
                # Fall through to action_submit() below
    except Exception:  # il-ex-1-exempt: VirtualCompletionList absent — fallback to submit, intentional_fire_and_forget
        pass
```
**Test:** `test_accept_autocomplete_failure_logs_warning` — mock `action_accept_autocomplete` to raise `RuntimeError`; set `assist = AssistKind.OVERLAY`; mock `query_one(VirtualCompletionList)` to return a stub with `highlighted=0, items=["x"]`; trigger Enter; assert `_log.warning` called; assert `action_submit` called.

---

## Implementation Order

1. H-2, H-3 (drop/paste log — one-line changes, highest user-visibility)
2. H-4 (history load log)
3. H-5 (history rollback log)
4. H-8 (no sync I/O on fallback)
5. H-1 (stash/restore fix — slightly more complex)
6. H-9 (completion fallthrough log)
7. H-6 (remove explicit `_dismiss_skill_picker()` from PICKER rollback)
8. H-7 (class → instance scope for `_cached_wd`; verify `HermesInput.__init__` calls `super().__init__()`)

---

## Tests Required

| Test | File | Key assertion |
|---|---|---|
| `test_restore_draft_preserves_stash_on_failure` | `tests/tui/test_composer.py` | stash not cleared on restore failure |
| `test_drop_detection_failure_logged` | `tests/tui/test_composer.py` | warning logged; fallthrough to submit |
| `test_drag_paste_failure_logged` | `tests/tui/test_composer.py` | warning on paste resolution failure |
| `test_load_history_oserror_logged` | `tests/tui/test_composer.py` | warning on history load OSError |
| `test_history_rollback_failure_logged` | `tests/tui/test_composer.py` | warning on rollback failure |
| `test_cached_wd_per_instance` | `tests/tui/test_composer.py` | class isolation |
| `test_history_write_worker_failure_no_sync_io` | `tests/tui/test_composer.py` | no sync I/O on worker failure |
| `test_accept_autocomplete_failure_logs_warning` | `tests/tui/test_composer.py` | warning logged; submit fires |
| `test_resolve_assist_picker_rollback_no_double_teardown` | `tests/tui/test_composer.py` | `_dismiss_skill_picker` called exactly once |
