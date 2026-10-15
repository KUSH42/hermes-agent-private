# Spec B — Composer Defects

**Status:** IMPLEMENTED
**Date:** 2026-05-17
**Branch base:** `feat/textual-migration`
**Addresses:** CMP-1, CMP-2, CMP-6, CMP-7, CMP-8, CMP-9, CMP-10, CMP-11, CMP-16 (from part-audit `audit_2026_05_17_part_composer.md`)
**Test file:** `tests/tui/test_composer_defects.py` (new)
**Estimated tests:** ~22
**Owner paths touched:** `hermes_cli/tui/input/widget.py`, `hermes_cli/tui/input/_history.py`, `hermes_cli/tui/input/_path_completion.py`, `hermes_cli/tui/input/_mode.py`, `hermes_cli/tui/input_widget.py`, `hermes_cli/tui/_composer_shared.py`, `hermes_cli/tui/completion_list.py`, `hermes_cli/tui/completion_overlay.py`, `hermes_cli/tui/path_search.py`

---

## Summary

Nine composer defects in three clusters:
- **Rev-search broken** (CMP-1, CMP-2): query never refines as user types; no-match exit silently loses draft.
- **Completion / overlay glitches** (CMP-6, CMP-7, CMP-8–11): GHOST→GHOST short-circuit, overlay flicker on every keystroke, `_path_overlay_pending` survives LOCKED entry causing mid-stream overlay flashes.
- **Path search perf** (CMP-16): unbounded cancel latency on wide directories.

All issues are user-visible and load-bearing in the composer-concept v1.4 frame.

---

## CMP-1 — Rev-search query never refines (HIGH)

### Problem
`_rev_query` is captured once on entry to REV_SEARCH mode (`input/_history.py:222`: `self._rev_query = current`) and is never updated while the user continues typing. Only two write sites exist: entry (line 222) and exit (`line 279`: `self._rev_query = ""`). `watch__rev_query` (`widget.py:1033`) only calls `_refresh_placeholder()` — it does not re-run the scan. Result: a rev-search session shows results for the initial text and ignores all subsequent typing.

### Fix
In `on_text_area_changed` (`input/widget.py:810`) — the single content-change handler — add a rev-search branch after the existing guards:
```python
if self._rev_mode:
    self._rev_query = self.text
    self._rev_search_find()
    return
```

Add token-bump invalidation (same pattern as ASSIST refresh) to avoid races with in-flight scans.

### Tests (4)
- `test_rev_search_updates_on_each_keystroke` — type "a", "ab", "abc"; assert three distinct history-scan calls with progressively longer queries.
- `test_rev_search_token_bump_cancels_stale_scan` — slow scan queued for "a"; type "ab"; assert "a" scan result discarded.
- `test_rev_search_empty_query_after_backspace_shows_no_match` — type and backspace to empty; assert placeholder restored.
- `test_rev_search_query_independent_of_initial_entry_state` — entering rev-search with non-empty draft does not pollute `_rev_query`.

---

## CMP-2 — Rev-search no-match exit silently leaves draft (HIGH)

### Problem
When rev-search exits via no-match path (escape or other), the user's pre-rev-search draft is lost silently. `_draft_stash` (`widget.py:208`) is stashed when entering rev-search but never restored on the no-match exit path in `_exit_rev_mode` (`_history.py:272`).

### Fix
On REV_SEARCH exit (all paths), call the stash-restore helper unconditionally before resetting mode. The stash field is `_draft_stash` (`widget.py:208`). In `_exit_rev_mode` (`input/_history.py:272`), restore from `_draft_stash` when `accept=False`. Mirrors the locked-mode stash/restore pattern documented in composer-concept §"locked stash/restore".

### Tests (2)
- `test_rev_search_no_match_exit_restores_draft` — draft "hello"; enter rev-search; type "zzz" (no match); escape; assert input shows "hello".
- `test_rev_search_match_acceptance_replaces_draft` — accepted match replaces, doesn't restore.

---

## CMP-6 — GHOST→GHOST short-circuits legend wiring (HIGH)

### Problem
The ASSIST state transition from GHOST to GHOST is treated as a no-op and the legend-bar wiring is skipped. But a GHOST→GHOST transition can change the *kind* of ghost (path-hint vs subcommand-hint), and the legend must update accordingly.

### Fix
Remove the early-return on identical ASSIST state. Compare ASSIST kind separately; if either state or kind changed, re-run legend wiring.

### Tests (2)
- `test_ghost_to_ghost_path_to_subcommand_updates_legend` — switch ghost kind without leaving GHOST state; assert legend bar text changes.
- `test_ghost_to_ghost_same_kind_skips_redundant_wiring` — identical state and kind; assert legend setter not called (preserves the perf intent of the original short-circuit).

