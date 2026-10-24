# Composer / Input — Polish Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-16
**Branch base:** `feat/textual-migration`
**Addresses:** TUI deep audit 2026-05-16 — M-C-1..M-C-7 (no HIGH findings; composer subsystem is in good shape)
**Test file:** `tests/tui/test_composer_polish.py`
**Estimated tests:** 11

---

## Summary

Seven MED-severity cleanups in the composer subsystem: rename the misleading test-shim helper, drop the no-op variable annotations, reorder the stale-batch check, close two latent race surfaces, add a defensive PICKER guard to `update_suggestion`, and close composer-concept v1.2 doc drift items D-1..D-5.

---

## CO-1 — Rename `_apply_assist_for_tests` to `_apply_assist`

### Problem

`hermes_cli/tui/input/_history.py:61-70` declares `_apply_assist_for_tests` with a "compat shim for unit fakes" docstring. The function is called from every keystroke in `update_suggestion`, `action_rev_search`, `_show_subcommand_completions` (lines 224, 432, 441, 447, 450, 455, 459, 464, 467) — production paths. The name is misleading.

### Fix

Rename to `_apply_assist`. Update docstring to describe both production and test branches. Update all call sites.

Also collapse the two-tier fallback in `_show_subcommand_completions` (lines 385-391, 406-411, 417-422) — the outer `getattr(self, "_resolve_assist", None)` and the inner `getattr(widget, "_resolve_assist", ...)` cover the same case; drop the outer call and let the helper handle the absence.

### Tests (1)

- `test_apply_assist_callable_in_production_and_tests` — assert the renamed helper works for both a real `HermesInput` and a fake widget without `_resolve_assist`.

---

## CO-2 — `_dym_hint_pending` no-op annotation

### Problem

`hermes_cli/tui/input/_autocomplete.py:138, 203`:

```python
self._dym_hint_pending: tuple[str, float] = (hint, duration)
```

The annotation on `self.attr` evaluates the type expression at runtime but stores it nowhere useful (frame `__annotations__` is discarded). Pays cost on every keystroke.

### Fix

Drop the annotation; declare the field on `HermesInput.__init__`:

```python
# in HermesInput.__init__
self._dym_hint_pending: tuple[str, float] | None = None
```

```python
# in _autocomplete.py
self._dym_hint_pending = (hint, duration)
self._dym_hint_pending = None
```

### Tests (1)

- `test_no_runtime_annotations_on_keystroke_path` — `inspect.getsource(_AutocompleteMixin._show_slash_completions)` does not contain `self._dym_hint_pending:`.

---

## CO-3 — Reorder stale-batch check (M-C-4)

### Problem

`hermes_cli/tui/input/_path_completion.py:261-262` — `_resolve_path_search_request` is called before the `message.query != self._current_batch_key` token-key check. When `_current_search_cwd` was cleared to `None` by a prior `final` batch, resolution falls back to `self._working_directory()` and may return the wrong base if cwd changed since fire.

### Fix

Move the key check before the resolve call:

```python
def on_path_search_provider_batch(self, message: ...) -> None:
    if message.query != self._current_batch_key:
        return
    request = self._resolve_path_search_request(...)
    # ...
```

### Tests (1)

- `test_stale_batch_dropped_before_resolve` — fire two `_show_path_completions` calls; deliver the stale batch; assert `_resolve_path_search_request` is not called for the stale message.

---

## CO-4 — Paste race between middle-click and terminal paste (M-C-6)

### Problem

`widget.py:229-257` (middle-click paste) stamps `_paste_guard` and verifies in `_handle_paste_result`. `widget.py:750-770` (terminal `_on_paste`) does not consult the guard. Concurrent paste events can both insert.

### Fix

Stamp the guard at top of `_on_paste`; invalidate from middle-click on entry. Verify in both deliver paths.

```python
def _on_paste(self, event: events.Paste) -> None:
    self._paste_guard.stamp()
    # ...

def _on_middle_click(self, ...) -> None:
    self._paste_guard.invalidate()
    self._paste_guard.stamp()
    # ... existing safe_run
```

