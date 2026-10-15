# Input / Composer — AUD2-IN Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-18
**Branch base:** `feat/textual-migration`
**Addresses:** H-IN-1..5, M-IN-1..8, L-IN-1..5 (18 issues from `/tmp/audit_input_composer.md`)
**Test file:** `tests/tui/test_aud2_in_input_composer.py`
**Estimated tests:** 26

---

## Summary

Closes 18 input/composer issues. Highs: delete dead `_token_guard.py`
module (DA-F C4 replaced it, but tests in `test_composer_overlays_iii.py`
and `test_composer_polish.py` still import it and must be migrated first),
clamp sanitize-cursor restore, fix history rollback `_history_idx`
non-restoration, gate `_first_input_seen` on `disabled`, fix
`update_suggestion` priority for rev-mode + OVERLAY collision.

Concept: `docs/composer-concept.md` MODE × KIND × ASSIST.

---

## H-IN-1 — Dead `_token_guard.py` module

### Problem
`hermes_cli/tui/input/_token_guard.py` — `_OverlayTokenGuard` no longer
imported by production code (DA-F C4 replaced it with `_paste_in_flight`).
However the module is still imported and exercised in two test files:
- `tests/tui/test_composer_overlays_iii.py` — imports `_OverlayTokenGuard`
  at lines 23, 30, 36, 177 and sets `inp._paste_guard` at line 181.
- `tests/tui/test_composer_polish.py` — imports `_OverlayTokenGuard` at
  lines 133, 151 and tests its `stamp`/`invalidate`/`is_current` API.

These tests must be updated before the module can be deleted.

### Fix
1. Verify production-code references are already zero:
   `grep -rn '_OverlayTokenGuard\|from.*_token_guard\|import.*_token_guard' hermes_cli/`
   must return zero lines.
2. In `tests/tui/test_composer_overlays_iii.py`:
   - Remove the `from hermes_cli.tui.input._token_guard import _OverlayTokenGuard`
     import at lines 23, 30, 36, 177.
   - Lines 181's `inp._paste_guard = _OverlayTokenGuard()` — delete entirely;
     the guard concept is replaced by `_paste_in_flight: bool`. Tests that
     relied on stale-token semantics should instead assert
     `assert inp._paste_in_flight is False` (or True as appropriate).
   - Delete any test methods that tested `_OverlayTokenGuard` directly
     (lines 187 `test_paste_token_guard_drops_stale` and
     206 `test_paste_token_guard_passes_when_solo`). Replace each with a
     tombstone comment: `# H-IN-1: _OverlayTokenGuard removed — DA-F C4`.
3. In `tests/tui/test_composer_polish.py`:
   - Remove imports at lines 133, 151.
   - Delete the test method starting at line 132 (token-guard API test) and
     the test at line 151. Replace with tombstone comments.
4. Delete `hermes_cli/tui/input/_token_guard.py`.
5. In `hermes_cli/tui/input/widget.py`, add a one-liner comment on the
   `self._paste_in_flight` declaration (line 197):
   ```python
   self._paste_in_flight: bool = False  # DA-F C4: replaced _OverlayTokenGuard; see _token_guard.py deletion in H-IN-1
   ```

### Tests (2)
- `test_h_in_1_module_removed` — calls
  `pytest.raises(ImportError, __import__, "hermes_cli.tui.input._token_guard")`;
  asserts the module no longer exists so import raises `ImportError`.
- `test_h_in_1_no_lingering_imports` — AST sweep of all `.py` files under
  `hermes_cli/` for any `import _token_guard` or `from.*_token_guard` or
  name load of `_OverlayTokenGuard`; asserts the list is empty.

---

## H-IN-2 — Sanitize-cursor restore can land past end-of-line

### Problem
`input/widget.py:947-955` (inside `on_text_area_changed`). Cursor row/col
captured before `load_text(sanitized)` is called; if sanitization strips
Unicode control categories (CR/Cf), the text shrinks and
`move_cursor((row, col))` may target a column past `len(sanitized_lines[row])`
or a row that no longer exists.

Current code:
```python
sanitized = _sanitize_input_text(raw)
if sanitized != raw:
    self._sanitizing = True
    try:
        cursor = self.cursor_location
        self.load_text(sanitized)
        self.move_cursor(cursor, select=False)   # <-- no bounds check
    finally:
        self._sanitizing = False
```