---

## CMP-7 — Completion list clears on every keystroke before debounce (HIGH)

### Problem
`_show_path_completions` calls `completion_list.clear()` synchronously on every keystroke, then schedules the debounced fill. Result: visible flicker, lost selection highlight when user is mid-arrow-navigation through results.

### Fix
Defer the `VirtualCompletionList.clear()` (`completion_list.py`) until the debounce fires; if debounce produces results, swap the list contents (clear + populate inside the same callback). If debounce produces no results, hide the overlay then clear.

Add an explicit guard: do not clear during active keyboard navigation (when user pressed Up/Down within the last N ms).

### Tests (3)
- `test_completions_no_flicker_on_typing` — measure `clear()` call count over 5 keystrokes with debounce mocked; assert ≤1 clear.
- `test_completion_selection_preserved_during_navigation` — arrow-down to highlight item 2; type continuation char that doesn't change result set; assert highlight stays on item 2.
- `test_completion_overlay_hidden_then_cleared_on_empty_result` — assert order: hide then clear.

---

## CMP-8 / CMP-9 / CMP-10 / CMP-11 — `_path_overlay_pending` not cleared on LOCKED entry (MED, grouped)

### Problem
When the composer enters LOCKED mode (during stream), `_path_overlay_pending` may be `True` from a just-typed path-trigger character. Result: overlay opens mid-stream once the debounce fires.

### Fix
On LOCKED mode entry, unconditionally clear `_path_overlay_pending`, cancel any pending debounce timer, and dismiss any visible completion overlay.

Add the symmetric guard in the debounce callback: if mode is LOCKED when the timer fires, no-op and return early.

### Tests (4)
- `test_path_overlay_pending_cleared_on_locked_entry`
- `test_path_completion_debounce_cancelled_on_locked_entry`
- `test_visible_completion_overlay_dismissed_on_locked_entry`
- `test_debounce_callback_noop_when_mode_locked`

---

## CMP-16 — Path-search per-directory cancel latency unbounded (HIGH)

### Problem
`path_search.py` checks the cancellation token once per directory entry, not once per `BATCH` results. On a directory with 50k+ entries (e.g. `node_modules`), the cancel check fires only after the directory is fully walked.

### Fix
Move the cancellation check to fire every `BATCH` (already 512) result yields, OR after every N=100 entries scanned, whichever comes first. Test the wall-clock cancellation latency on a wide directory.

### Tests (3)
- `test_path_search_cancels_within_n_entries_on_wide_dir` — mock 100k-entry dir; cancel after 10 entries scanned; assert <200 iterations before raise.
- `test_path_search_batch_yield_still_works` — verify the existing BATCH yield behavior unchanged.
- `test_path_search_cancel_during_dfs_descent` — cancel while descending; assert no further descent.

---

## Files Changed

**Modified:**
- `hermes_cli/tui/input/_history.py` — CMP-1 (`_rev_query` update on typing), CMP-2 (`_draft_stash` restore on exit)
- `hermes_cli/tui/input/_path_completion.py` — CMP-7 (defer `VirtualCompletionList.clear()`), CMP-8–11 (LOCKED guards)
- `hermes_cli/tui/path_search.py` — CMP-16 (cancel-check frequency)
- `hermes_cli/tui/input/widget.py` — CMP-6 (GHOST→GHOST legend wiring)
- `tests/tui/test_composer_defects.py` — new test file (22 tests)

---

## Cross-cluster: token-bump invalidation discipline

CMP-1 introduces token-bump in REV_SEARCH; CMP-7 already uses debounce. Add an invariant test:

### Tests (4)
- `test_token_bump_invalidates_all_completion_kinds`
- `test_assist_refresh_uses_existing_token`
- `test_no_double_completion_dispatch_per_token`
- `test_token_monotonic_across_mode_transitions`

---

## Implementation order

1. CMP-1, CMP-2 (rev-search cluster — independent, small).
2. CMP-7 (debounce/clear — touches completion overlay).
3. CMP-8–11 (LOCKED entry guards — depends on CMP-7's overlay-dismiss helper).
4. CMP-6 (GHOST→GHOST legend — independent).
5. CMP-16 (path-search perf — independent, can run in parallel with any of the above).

---

## Test file layout

```python
# tests/tui/test_composer_defects.py
class TestRevSearch: ...                  # 6 tests (CMP-1, CMP-2)
class TestGhostTransitions: ...           # 2 tests (CMP-6)
class TestCompletionOverlayFlicker: ...   # 3 tests (CMP-7)
class TestLockedEntryGuards: ...          # 4 tests (CMP-8–11)
class TestPathSearchCancel: ...           # 3 tests (CMP-16)
class TestTokenBumpInvariants: ...        # 4 tests
# Total: 22
```
