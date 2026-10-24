# Composer — residual drift + path-search cwd race spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** CMP-M1, CMP-M2, CMP-M3, CMP-M4, CMP-M5
**Test file:** `tests/tui/test_composer_residue.py`
**Estimated tests:** 14

---

## Summary

Five composer drift items not closed by TAUD-5/6/7/12/13. (M1) History cap doc/code mismatch — concept says 5000, code says 200. (M2) Path-search cwd race: cwd captured at debounce-schedule is not re-used at batch-arrival, so a `cd` mid-debounce drops all candidates. (M3) `_set_input_locked(True)` while input is already-disabled stashes `True`, then unlock keeps `disabled=True` forever. (M4) Concept drift §13 (mid-word completion gate) is stale; code never enforced it. (M5) `_compute_mode()` reads `assist` before the write completes during `_resolve_assist`, producing one cycle of stale mode.

---

## CMP-M1 — History cap mismatch

### Problem

`hermes_cli/tui/input/_constants.py:11`:
```python
_MAX_HISTORY = 200
```

`docs/composer-concept.md` drift §10: "acceptable up to the default 5000-entry cap".

### Fix

Bump `_MAX_HISTORY = 5000` (matches concept and prompt_toolkit parity). Cost: rewriting 5000 entries on submit is still well under 5ms.

### Tests (2)

- `test_max_history_constant_equals_5000` — exact constant assertion.
- `test_history_truncates_at_5000` — feed 5001 entries; assert oldest dropped.

---

## CMP-M2 — Path-search cwd race

### Problem

`hermes_cli/tui/input/_path_completion.py:201-245`:
```python
def _show_path_completions(self, fragment: str) -> None:
    ...
    cwd = self._working_directory()
    ...
    self._path_debounce_timer = self.set_timer(
        0.12, partial(self._fire_path_search, fragment=fragment, token=token, cwd=cwd)
    )

def on_path_search_provider_batch(self, message):
    ...
    request = self._resolve_path_search_request()   # NO cwd= arg → defaults to current _working_directory()
    ...
    ranked = fuzzy_rank(request.match_query or ..., ...)
```

`_fire_path_search` correctly passes the captured `cwd` to `_resolve_path_search_request(cwd=cwd)`. However `on_path_search_provider_batch` (line 231) re-calls `_resolve_path_search_request()` with no `cwd=`, so `match_query` is recomputed against the *current* `_working_directory()` — which may differ if the user `cd`s during the debounce window. All candidates then fail re-rank and are dropped. Additionally `_push_to_list` (line 252) makes the same uncached call.

### Fix

1. Add `_current_search_cwd: Path | None = None` class-level attribute on `_PathCompletionMixin`.
2. At `_fire_path_search` entry (before calling `_resolve_path_search_request`), set `self._current_search_cwd = cwd`.
3. In `on_path_search_provider_batch`, pass `cwd=self._current_search_cwd` to `_resolve_path_search_request()`.
4. In `_push_to_list`, pass `cwd=self._current_search_cwd` to `_resolve_path_search_request()`. When `_current_search_cwd is None` (e.g. calls from `_autocomplete.py` or `_history.py` — not path searches), `_resolve_path_search_request` already falls back to `_working_directory()` via its existing `cwd = cwd if cwd is not None else self._working_directory()` guard — no behaviour change on those call paths.
5. Clear `_current_search_cwd = None` after the final batch is processed (`if message.final:` block in `on_path_search_provider_batch`).

### Tests (4)

- `test_path_search_cwd_pinned_through_batch` — schedule with cwd=A, `cd` to B mid-debounce, batch arrives; assert rerank uses cwd=A.
- `test_path_search_cwd_cleared_after_final_batch` — after final batch, `_current_search_cwd is None`.
- `test_path_search_two_concurrent_dispatches_use_correct_cwd` — dispatch with cwd=A, dispatch with cwd=B; assert each batch reranks against its own cwd (TAUD-12 token still discriminates).
- `test_path_search_existing_token_monotonicity_preserved` — regression for TAUD-12.

---

## CMP-M3 — Lock-while-disabled stashes True

### Problem

`hermes_cli/tui/input/widget.py:290-318`:
```python
def _set_input_locked(self, locked: bool) -> None:
    if locked:
        if self._locked: return
        self._pre_lock_disabled = self.disabled   # captures True if already disabled
        self._locked = True
        self.disabled = True
    else:
        if not self._locked: return
        self.disabled = self._pre_lock_disabled   # restores True
        self._locked = False
```

If composer was externally disabled before first lock, unlock leaves `disabled=True` permanently.

### Behavior table

| `disabled` before lock | After `_set_input_locked(True)` | After `_set_input_locked(False)` (current) | After `_set_input_locked(False)` (fixed) |
|---|---|---|---|
| `False` | `True` | `False` | `False` |
| `True` | `True` | `True` ← bug | `False` |

### Fix

Change unlock to always restore to `False` (option b — no precondition assumption). The only lines to remove/change from the current `widget.py:305-313` body are:

- Remove line `self._pre_lock_disabled = self.disabled` (lock branch)
- Change `self.disabled = getattr(self, "_pre_lock_disabled", False)` → `self.disabled = False` (unlock branch)