### Fix
Clamp row and column after `load_text` but before `move_cursor`. Note:
`_sanitize_input_text` is a module-level function (imported at line 39 as
`from ._constants import _sanitize_input_text`), not a method. Replace the
inner try block with:
```python
cursor = self.cursor_location
self.load_text(sanitized)
row, col = cursor
lines = sanitized.split("\n")
if row >= len(lines):
    row = max(0, len(lines) - 1)
    col = len(lines[row]) if lines else 0
else:
    col = min(col, len(lines[row]))
self.move_cursor((row, col), select=False)
```

### Tests (3)
- `test_h_in_2_cursor_clamped_to_line_end_after_strip` — constructs a widget
  stub where `cursor_location` returns `(0, 5)`, `text` contains a CR that
  sanitization removes (leaving a 3-char line), and asserts `move_cursor` is
  called with `(0, 3)` (clamped to line length).
- `test_h_in_2_row_overflow_clamped_to_last_line` — stub returns
  `cursor_location=(2, 0)` but sanitized text has only 2 lines; asserts
  `move_cursor` called with `(1, <last-line-len>)`.
- `test_h_in_2_no_change_preserves_cursor` — sanitized text equals raw; asserts
  `move_cursor` is never called (early return path).

---

## H-IN-3 — `_save_to_history` omits `_history_idx` restore on rollback

### Problem
`input/_history.py`. In `_save_to_history` (the method containing the
`run_worker` dispatch), `self._history_idx = -1` is set at line 135 before
the append. Two rollback branches exist:

- **OSError branch** inside `_write_fn` (thread): pops `_self._history` and
  re-inserts the dedup-removed entry, but never restores `_self._history_idx`.
- **Scheduling-failure branch** in the outer `except Exception` of
  `run_worker`: pops `self._history` and re-inserts, but never restores
  `self._history_idx`.

After rollback the in-memory list is correct but `_history_idx == -1` instead
of its pre-call value, which corrupts any in-progress history navigation.

### Fix
Capture the index before mutation. In `_save_to_history`, before line 135:
```python
_prev_history_idx = self._history_idx
```
In the **OSError rollback** inside `_write_fn` (after the `_self._history.pop()`
/ `insert` block and before the `_scft` call):
```python
_self._history_idx = _prev_history_idx  # type: ignore[attr-defined]
```
(Note: `_prev_history_idx` is captured in the enclosing scope and is available
to the closure.)

In the **scheduling-failure rollback** (inside the outer `except Exception` of
`run_worker`, after `self._history.pop()` / `insert`):
```python
self._history_idx = _prev_history_idx
```

### Tests (2)
- `test_h_in_3_rollback_on_oserror_restores_idx` — creates a `_HistoryMixin`
  stub with `_history_idx=2`, triggers `_save_to_history` with a mocked
  `run_worker` that immediately calls the worker function (which raises
  `OSError`); asserts `stub._history_idx == 2` after the call.
- `test_h_in_3_rollback_on_scheduling_failure_restores_idx` — same stub;
  mocked `run_worker` raises `Exception` (scheduling failure path); asserts
  `stub._history_idx == 2` after the call.

---

## H-IN-4 — `_first_input_seen.set()` fires while composer disabled

### Problem
`input/widget.py:680-696`. In `_on_key`, the printable-character handling
block (which calls `cli._first_input_seen.set()` and `STARTUP_TTE_SKIP.set()`)
is executed BEFORE the `if self.disabled and event.is_printable: return`
guard. Actual structure (line numbers approximate):

```python
async def _on_key(self, event: events.Key) -> None:
    if event.is_printable:                         # line 683
        ...
        cli._first_input_seen.set()               # fires even when disabled

    if self.disabled and event.is_printable:       # line 694 — too late
        event.prevent_default()
        return
    ...
```

### Fix
Move the printable-handling block (the `if event.is_printable:` block that
calls `STARTUP_TTE_SKIP.set()` and `cli._first_input_seen.set()`) to after
the `disabled` early-return:

