# Mouse UX — F1: Shift+Click Range Select in HistorySearchOverlay

**Date:** 2026-04-20  
**Branch:** `worktree-mouse-ux` (based on `feat/tool-panel-v4`)  
**Scope:** `hermes_cli/tui/widgets.py`  
**Tests:** 5 existing (4 currently failing, 1 already passing); target: all 5 pass  
**Severity:** P2 (power-user multi-select in history search)

---

## Context

All other mouse UX issues (A1–A2, B1–B2, C1, D1–D2, E1, F2) are implemented.  
F1 is the sole remaining unimplemented item. Five tests exist in
`tests/tui/test_mouse_ux.py::TestF1ShiftClickRangeSelect` — four currently fail
because `TurnResultItem.on_click` ignores the shift modifier and
`HistorySearchOverlay` has no `_last_click_idx` or `_shift_selected` state. One
test (`test_shift_click_without_prior_click_is_single_select`) passes vacuously
since the current code always calls `action_jump_to` on any click.

---

## Current Behavior

`TurnResultItem.on_click` (widgets.py ~4430):

```python
def on_click(self, event: Any) -> None:
    if getattr(event, "button", 1) != 1:
        return
    try:
        overlay = self.app.query_one(HistorySearchOverlay)
    except NoMatches:
        return
    overlay.action_jump_to(self._entry, self._result)
```

- No shift handling.
- Every left-click immediately jumps to the turn and closes the overlay.
- `HistorySearchOverlay.__init__` has no `_last_click_idx` or `_shift_selected`.
- `action_jump()` uses only `_selected_idx` (keyboard navigation state).

---

## Target Behavior

| Interaction | Result |
|-------------|--------|
| Plain left-click on result | Dismiss overlay, jump to turn (unchanged) |
| Shift+left-click on result (with prior anchor) | Select range `[anchor, clicked]`; apply `--selected` CSS; do NOT jump |
| Shift+left-click (no prior anchor) | Falls through to plain click (jump) |
| Enter key with shift-selection active | Jump to item at `min(_shift_selected)` index |
| `open_search()` | Resets anchor and selection |

---

## Implementation

### 1. `HistorySearchOverlay.__init__` — add two attrs

```python
self._last_click_idx: int | None = None
self._shift_selected: set[int] = set()
```

Add immediately after `self._max_results = 50` (end of `__init__`).

**Also reset in `open_search()`** — add after `self._selected_idx = 0`:

```python
self._last_click_idx = None
self._shift_selected = set()
# Clear stale --selected CSS from reused TurnResultItems (update_from() doesn't touch classes)
for item in self.query(TurnResultItem):
    item.set_class(False, "--selected")
```

The `_render_results()` reuses existing `TurnResultItem` widgets via `update_from()`. `update_from()` updates only the label, not CSS classes. Without this clear, `--selected` classes from the previous session persist visually.

---

### 2. `TurnResultItem.on_click` — handle shift modifier

Full replacement:

```python
def on_click(self, event: Any) -> None:
    if getattr(event, "button", 1) != 1:
        return
    try:
        overlay = self.app.query_one(HistorySearchOverlay)
    except NoMatches:
        return

    items = list(overlay.query(TurnResultItem))
    try:
        idx = items.index(self)
    except ValueError:
        # Self not found in current result list — fall back to immediate jump
        overlay.action_jump_to(self._entry, self._result)
        return

    shift = bool(getattr(event, "shift", False))
    last_idx = getattr(overlay, "_last_click_idx", None)

    if shift and last_idx is not None:
        lo, hi = min(last_idx, idx), max(last_idx, idx)
        selected = set(range(lo, hi + 1))
        overlay._shift_selected = selected
        for i, item in enumerate(items):
            item.set_class(i in selected, "--selected")
        # Shift+click does not jump — user presses Enter to navigate
    else:
        # Plain click: clear any range, record new anchor, jump immediately
        overlay._last_click_idx = idx
        overlay._shift_selected = set()
        for item in items:
            item.set_class(False, "--selected")
        overlay.action_jump_to(self._entry, self._result)
```

