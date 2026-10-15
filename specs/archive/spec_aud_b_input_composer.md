# Input Composer — Bug Fixes Spec

**Status:** IMPLEMENTED  
**Date:** 2026-05-18  
**Branch base:** `feat/textual-migration`  
**Addresses:** H-IC-1, H-IC-2, H-IC-3, H-IC-4, M-IC-9  
**Test file:** `tests/tui/test_aud_b_input_composer.py`  
**Estimated tests:** 20  

---

## Summary

Four HIGH bugs in the input subsystem: the paste-in-flight lock can never release if the clipboard subprocess errors or times out; the `_path_overlay_pending` flag is not cleared when `_resolve_assist(NONE)` runs, causing a dismissed path-completion overlay to re-open on debounced batch arrival; a history worker scheduling failure leaves the in-memory list mutated without rollback (ghost suggestions); and `_dismiss_skill_picker` calls `picker.dismiss()` which does not exist on `SkillPickerOverlay`, crashing the assist-mode transition. One medium issue is bundled: `_slash_parse.py` unclosed-quote fallback not surfaced to the user.

---

## H-IC-1 — Paste-in-flight lock never released on subprocess error or timeout

### Problem

`input/widget.py:305-311`: `safe_run` is invoked with only `on_success=self._handle_paste_result`. No `on_error` or `on_timeout` callback is supplied. When `xclip`/`wl-paste` errors or times out, `_handle_paste_result` is never called, `_paste_in_flight` stays `True`, and subsequent middle-click paste is permanently dead for the session.

### Fix

Add failure callbacks:

```python
# input/widget.py, _on_click middle-click path (~line 308):
safe_run(
    cmd,
    on_success=self._handle_paste_result,
    on_error=lambda exc, stderr: self._handle_paste_result(""),
    on_timeout=lambda elapsed: self._handle_paste_result(""),
)
```

`_handle_paste_result("")` already handles empty string gracefully (clears the lock without inserting text).

### Behavior table

| Event | Before | After |
|-------|--------|-------|
| Subprocess succeeds | Lock released ✓ | Lock released ✓ |
| Subprocess errors | Lock stuck True | Lock released via `on_error` |
| Subprocess times out | Lock stuck True | Lock released via `on_timeout` |
| Terminal paste arrives during subprocess | Lock cleared by `_on_paste` | Unchanged (existing behaviour) |

### Tests (4)

- `test_paste_lock_released_on_subprocess_error` — invoke `on_error` callback; assert `_paste_in_flight == False`
- `test_paste_lock_released_on_subprocess_timeout` — invoke `on_timeout` callback; assert `_paste_in_flight == False`
- `test_paste_lock_released_on_success` — invoke `on_success("")`; assert `_paste_in_flight == False`
- `test_paste_lock_prevents_concurrent_clicks` — with lock held, second `on_click` exits early without scheduling

---

## H-IC-2 — `_path_overlay_pending` not cleared on `_resolve_assist(NONE)` — overlay re-opens after dismiss

### Problem

`input/widget.py:499-505`: the NONE branch of `_resolve_assist` dismisses the completion overlay and clears `assist` state, but does NOT clear `_path_overlay_pending`. A debounced `on_path_search_provider_batch` that fires after dismiss sees `_path_overlay_pending=True` and re-promotes `assist=OVERLAY`, re-opening the overlay the user just dismissed.

`_show_path_completions` sets `_path_overlay_pending=True` and bumps `_path_search_token` (line ~258-278 of `_path_completion.py`). The OVERLAY branch of `_resolve_assist` clears `_path_overlay_pending` (lines 521-525). The NONE branch does not.

### Fix

After the NONE branch body in `_resolve_assist` (`input/widget.py:499-505`), add:

```python
self._path_overlay_pending = False
self._path_search_token += 1  # invalidates any in-flight batch
```

This mirrors what the OVERLAY branch already does.

### Tests (4)

- `test_path_overlay_pending_cleared_on_resolve_none` — call `_resolve_assist(NONE)` with `_path_overlay_pending=True`; assert it is `False` after
- `test_path_overlay_token_bumped_on_resolve_none` — assert `_path_search_token` incremented
- `test_debounced_batch_ignored_after_dismiss` — simulate `on_path_search_provider_batch` with stale token; assert assist stays NONE
- `test_path_overlay_pending_cleared_by_overlay_branch_still_works` — OVERLAY branch still clears (no regression)

---

## H-IC-3 — History worker scheduling failure leaves in-memory list mutated without rollback

### Problem

`input/_history.py:135-189`: `self._history.append(text)` runs at line 136. Later, `self.app.run_worker(...)` is called at line 178-183. If scheduling raises, the `except Exception` at line 184 logs but never rolls back the `append`. The in-memory list now claims an entry that was never persisted to disk — ghost suggestions for the rest of the session.

### Fix

The actual code already captures `_removed_idx` and the dedup-removed entry for the `_write_fn` OSError rollback (lines 129–170). The scheduling `except` block at line 184 needs the same rollback — mirror the `_write_fn` pattern exactly:

```python
# _history.py, _save_to_history — scheduling except block (lines 184-189)
except Exception:
    _log.warning(
        "history write worker scheduling failed; rolling back in-memory mutation",
        exc_info=True,
    )
    try:
        self._history.pop()  # undo the append at line 136
        if _removed_idx is not None:
            self._history.insert(_removed_idx, text)  # reinsert dedup-removed entry
    except (IndexError, ValueError):
        _log.warning("history rollback failed; resetting in-memory history", exc_info=True)
        self._history = []
    # Do NOT fall back to synchronous write — DA-F criterion 3 forbids event-loop disk I/O.
```