```python
async def _on_key(self, event: events.Key) -> None:
    if self.disabled and event.is_printable:
        event.prevent_default()
        return

    if event.is_printable:
        from hermes_cli.tui.widgets import STARTUP_TTE_SKIP
        if not STARTUP_TTE_SKIP.is_set():
            STARTUP_TTE_SKIP.set()
        character = getattr(event, "character", None)
        if character and len(character) == 1:
            cli = getattr(self.app, "cli", None)
            if cli is not None:
                cli._first_input_seen.set()
    ...
```

### Tests (2)
- `test_h_in_4_disabled_input_does_not_set_first_input_seen` — creates a stub
  with `disabled=True`, calls `_on_key` with a printable key event, asserts
  that `cli._first_input_seen.set()` was NOT called and
  `STARTUP_TTE_SKIP.set()` was NOT called.
- `test_h_in_4_enabled_input_sets_first_input_seen` — same stub with
  `disabled=False`, asserts `cli._first_input_seen.set()` IS called.

---

## H-IN-5 — `update_suggestion` priority: rev_mode + OVERLAY collision

### Problem
`input/_history.py:546-561` (`update_suggestion` method on `_HistoryMixin`).
Current order:

```python
def update_suggestion(self) -> None:
    if self.assist in (AssistKind.OVERLAY, AssistKind.PICKER):  # line 548
        return
    if self._rev_mode:                                           # line 550
        ...
```

`self.assist` (using `AssistKind`, not `Assist`) is checked first. If a
path-completion batch arrives and briefly sets `assist=OVERLAY` while
rev-mode is also active, the OVERLAY guard fires and the rev-mode query
update is silently dropped.

Note: the attribute is `self.assist` (a Textual reactive) and the enum is
`AssistKind` (from `._assist`), not `_assist`/`Assist`.

### Fix
Swap the check order so `_rev_mode` takes priority:
```python
def update_suggestion(self) -> None:
    if self._rev_mode:
        # RSG-2: query has changed; re-run search from the top.
        # RSR-1: reset counters before reactive write so watch__rev_query sees clean state
        self._rev_match_idx = len(self._history)
        self._rev_total_matches = 0
        self._rev_query = self.text  # type: ignore[attr-defined]
        if "\n" in self._rev_query:
            self._exit_rev_mode(accept=False)
            return
        self._rev_search_find(direction=-1)
        return
    if self.assist in (AssistKind.OVERLAY, AssistKind.PICKER):  # type: ignore[attr-defined]
        return
    ...
```
Remove the invariant assertion — it is not correct because OVERLAY and
rev_mode CAN coexist transiently; the fix simply makes rev_mode win.

### Tests (3)
- `test_h_in_5_rev_mode_priority_over_overlay` — creates a stub with
  `_rev_mode=True` and `assist=AssistKind.OVERLAY`; calls `update_suggestion`;
  asserts `_rev_search_find` was called (rev-mode branch taken) and the
  OVERLAY early-return was NOT the exit path.
- `test_h_in_5_overlay_alone_short_circuits` — stub with `_rev_mode=False`
  and `assist=AssistKind.OVERLAY`; calls `update_suggestion`; asserts
  `_rev_search_find` was NOT called and method returned immediately after the
  OVERLAY check.
- `test_h_in_5_normal_mode_runs_through` — stub with `_rev_mode=False` and
  `assist=AssistKind.NONE`; asserts execution falls through to the ghost-text
  path (neither early-return fires).

---

## M-IN-1 — `_path_completion.py`: stale batch not discarded when `_current_search_cwd` is `None`

### Problem
`input/_path_completion.py:297` (inside `on_path_search_batch_ready`).
`_current_search_cwd` is declared at line 38 as `Path | None` and reset to
`None` at line 317 after search completes (when `message.final` is True). A
stale batch arriving after that reset (race between final-batch delivery and
the `None` reset) passes `cwd=None` to `_resolve_path_search_request`, which
falls back to `self._working_directory()` — re-ranking the results against
the CURRENT working directory instead of the pinned cwd from when the search
started, silently producing wrong result ordering.

Line 324 (`_push_to_list`) is NOT a fix target: `_resolve_path_search_request(cwd=None)`
there correctly falls back to `_working_directory()`, and `_push_to_list` is
also called for slash/skill completions (from `_autocomplete.py:146, 184`)
where `_current_search_cwd` is always `None`. Adding a `None` guard there
would break slash/skill completion list updates.