**Notes:**
- `items.index(self)` uses identity equality (`__eq__` not overridden on Static subclass).
- `set_class(False, "--selected")` clears old range highlights before jump. No visual artifact.
- Shift+click without prior anchor (`last_idx is None`) falls through to plain click → jump.

---

### 3. `HistorySearchOverlay.action_jump` — check `_shift_selected`

Current (abridged):

```python
def action_jump(self) -> None:
    items = list(self.query(TurnResultItem))
    if not items:
        self.action_dismiss(); return
    idx = max(0, min(self._selected_idx, len(items) - 1))
    item = items[idx]
    ...
    self.action_dismiss()
    if entry is None: ...
    if isinstance(result, _SearchResult):
        self._scroll_to_match(entry, result)
```

Replace the `idx` computation and jump dispatch:

```python
def action_jump(self) -> None:
    items = list(self.query(TurnResultItem))
    if not items:
        self.action_dismiss()
        return
    if self._shift_selected:
        # Jump to lowest-indexed item in the shift selection
        idx = max(0, min(min(self._shift_selected), len(items) - 1))
        self.action_jump_to(items[idx]._entry, items[idx]._result)
        return
    idx = max(0, min(self._selected_idx, len(items) - 1))
    item = items[idx]
    result = item._result
    entry = item._entry
    cross = getattr(item, "_cross_result", None)
    self.action_dismiss()
    if entry is None:
        if cross is not None:
            self._handle_cross_session_jump(cross)
        return
    if isinstance(result, _SearchResult):
        self._scroll_to_match(entry, result)
```

**Why `action_jump_to` for shift path:** `action_jump_to` already handles `_CrossSessionResult`,
`entry is None`, and `_scroll_to_match` dispatch. Reusing it avoids code duplication and keeps
the two paths consistent.

---

## Tests (existing — must pass after impl)

All in `tests/tui/test_mouse_ux.py::TestF1ShiftClickRangeSelect`.

| Test | Status | Verifies |
|------|--------|---------|
| `test_plain_click_single_select_and_jump` | ❌ failing | Plain click sets `_last_click_idx`, clears `_shift_selected`, calls `action_jump_to` |
| `test_shift_click_range_select_no_jump` | ❌ failing | Shift+click sets `_shift_selected = {1,2,3}`, does NOT call `action_jump_to` |
| `test_shift_selected_css_applied_to_range` | ❌ failing | `--selected` class applied to items in range |
| `test_shift_click_without_prior_click_is_single_select` | ✅ passing | Shift+click with no prior anchor → falls through to jump (vacuously passes today; correct after impl) |
| `test_action_jump_uses_first_shift_selected` | ❌ failing | Enter with `_shift_selected = {2,3,4}` → scrolls to `items[2]._entry` |

---

## Edge Cases

| Case | Behavior |
|------|---------|
| Shift+click, no prior anchor | Single-select jump (plain click fallback) |
| Items list empty or self not in list | `ValueError` caught → plain jump |
| `_shift_selected` contains out-of-range index | `min(min(_shift_selected), len(items)-1)` clamps safely |
| Result list changes between anchor and shift-click | Index might shift; this is acceptable for P2 feature |
| Keyboard navigation (↑↓) while shift-selected | `_selected_idx` changes but Enter still uses `_shift_selected` (shift selection takes priority). Plain left-click is the only way to clear the range and resume keyboard-cursor navigation. |
| `open_search()` called again | Resets both `_last_click_idx` and `_shift_selected` |

---

## Non-Goals

- Shift+click in session overlay (`SessionOverlay`) — different overlay, different use case
- Multi-select copy to clipboard — not requested
- Visual indicator of anchor item beyond `--selected` class — CSS coverage sufficient
- Keyboard Shift+↓ to extend selection — mouse-only for now

---

## File Touch Summary

| File | Change |
|------|--------|
| `hermes_cli/tui/widgets.py` | `HistorySearchOverlay.__init__`: 2 new attrs; `open_search()`: reset 2 attrs; `TurnResultItem.on_click`: shift+range logic; `action_jump()`: shift path |
| `tests/tui/test_mouse_ux.py` | No changes — all 5 existing tests must pass |