No changes to the append/dedup flow above. `_removed_idx` is already captured at line 129 and `text` is already in scope; the rollback just needs to use them.

Note: `_removed_entry` need not be stored separately — `text` is the entry that was removed (dedup removes the identical string), so `self._history.insert(_removed_idx, text)` is correct and matches the `_write_fn` rollback at line 170.

### Tests (4)

- `test_history_rollback_on_scheduling_failure` — mock `run_worker` to raise; assert `_history` unchanged after call
- `test_history_rollback_restores_duplicate_removed_entry` — entry already exists in history (duplicate); scheduling fails; assert the previously removed duplicate is restored at its original index
- `test_history_append_survives_successful_schedule` — normal path; assert entry persists
- `test_history_scheduling_failure_logged_at_warning` — assert `_log.warning` called with `exc_info=True`

---

## H-IC-4 — `_dismiss_skill_picker` calls `picker.dismiss()` — AttributeError crashes assist transition

### Problem

`input/widget.py:453-460`: `picker.dismiss()` is called on a `SkillPickerOverlay` instance. `SkillPickerOverlay` has `dismiss_overlay()` (from `ModalOverlayMixin`) and `action_dismiss_picker()`, but no `dismiss()` method. Textual's `Widget.dismiss()` is the modal-screen API, absent on plain widgets. The `AttributeError` propagates through `_resolve_assist`'s PICKER teardown branch (line ~495) and crashes the assist-mode transition, leaving the picker visible and `assist` in a bad state.

### Fix

```python
# input/widget.py, _dismiss_skill_picker
def _dismiss_skill_picker(self) -> None:
    try:
        picker = self.query_one(SkillPickerOverlay)
        picker.dismiss_overlay()  # was: picker.dismiss()
    except NoMatches:
        pass  # il-ex-1-exempt: picker not mounted; safe to skip
```

### Tests (3)

- `test_dismiss_skill_picker_calls_dismiss_overlay` — mock `SkillPickerOverlay.dismiss_overlay`; assert called once
- `test_dismiss_skill_picker_no_mounted_picker` — `query_one` raises `NoMatches`; assert no exception propagates
- `test_picker_teardown_completes_assist_transition` — full `_resolve_assist(NONE)` path with PICKER active; assert `assist` reaches NONE after call

---

## M-IC-9 — Unclosed-quote in slash command not surfaced to user

### Problem

`services/_slash_parse.py:30-35`: unclosed quotes log `_log.warning` then silently fall back to whitespace split. The user sees their command parsed differently from what they typed with no indication.

### Fix

`parse_slash_command` is a module-level function in `services/_slash_parse.py` — it has no access to the app. Add an optional `flash_fn` parameter and pass it from the call site in `services/commands.py`.

**`services/_slash_parse.py` — change signature and `except` block:**

```python
# Line 13: update signature
def parse_slash_command(
    raw: str,
    flash_fn: "Callable[[str, float], None] | None" = None,
) -> tuple[str, list[str]]:
```

```python
# Lines 32-35: update except block
    except ValueError as exc:  # il-ex-1-exempt: ValueError expected for unclosed quotes in user input; whitespace fallback is correct
        _log.warning("parse_slash_command: shlex.split failed on %r; falling back to split", body)
        if flash_fn is not None:
            flash_fn("Unclosed quote in command — check your input", 2.0)
        parts = body.split()
```

**`services/commands.py` — update call site (~line 76):**

```python
            _cmd, _args = _psc(_raw, flash_fn=self.app._flash_hint)
```

No changes to `_slash_parse.py` imports; `Callable` is used only in the type annotation string (quotes already in signature above).

### Tests (5)

- `test_unclosed_quote_logs_warning` — mock `_log.warning`; assert called on unclosed quote
- `test_unclosed_quote_flash_hint_sent` — mock `_flash_hint`; assert called with appropriate message
- `test_unclosed_quote_falls_back_to_whitespace_split` — `/title "hello world` → parts `['"hello', 'world']` (no exception)
- `test_balanced_quotes_parsed_correctly` — `/title "hello world"` → parts `['hello world']`
- `test_empty_string_returns_empty` — `parse_slash_command("")` → `("", [])`

---

## Implementation order

1. **H-IC-4** first — trivial one-line fix; unblocks test infrastructure for other PICKER paths
2. **H-IC-1** — failure callback wiring; independent of all other fixes
3. **H-IC-2** — NONE branch flag clear; verify with `test_debounced_batch_ignored_after_dismiss`
4. **H-IC-3** — history rollback; requires careful state capture logic
5. **M-IC-9** — slash parse user feedback; signature change first in `_slash_parse.py`, then call site in `commands.py`

---

## Test file layout

```python
# tests/tui/test_aud_b_input_composer.py

class TestPasteInFlightLock:       # 4 tests  (H-IC-1)
class TestPathOverlayPending:      # 4 tests  (H-IC-2)
class TestHistoryRollback:         # 4 tests  (H-IC-3)
class TestPickerDismiss:           # 3 tests  (H-IC-4)
class TestSlashParseQuoteFeedback: # 5 tests  (M-IC-9)
# Total: 20 tests
```

All tests use stubs; no full DOM mount required. `HermesInput` stubs via `types.SimpleNamespace` or `_MockFactory` from `tests/tui/_mock_factory.py`.