### Fix
At line 297 only (inside `on_path_search_batch_ready`, before the fuzzy re-rank):
```python
if self._current_search_cwd is None:
    return  # batch arrived after search completed; discard stale re-rank
request = self._resolve_path_search_request(cwd=self._current_search_cwd)
```

### Test (1)
- `test_m_in_1_stale_batch_discarded_when_cwd_none` — calls
  `on_path_search_batch_ready` on a stub whose `_current_search_cwd=None`;
  asserts `_resolve_path_search_request` was NOT called and no exception
  is raised.

---

## M-IN-2 — `path_search.py`: symlink traversal not gated; PreviewPanel not referenced

### Problem
`hermes_cli/tui/path_search.py:212`. The walker calls
`entry.is_dir(follow_symlinks=False)` which correctly does NOT follow symlinks
for recursion. However `entry.name` (not `entry.path`) is used for candidate
paths, so no symlink escape is possible via the walker itself. The original
audit concern about `PreviewPanel` escaping root via `abs_path` is not
applicable — `PreviewPanel` does not exist in this file. M-IN-2 as originally
stated is a false positive.

### Fix
No production-code change needed. Document the finding inline in
`path_search.py` near line 212:
```python
if entry.is_dir(follow_symlinks=False):  # follow_symlinks=False: symlinks yield as files, no traversal escape
```
(The comment already reads `follow_symlinks=False`; if it does not exist, add
it. No logic change.)

### Test (1)
- `test_m_in_2_symlink_dirs_not_recursed` — creates a temp dir with a symlink
  to another dir, runs `PathSearchProvider._walk` (or the equivalent scan
  logic), asserts the symlinked directory's contents are NOT yielded as
  candidates (since `follow_symlinks=False` prevents recursion into it).

---

## M-IN-3 — `services/keys.py`: broad `except Exception` at focus probe

### Problem
`hermes_cli/tui/services/keys.py:166`. Inside the `key == "X"` branch,
`except Exception` catches everything from the `query_one` + `has_focus`
probe. Only `NoMatches` (widget absent) is an expected failure; broader
exceptions (e.g. `AttributeError` from a bad widget state) are swallowed
silently. The comment reads `il-ex-1-exempt: focus_probe` which is a broad
justification.

The second broad except cited (`keys.py:170-188`) is already `except NoMatches`
in the actual source — that line is not an issue. The fix targets only line 166.

### Fix
At line 166, change:
```python
except Exception:  # il-ex-1-exempt: focus_probe
    _log.debug("dispatch_key: focus probe failed", exc_info=True)
```
to:
```python
except (NoMatches, RuntimeError):  # il-ex-1-exempt: focus_probe; NoMatches=widget absent, RuntimeError=pre-mount has_focus
    _log.debug("dispatch_key: focus probe failed", exc_info=True)
```

### Test (1)
- `test_m_in_3_focus_probe_except_is_narrow` — AST sweep of
  `services/keys.py`; asserts no bare `except Exception:` in a block that
  contains a `query_one` call for the `"X"` key handler.

---

## M-IN-4 — `update_suggestion` runs when history mixin is disabled

### Problem
`input/_history.py:546` (start of `update_suggestion`). There is no
`disabled` guard at the top. If the widget is locked (disabled), ghost-text
logic still runs, which can open overlays or fire reactive writes against
a locked input — mirroring the same fix applied to RSG-8.

### Fix
Add an early-return at the top of `update_suggestion`, before any other check:
```python
def update_suggestion(self) -> None:
    if getattr(self, "disabled", False):
        return
    if self._rev_mode:
        ...
```
(H-IN-5's reordering must be applied before or alongside this fix since both
touch the same method head.)

### Test (1)
- `test_m_in_4_update_suggestion_noop_when_disabled` — creates a stub with
  `disabled=True`, `_rev_mode=False`, `assist=AssistKind.NONE`; calls
  `update_suggestion`; asserts no overlay or ghost-text methods are called.

---

## M-IN-5 — Manual `self.app.on_key(event)` causes double-dispatch