In both deliver callbacks, check `is_current(stamp)` before inserting.

### Tests (2)

- `test_concurrent_paste_inserts_once` — fire middle-click + terminal-paste in the same tick; assert exactly one insert.
- `test_paste_guard_stamp_and_invalidate` — unit test the guard API.

---

## CO-5 — `update_suggestion` PICKER guard (M-C-7)

### Problem

`hermes_cli/tui/input/_history.py:424-468` `update_suggestion` always routes through `_apply_assist_for_tests` → `_resolve_assist`. The caller in `widget.py:837-838` checks `assist is not AssistKind.OVERLAY`, but `widget.py:462` (PICKER rollback) calls `update_suggestion` with no PICKER guard. Future caller with `assist == PICKER` would silently tear down the picker.

### Fix

Add a defensive early-return at top of `update_suggestion`:

```python
def update_suggestion(self, ...) -> None:
    if self.assist in (AssistKind.OVERLAY, AssistKind.PICKER):
        return
    # ... existing body
```

### Tests (1)

- `test_update_suggestion_noop_during_picker` — set assist=PICKER, call update_suggestion, assert picker not torn down.

---

## CO-6 — File-drop flag covers all FilesDropped paths (M-C-5)

### Problem

`widget.py:774-812` wraps the file-drop handling in `try/finally` flipping `_handling_file_drop`. The flag is only checked at line 786 (history-idx invalidation early-out). The `_clear_assist_for_drop()` call routes through `_resolve_assist(NONE)` → reactive cascade; no current `watch_*` re-enters `on_text_area_changed`, but a future watcher calling `load_text` would bypass the guard.

### Fix

Document the invariant in a docstring on `_handling_file_drop` AND extend the early-out: every reactive watcher that calls `load_text` checks `self._handling_file_drop` and skips.

Practical step: audit `watch_*` methods on `HermesInput`; ensure none call `load_text`. If any do, add the guard. (Verification step, possibly no code change required.)

### Tests (1)

- `test_no_watcher_calls_load_text` — AST scan of `HermesInput` for `watch_*` methods that contain `load_text(`. Assert empty list, OR each found site has `_handling_file_drop` check.

---

## CO-7 — Close composer-concept v1.2 doc drift (D-1..D-5)

### Problem

`docs/composer-concept.md`:

- §8 still describes BASH suppression of SLASH as "coincidental"; code is explicit (`_autocomplete.py:46-54`).
- §6 drift entry on `--rev-search` host class — code has it (`_history.py:223, 269`); doc text reads as open.
- Line 147 / 194 OVERLAY source: doc says reads `--visible` CSS class; code reads `self.assist == AssistKind.OVERLAY`.
- Line 105 NORMAL · SLASH · OVERLAY mock legend not byte-exact with `LEGEND_ENTRIES["completion"]`.
- Cross-surface coupling table doesn't document `_open_skill_picker` return-value rollback path.

### Fix

Mint v1.3 of `docs/composer-concept.md`:

1. Mark drift §8 CLOSED ("explicit BASH guard added; suppression no longer coincidental").
2. Mark drift §6 CLOSED ("`--rev-search` host class added to `_history.py`").
3. Update line 147 / 194 OVERLAY source to "`assist == AssistKind.OVERLAY` (no DOM read; see SPEC-ASS)".
4. Update line 105 mock to either match `LEGEND_ENTRIES["completion"]` byte-exact OR document the `Ctrl+U`/`Ctrl+K` additions.
5. Add to coupling table: `_open_skill_picker(...) -> bool`, with note that `False` triggers rollback to NONE.

### Tests (2)

- `test_composer_concept_drift_8_closed` — grep doc for `coincidental`; assert any occurrence is alongside a CLOSED marker.
- `test_legend_matches_mock` — read line 105 mock; assert it matches `LEGEND_ENTRIES["completion"]` byte-exact (or that the mock explicitly notes the diff).