All other lines (`self._locked = True/False`, `self.add_class("--locked")`, `self.remove_class("--locked")`, `self._refresh_placeholder()`, mode sync) are unchanged.

Drop `_pre_lock_disabled` entirely — its only consumer is the bug. Update the `_set_input_locked` docstring at `widget.py:293-298` to remove the reference to `_pre_lock_disabled`. Document in `composer-concept.md`: "external `disabled` state is not preserved across lock cycles".

### Tests (3)

- `test_lock_unlock_clears_disabled` — pre-disable, lock, unlock; assert `disabled is False`.
- `test_lock_unlock_idempotent` — lock×2, unlock; `disabled is False`.
- `test_pre_lock_disabled_attribute_removed` — `hasattr(widget, "_pre_lock_disabled") is False`.

### Implementation amendment (2026-05-16 reconciliation)

**The Fix above was REVERSED at implementation time.** The shipped contract
preserves `_pre_lock_disabled` and restores it on unlock — the opposite of
what this section originally proposed. See `hermes_cli/tui/input/widget.py:339-368`
(landed 2026-05-12 with the CMP-4 comment "External `disabled` state IS
preserved across lock cycles").

Rationale (recovered from the as-shipped code): the original CMP-M3
proposal would have silently un-disabled a widget that an external caller
had explicitly disabled (e.g. agent-running state). Preserving the
pre-lock value is the safer contract for callers that don't know whether
a lock was active when they set `disabled = True`.

Effective behavior table (supersedes the one above):

| `disabled` before lock | After lock | After unlock |
|---|---|---|
| `False` | `True` | `False` |
| `True`  | `True` | `True` (restored)  |

Effective test (see `tests/tui/test_composer_residue.py::test_lock_unlock_restores_pre_lock_disabled`):
the originally-proposed `test_lock_unlock_clears_disabled` and
`test_pre_lock_disabled_attribute_removed` are NOT present in the shipped
suite — they would assert the reversed contract.

`docs/composer-concept.md` should NOT carry the "external `disabled` state
is not preserved across lock cycles" note proposed above; if present, it
should be reversed.

---

## CMP-M4 — Concept drift §13 stale

### Problem

`docs/composer-concept.md` drift §13 claims `action_accept_autocomplete` requires cursor at end. `hermes_cli/tui/input/_autocomplete.py:213-261` has no such check; it always accepts the highlighted entry, splicing at `trig.start`/`cursor_position`.

### Fix

Doc-only — drop drift §13 from `composer-concept.md`. Add a single bullet to "Closed drift items" log: "§13 removed 2026-05-12 — mid-word accept is the intentional behaviour".

### Tests (1)

- `test_composer_concept_does_not_claim_cursor_at_end_required` — parse doc; assert no "cursor at end" claim about accept.

---

## CMP-M5 — _compute_mode reads stale assist

### Problem

`hermes_cli/tui/input/_path_completion.py:55-92` (both methods live on `_PathCompletionMixin`, not `widget.py`):
```python
# _path_completion.py:55-70
def _show_completion_overlay(self) -> None:
    ...
    try:
        self._mode = self._compute_mode()   # reads self.assist (still old value)
    except AttributeError as exc:
        ...

# _path_completion.py:72-92
def _hide_completion_overlay(self) -> None:
    ...
    try:
        self._mode = self._compute_mode()   # reads self.assist (still old value)
    except AttributeError as exc:
        ...
```

These are called from `_resolve_assist` (`widget.py:349,376`) **before** `self.assist = target` at `widget.py:402`. `_compute_mode()` reads `self.assist` (line 845), so it sees the old value for one cycle. Chevron/legend show NORMAL until `watch_assist` ticks.

### Fix

Remove the eager `self._mode = self._compute_mode()` try/except blocks from `_show_completion_overlay` (`_path_completion.py:66-70`) and `_hide_completion_overlay` (`_path_completion.py:88-92`). Let `watch_assist` (which already runs `self._mode = self._compute_mode()` at `widget.py:863`) handle the mode update after the `self.assist` write is committed.

### Tests (4)

- `test_show_completion_overlay_does_not_set_mode_eagerly` — call `_show_completion_overlay`; assert `_mode` unchanged until `watch_assist` runs.
- `test_resolve_assist_overlay_sets_mode_to_completion` — call `_resolve_assist(OVERLAY)`; after watcher tick, `_mode == COMPLETION`.
- `test_resolve_assist_none_sets_mode_to_normal` — after `_resolve_assist(NONE)`, `_mode == NORMAL`.
- `test_mode_chip_renders_correct_value_post_assist_write` — integration: chevron renders correct mode after first watcher tick.

---

## Implementation order

1. CMP-M1 (one-line constant).
2. CMP-M3 (small refactor; closes data-loss bug).
3. CMP-M2 (race fix; needs targeted tests).
4. CMP-M5 (control-flow shuffle; small risk).
5. CMP-M4 (doc only, last).

---

## Test file layout

```python
# tests/tui/test_composer_residue.py

class TestHistoryCap: ...                  # 2 tests
class TestPathSearchCwdPinning: ...        # 4 tests
class TestInputLockStateRestore: ...       # 3 tests
class TestConceptDoc13Removed: ...         # 1 test
class TestComputeModeAfterResolveAssist: ... # 4 tests
# Total: 14 tests
```