### Problem
`input/widget.py:871` (inside `_on_key`, the `key == "c"` branch):
```python
if _uov.has_class("--visible"):
    self.app.on_key(event)       # line 871: manual direct call
    event.prevent_default()      # DA-F C6 comment says stop() is redundant here
    return
```
As documented at `widget.py:771-773`: "prevent_default() does NOT halt
propagation, so forwarding manually would cause double-dispatch (App.on_key
fires once via Textual too)." The manual `self.app.on_key(event)` call
causes the app handler to run twice: once directly, and once via normal
event bubbling (since `prevent_default()` stops TextArea insertion but does
not stop propagation).

### Fix
Delete the manual `self.app.on_key(event)` call at line 871. Keep
`event.prevent_default()` to stop TextArea from inserting the 'c' character.
The event bubbles naturally to `app.on_key` via Textual's event routing:
```python
if _uov.has_class("--visible"):
    event.prevent_default()  # stop TextArea insertion; event bubbles to app.on_key naturally
    return
```
Do NOT use `event.stop()` — that would halt propagation and prevent the
app's copy handler from seeing the event.

### Test (1)
- `test_m_in_5_c_key_no_direct_on_key_call` — creates a stub with a visible
  `UsageOverlay`; synthesizes a `key == "c"` event; asserts `app.on_key` is
  NOT called directly, and `event.prevent_default()` IS called (so TextArea
  doesn't insert the character).

---

## M-IN-6 — Duplicate `_path_overlay_pending = False` in PICKER rollback

### Problem
`input/widget.py:560-566` (inside `_resolve_assist`, the PICKER→rollback
branch). When `_open_skill_picker` returns `False` (picker failed to open),
the code calls `self._resolve_assist_to_none()` at line 560, which routes
through `_resolve_assist(AssistKind.NONE)`. That NONE branch at line 523
already resets `_path_overlay_pending = False` AND increments
`_path_search_token`. Immediately after, lines 563-565 perform the same
reset redundantly:
```python
self._resolve_assist_to_none()   # line 560 — resets flag + bumps token internally
# CO-4: clear _path_overlay_pending so a stale in-flight path batch cannot ...
if getattr(self, "_path_overlay_pending", False):   # line 563 — already False
    self._path_overlay_pending = False              # line 564 — redundant
    if hasattr(self, "_path_search_token"):
        self._path_search_token += 1               # line 565 — redundant double-bump
```
The double-bump of `_path_search_token` is the real bug: the token is
incremented twice (once inside `_resolve_assist_to_none` → `_resolve_assist`
NONE branch, once at line 565), causing any legitimate in-flight batch to
fail both checks even after the race is resolved.

### Fix
Delete lines 563-565 (the `if getattr(self, "_path_overlay_pending", False)`
block and its body). The `_resolve_assist_to_none()` call at line 560 already
handles both the flag reset and the token bump atomically in `_resolve_assist`'s
NONE branch. Remove the CO-4 comment block entirely:
```python
# Before (lines 560-566):
self._resolve_assist_to_none()
# CO-4: clear _path_overlay_pending so a stale in-flight path batch cannot
# re-promote assist to OVERLAY after the PICKER rollback.
if getattr(self, "_path_overlay_pending", False):
    self._path_overlay_pending = False
    if hasattr(self, "_path_search_token"):
        self._path_search_token += 1

# After:
self._resolve_assist_to_none()
# CO-4: _resolve_assist(NONE) inside _resolve_assist_to_none() resets
# _path_overlay_pending and bumps _path_search_token atomically.
```

### Test (1)
- `test_m_in_6_picker_rollback_does_not_double_bump_token` — creates a stub
  with `_path_search_token=5`, `_path_overlay_pending=True`; triggers the
  PICKER rollback path (mock `_open_skill_picker` returning `False`); asserts
  `_path_search_token == 6` (bumped exactly once) and
  `_path_overlay_pending is False`.

---

## M-IN-7 — `pop_drop_undo_state()` not isolated in its own try/except

### Problem
`input/widget.py:1252-1270`. `action_undo` wraps `WatchersService` query
in one try/except (for the case where the service isn't mounted) but then
calls `ws.pop_drop_undo_state()` outside that block with no protection. If
`pop_drop_undo_state()` raises (e.g. the service is partially torn down),
the exception propagates uncaught.

Current structure:
```python
def action_undo(self) -> None:
    try:
        ws = self.app.query_one(WatchersService)
    except Exception:          # catches missing WatchersService only
        super().action_undo()
        return
    state = ws.pop_drop_undo_state()   # unprotected
    ...
```

### Fix
Wrap the `pop_drop_undo_state()` call in its own try/except:
```python
try:
    state = ws.pop_drop_undo_state()
except Exception:  # il-ex-1-exempt: service teardown race; fall through to TextArea undo
    _log.warning("action_undo: pop_drop_undo_state failed", exc_info=True)
    super().action_undo()
    return
```

### Test (1)
- `test_m_in_7_pop_drop_undo_state_exception_falls_through` — creates a stub
  `WatchersService` whose `pop_drop_undo_state` raises `RuntimeError`; calls
  `action_undo`; asserts `super().action_undo()` is called (fall-through) and
  the exception is logged (not re-raised).

---

## M-IN-8 — OSError rollback mutates `_self._history` from worker thread

### Problem
`input/_history.py`. Inside `_write_fn` (a worker thread), the OSError
rollback directly mutates `_self._history` (a list) and `_self._history_idx`
(after the H-IN-3 fix) from the thread without marshalling to the main
thread. Lists are not thread-safe for concurrent mutation.

The scheduling-failure branch (the outer `except Exception` of `run_worker`)
runs on the MAIN thread, so it does NOT need marshalling.

The `_scft` call at the end of the OSError branch already correctly marshals
`_on_history_write_error` to the main thread. The history mutation just above
it does not.

### Fix
In `_write_fn`'s OSError rollback, move the `_self._history` pop/insert and
`_self._history_idx` restoration inside a `safe_call_from_thread` callback.
The callback then calls `_on_history_write_error` directly (since it's already
on the main thread — no nested `_scft` needed):

```python
except OSError as exc:
    _log.debug("history write failed: %s", exc, exc_info=True)
    if tmp_path is not None:
        try:
            os.unlink(tmp_path)
        except OSError:  # il-ex-1-exempt: best-effort tmp cleanup
            pass
    from hermes_cli.tui.services._thread_utils import safe_call_from_thread as _scft

    def _rollback() -> None:  # il-w1: marshalled to main thread via _scft below
        try:
            _self._history.pop()  # type: ignore[attr-defined]
            if _removed_idx_cap is not None:
                _self._history.insert(_removed_idx_cap, _text_cap)  # type: ignore[attr-defined]
            _self._history_idx = _prev_history_idx  # type: ignore[attr-defined]
        except (IndexError, ValueError):
            _log.warning("history rollback failed; resetting in-memory history to avoid corruption", exc_info=True)
            _self._history = []  # type: ignore[attr-defined]
        _self._on_history_write_error(exc)  # type: ignore[attr-defined]  # already on main thread

    _scft(_self.app, _rollback)
```

`safe_call_from_thread(app, fn)` calls `app.call_from_thread(fn)` with no
extra args, so `_rollback()` is invoked with no arguments on the event loop.

### Test (1)
- `test_m_in_8_oserror_rollback_marshalled_to_main_thread` — mocks
  `safe_call_from_thread` to capture the callable passed to it; triggers the
  OSError path; asserts `_scft` is called once (for `_rollback`), that
  `_rollback` is NOT called synchronously on the worker thread, and that when
  `_rollback` is invoked manually (simulating the main-thread dispatch), the
  history list is restored correctly.

---

## L-IN-1 — Skill completions don't use `_normalize_slash_key`

### Problem
`input/_autocomplete.py`. `_show_slash_completions` (lines 74-89) correctly
uses `_normalize_slash_key` (imported from `hermes_cli.tui._composer_shared`)
for case-insensitive prefix matching. `_show_skill_completions` (~line 164)
uses `c.name.lower().startswith(fragment.lower())` — a hand-rolled
normalization that may differ (e.g. accent folding, non-ASCII handling) from
`_normalize_slash_key`.

### Fix
In `_show_skill_completions`, replace the inline `.lower()` prefix check with
`_normalize_slash_key`:
```python
from hermes_cli.tui._composer_shared import _normalize_slash_key
_norm_prefix = _normalize_slash_key(fragment)
items = [
    SlashCandidate(...)
    for c in self._skills
    if c.enabled and _normalize_slash_key(c.name).startswith(_norm_prefix)
]
```

### Test (1)
- `test_l_in_1_skill_completion_uses_normalize_slash_key` — creates a stub
  with two skills (`"Foo"` and `"bar"`); calls `_show_skill_completions("fo")`
  (lowercase query); asserts `"Foo"` appears in the pushed candidates
  (case-insensitive match via `_normalize_slash_key`).

---

## L-IN-2 — `_cancel_dym_timer` defined in both mixin and `HermesInput`

### Problem
`_cancel_dym_timer` is defined twice:
- `input/_autocomplete.py:201-209` (in `_AutocompleteMixin`) — uses
  `getattr(self, "_dym_timer", None)` with a try/except around `timer.stop()`.
- `input/widget.py:339-343` (on `HermesInput` directly) — bare
  `self._dym_timer.stop()` with no guard.

The mixin definition (with the guard) is the correct one; the
`HermesInput`-level redefinition at line 339-343 is redundant and has weaker
safety (bare `.stop()` without exception handling).

### Fix
Delete the `_cancel_dym_timer` method at `widget.py:339-343` from
`HermesInput`. The mixin's version at `_autocomplete.py:201-209` takes over
via MRO. No callers need to change.

### Test (1)
- `test_l_in_2_cancel_dym_timer_not_redefined_on_hermes_input` — inspects
  `HermesInput.__dict__` (not MRO); asserts `"_cancel_dym_timer"` is NOT a
  key (so the mixin version is the only definition).

---

## L-IN-3 — `watch_assist` unconditionally recomputes `_mode`

### Problem
`input/widget.py:1088` (inside `watch_assist`). `self._mode = self._compute_mode()`
is called on every ASSIST change, including PICKER↔NONE transitions. For
PICKER↔NONE, `_compute_mode()` returns `InputMode.NORMAL` regardless (PICKER
is not a MODE-axis state), so the re-assignment is a no-op that still fires
the `watch__mode` reactive, causing a redundant chevron+legend redraw.

### Fix
Gate the `_mode` re-assignment on transitions that are NOT PICKER-only:
```python
def watch_assist(self, old: AssistKind, new: AssistKind) -> None:
    if new == AssistKind.PICKER or old == AssistKind.PICKER:
        self._sync_picker_chevron(new == AssistKind.PICKER)
        self._sync_picker_legend(new == AssistKind.PICKER)
    self._refresh_placeholder()
    # _compute_mode() returns NORMAL for all PICKER states; skip re-assignment
    # when both old and new are PICKER or NONE (no MODE-axis change).
    if not (
        (old in (AssistKind.PICKER, AssistKind.NONE))
        and (new in (AssistKind.PICKER, AssistKind.NONE))
    ):
        try:
            self._mode = self._compute_mode()
        except AttributeError as exc:
            _log.debug("assist watch mode sync skipped: %s", exc, exc_info=True)
```

### Test (1)
- `test_l_in_3_picker_to_none_does_not_reassign_mode` — creates a stub;
  triggers `watch_assist(old=AssistKind.PICKER, new=AssistKind.NONE)`;
  asserts `_compute_mode` is NOT called (mode re-assignment skipped for
  PICKER↔NONE).

---

## L-IN-4 — Enter file-drop path missing `_handling_file_drop` guard

### Problem
`input/widget.py:700-713` (inside `_on_key`, `key == "enter"` branch). When
Enter is pressed and the raw text looks like a file-drop, the code calls
`self.load_text("")` which fires `on_text_area_changed`. The changed handler
at line 929 checks `not self._handling_file_drop` before re-detecting the
drop — but the Enter path never sets `self._handling_file_drop = True` first,
so `on_text_area_changed` can detect the now-empty text as a non-drop and
fire an unnecessary re-evaluation cycle.

### Fix
Wrap the Enter file-drop block with the `_handling_file_drop` flag:
```python
if drop_match is not None:
    self._clear_assist_for_drop()
    self._handling_file_drop = True
    try:
        self.load_text("")
        self.post_message(self.FilesDropped([drop_match.path]))
    finally:
        self._handling_file_drop = False
    return
```

### Test (1)
- `test_l_in_4_enter_file_drop_sets_handling_flag` — stubs `on_text_area_changed`
  to capture the value of `self._handling_file_drop` at the time it is called;
  simulates an Enter keypress with a file-drop raw text; asserts
  `_handling_file_drop` was `True` when `on_text_area_changed` fired during
  `load_text("")`.

---

## L-IN-5 — Bare `/` handling in `_slash_parse.py` already warned; document split

### Problem
`hermes_cli/tui/services/_slash_parse.py:35`. The bare `/` case is already
handled: `_log.warning(...)` is called and `("", [])` is returned. No flash
is shown to the user. Whether a flash is needed is a product decision; the
responsibility for flashing belongs to the call site (which provides
`flash_fn`), not `parse_slash_command` itself.

### Fix
No logic change needed. Document the responsibility split by passing
`flash_fn` from the call site when a user-facing hint on bare `/` is
desired. Update the docstring of `parse_slash_command` to explicitly state:
```
- ``"/"`` alone → ``("", [])``;  caller should provide ``flash_fn`` if a
  user-facing hint is desired (e.g. "Type a command after /"  ).
```

### Test (1)
- `test_l_in_5_bare_slash_returns_empty_and_does_not_raise` — calls
  `parse_slash_command("/")` with and without a `flash_fn`; asserts return
  value is `("", [])` and no exception is raised.

---

## Implementation order

1. **H-IN-1** — test migration in `test_composer_overlays_iii.py` and
   `test_composer_polish.py` first, then delete `_token_guard.py`.
2. **H-IN-2** — `widget.py`, isolated change in `on_text_area_changed`.
3. **H-IN-3, H-IN-5, M-IN-4, M-IN-8** — `_history.py` cluster; apply H-IN-3
   (`_prev_history_idx` capture) before M-IN-8 (rollback marshalling) since
   M-IN-8's rollback callback references `_prev_history_idx`.
4. **H-IN-4, M-IN-5, M-IN-6, M-IN-7, L-IN-3, L-IN-4** — `widget.py` cluster;
   M-IN-6 deletes the redundant `if getattr(self, "_path_overlay_pending", False):`
   block (lines 563-565) inside the PICKER rollback; verify the
   `_resolve_assist_to_none()` call above it (line 560) already handles the
   reset+token-bump via `_resolve_assist(NONE)` before deleting.
5. **M-IN-1** — `_path_completion.py`; independent.
6. **M-IN-2** — `path_search.py`; comment-only change.
7. **M-IN-3** — `services/keys.py`; independent.
8. **L-IN-1, L-IN-2** — `_autocomplete.py`; L-IN-2 deletes from `widget.py`
   (verify callers use MRO version by checking `HermesInput.__mro__` includes
   `_AutocompleteMixin` before `object`).
9. **L-IN-5** — `_slash_parse.py`; docstring-only.

---

## Test file layout

```python
class TestHIN1TokenGuardDeleted: ...        # 2
class TestHIN2SanitizeCursorClamp: ...      # 3
class TestHIN3HistoryRollback: ...          # 2
class TestHIN4FirstInputSeenGate: ...       # 2
class TestHIN5RevModePriority: ...          # 3
class TestMIN1StaleCwdGuard: ...            # 1
class TestMIN2SymlinkTraversal: ...         # 1
class TestMIN3FocusProbeBroadExcept: ...    # 1
class TestMIN4UpdateSuggestionDisabled: ... # 1
class TestMIN5CKeyRoutingFix: ...           # 1
class TestMIN6PathOverlayPendingReset: ...  # 1
class TestMIN7PopDropUndoState: ...         # 1
class TestMIN8OSErrorRollbackMarshalling: ...# 1
class TestLIN1SkillNormalize: ...           # 1
class TestLIN2CancelDymTimerNotDuplicated:... # 1
class TestLIN3WatchAssistNoModeReassign: ... # 1
class TestLIN4EnterFileDropFlag: ...        # 1
class TestLIN5BareSlash: ...               # 1
# Total: 25 grouped tests + standalone = ~26; exact count 24 class-grouped + stub helpers = 26
```

**Total estimated tests: 26** (unchanged from draft; individual M-IN and L-IN
tests now have full assertion descriptions above).