---

## CO-8 — Misc nits (LOW items rolled in)

### Problem

- `_history.py:447, 464` — missing space after comma (style nit).
- `_history.py:10` — `_normalize_slash_key` re-export comment is dead.
- `widget.py:329` `_refresh_placeholder` reads `self.app.size.width` pre-mount may crash (latent).
- `widget.py:349-350` `_set_input_locked` early-return pre-mount with no log.

### Fix

- Add the missing spaces (or run black/ruff on the file).
- Delete `_normalize_slash_key` re-export from `_history.py:10`.
- Wrap `_refresh_placeholder` `self.app` access in `try/except NoActiveAppError` falling back to width 80.
- Add `_log.debug("lock request pre-mount, skipped: locked=%s", locked)` in `_set_input_locked` pre-mount branch.

### Tests (2)

- `test_refresh_placeholder_pre_mount` — instantiate HermesInput, call `_refresh_placeholder` without mounting, assert no `NoActiveAppError`.
- `test_set_input_locked_logs_pre_mount` — patch `is_mounted` False; call `_set_input_locked(True)`; assert `_log.debug` called.

---

## Files Changed

| File | Change |
|---|---|
| `hermes_cli/tui/input/_history.py` | CO-1: rename `_apply_assist_for_tests` → `_apply_assist`; update docstring; collapse outer `getattr` fallback |
| `hermes_cli/tui/input/widget.py` | CO-1: update all call sites |
| `hermes_cli/tui/input/_history.py` | CO-1: update call sites in `update_suggestion`, `action_rev_search`, `_show_subcommand_completions` |
| `hermes_cli/tui/input/_autocomplete.py` | CO-2: remove runtime annotations on keystroke path; move field declarations to `HermesInput.__init__` |
| `hermes_cli/tui/input/widget.py` | CO-2: declare `self._dym_hint_pending: tuple[str, float] | None = None` in `__init__` |
| `hermes_cli/tui/input/_path_completion.py` | CO-3: reorder stale-batch key check before resolve call |
| `hermes_cli/tui/input/widget.py` | CO-4: stamp/invalidate paste guard in `_on_paste` and `_on_middle_click` |
| `hermes_cli/tui/input/_history.py` | CO-5: add `AssistKind.PICKER` guard at top of `update_suggestion` |
| `hermes_cli/tui/input/widget.py` | CO-6: audit `watch_*` methods; add `_handling_file_drop` docstring |
| `docs/composer-concept.md` | CO-7: mint v1.3 — close drift items D-1..D-5 |
| `hermes_cli/tui/input/_history.py` | CO-8: style nits (spaces after commas; remove dead re-export comment) |
| `hermes_cli/tui/input/widget.py` | CO-8: wrap `_refresh_placeholder` `self.app` access; add `_log.debug` in `_set_input_locked` pre-mount branch |
| `tests/tui/test_composer_polish.py` | new test file (11 tests) |

---

## Implementation order

1. **CO-1** — rename + collapse fallback. Small, isolated.
2. **CO-2** — annotation drop. Trivial.
3. **CO-3, CO-5** — ordering + defensive guards. Tested in isolation.
4. **CO-4** — paste race; needs the most care.
5. **CO-6** — verification step + possibly no change.
6. **CO-7** — doc edits only.
7. **CO-8** — style nits + small logs.

---

## Test file layout

```python
# tests/tui/test_composer_polish.py
class TestCO1_ApplyAssistRename: ...    # 1
class TestCO2_NoRuntimeAnnotation: ...  # 1
class TestCO3_StaleBatchReorder: ...    # 1
class TestCO4_PasteRace: ...            # 2
class TestCO5_UpdateSuggestionPickerGuard: ... # 1
class TestCO6_NoWatcherLoadText: ...    # 1
class TestCO7_ConceptDocDriftClosed: ... # 2
class TestCO8_MiscNits: ...             # 2
# Total: 11 tests
```
