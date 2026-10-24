# TAUD-5 — GHOST Suggestion Channel Wiring Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-12
**Branch base:** `feat/textual-migration`
**Addresses:** COMP-1, COMP-2
**Test file:** `tests/tui/test_composer_ghost_channel.py`
**Estimated tests:** 12

---

## Summary

The composer's GHOST channel — Fish-style history completion described throughout `docs/composer-concept.md` §ASSIST and §Glossary — is entirely non-functional in shipped code. The data layer is intact (`AssistKind.GHOST`, `update_suggestion`, `_ghost_legend_shown`, `status_ghost_suggestion`) but the call site that POPULATES `self.suggestion` is never invoked, and the call site that would CONSUME it on Tab/→ never reads it.

Two single-call-site fixes restore the channel:
- COMP-1 wires `update_suggestion()` into `on_text_area_changed`.
- COMP-2 adds `action_cursor_right` to `_AutocompleteMixin`, which consumes the ghost suggestion; the existing `action_accept_autocomplete` already delegates to `self.action_cursor_right()` when no overlay is visible, so Tab acceptance comes for free.

---

## COMP-1 — Wire `update_suggestion()` into `on_text_area_changed`

### Problem

`input/_history.py:373` defines `update_suggestion`. Grep across `hermes_cli/` finds zero production callers. `on_text_area_changed` (`input/widget.py:681`) runs sanitization, `_update_autocomplete`, bash-class toggle, `_compute_mode` — and returns. `self.suggestion` is never set, so `AssistKind.GHOST` is never assigned and the A12 legend never raises.

### Fix

At the end of `on_text_area_changed` (`input/widget.py`), after the `_compute_mode()` call on line 736, add:

```python
        if not self._rev_mode and self.assist is not AssistKind.OVERLAY:
            self.update_suggestion()
```

**Why the overlay guard is at the call site, not inside `update_suggestion`:** `update_suggestion` does not check `self.assist` — it only guards against `_rev_mode`, short text, and cursor-not-at-end. Without this call-site guard, a history match could overwrite `assist` from OVERLAY to GHOST while the overlay is open. The guard here keeps `update_suggestion` a pure history-matching function.

**Note on COMP-14:** COMP-14 (`input/widget.py:730-734` — `_compute_mode` runs before bash-class flip) is a separate audit item with no implementation dependency on COMP-1. The ordering constraint here is simply: add after `_compute_mode()` at line 736, which is already the last statement in the method.

### Behavior table

| State | Text | Pre-fix `assist` | Post-fix `assist` |
|---|---|---|---|
| typing match | "git st" | NONE | GHOST + suggestion="atus --short" |
| rev-search | "git" | NONE | NONE (_rev_mode skip at call site) |
| no history match | "asdfgh" | NONE | NONE |
| overlay visible | "git st" | OVERLAY | OVERLAY (call-site overlay guard) |
| during sanitize | (in-flight) | (early return) | (early return, unchanged) |
| during history load | (in-flight) | (early return) | (early return, unchanged) |

### Tests (6)

- `test_text_change_populates_ghost_when_history_matches` — set history to `["git status --short"]`, type `"git st"`, assert `suggestion == "atus --short"` and `assist == AssistKind.GHOST`.
- `test_text_change_no_ghost_when_no_match` — type `"zzzz"`, assert `suggestion == ""` and `assist == AssistKind.NONE`.
- `test_text_change_skips_ghost_in_rev_mode` — set `_rev_mode=True`, type, assert `update_suggestion` not called.
- `test_text_change_skips_during_sanitize` — set `_sanitizing=True`, type, assert `update_suggestion` not called (method returns early before the call site).
- `test_text_change_skips_during_history_loading` — set `_history_loading=True`, type, assert no update (method returns early before the call site).
- `test_text_change_ghost_yields_to_overlay` — set `assist=AssistKind.OVERLAY`, type matching text, assert `assist` stays OVERLAY and `suggestion` unchanged.

---

## COMP-2 — Tab / → accept the ghost suggestion

### Problem

`input/_autocomplete.py:213–221`. When the completion overlay is not visible, `action_accept_autocomplete` delegates to `self.action_cursor_right()`. However, `action_cursor_right` is not overridden in any input mixin — it resolves directly to `TextArea.action_cursor_right`, which moves the cursor one column right. `self.suggestion` is never consumed. Concept §Glossary states ghost is accepted with Tab or `→`.

### Fix

Add `action_cursor_right` and `_cursor_at_end` to `_AutocompleteMixin` (`input/_autocomplete.py`). No changes to `action_accept_autocomplete` are required — it already delegates to `self.action_cursor_right()` when the overlay is hidden (line 220), so Tab acceptance flows through automatically.

**`_cursor_at_end` (new helper, add to `_AutocompleteMixin`):**

```python
def _cursor_at_end(self) -> bool:
    """Return True if cursor is at the very end of the text."""
    text = self.text  # type: ignore[attr-defined]
    row, col = self.cursor_location  # type: ignore[attr-defined]
    lines = text.split("\n")
    return row == len(lines) - 1 and col == len(lines[-1])
```

Place immediately before `action_cursor_right` in `_AutocompleteMixin`.

**`action_cursor_right` (new override, add to `_AutocompleteMixin`):**

```python
def action_cursor_right(self) -> None:
    """→: accept ghost suggestion when cursor is at end of text; otherwise plain right."""
    if self.suggestion and self._cursor_at_end():  # type: ignore[attr-defined]
        self.insert(self.suggestion)  # type: ignore[attr-defined]
        self._resolve_assist(AssistKind.NONE)  # type: ignore[attr-defined]
        return
    super().action_cursor_right()
```

`super()` here resolves to `TextArea.action_cursor_right` via the MRO (`HermesInput → _HistoryMixin → _AutocompleteMixin → _PathCompletionMixin → TextArea`). `TextArea.action_cursor_right` is the correct plain-cursor target.

**Tab flow (unchanged production code):** `action_accept_autocomplete` (line 219–220) already calls `self.action_cursor_right()` when overlay is hidden. With the new override, Tab → `action_accept_autocomplete` → `self.action_cursor_right()` → ghost accepted. No modification to `action_accept_autocomplete` is needed.

### Behavior table

| Overlay | Suggestion | Cursor | Tab pressed | → pressed |
|---|---|---|---|---|
| visible | any | any | existing overlay-accept logic (unchanged) | N/A — → is not bound to overlay accept |
| hidden | "atus" | at-end | `action_cursor_right` → insert "atus"; assist=NONE | `action_cursor_right` → insert "atus"; assist=NONE |
| hidden | "atus" | mid-text | `action_cursor_right` → `super()` (cursor moves) | `action_cursor_right` → `super()` (cursor moves) |
| hidden | "" | any | `action_cursor_right` → `super()` (cursor moves) | `action_cursor_right` → `super()` (cursor moves) |

### Tests (6)

- `test_tab_inserts_ghost_when_overlay_hidden` — set `suggestion="atus"`, text `"git st"`, cursor at end; call `action_accept_autocomplete`; assert text becomes `"git status"` and `assist == AssistKind.NONE`.
- `test_tab_falls_through_when_no_ghost_no_overlay` — empty suggestion, hidden overlay; call `action_accept_autocomplete`; assert `super().action_cursor_right()` was called (spy on parent).
- `test_arrow_right_at_end_accepts_ghost` — cursor at end, `suggestion="atus"`; call `action_cursor_right`; assert ghost inserted and `suggestion == ""`.
- `test_arrow_right_mid_text_does_not_accept_ghost` — cursor at column 0 (mid-text), `suggestion="atus"`; call `action_cursor_right`; assert suggestion preserved, `super().action_cursor_right()` called.
- `test_tab_with_overlay_visible_skips_ghost_path` — `assist=AssistKind.OVERLAY`, overlay visible; call `action_accept_autocomplete`; assert existing overlay accept logic runs (not `action_cursor_right`).
- `test_cursor_at_end_helper` — verify `_cursor_at_end()` returns True only when row and col are both at last line / last column; test single-line and multiline cases.

---

## Implementation order

1. COMP-1 (one conditional + call; immediately makes ghost suggestions VISIBLE).
2. COMP-2 (adds `_cursor_at_end` helper and `action_cursor_right` override; makes them ACCEPTABLE).
3. Visual smoke test in Pilot: type partial command from known history, verify ghost appears, Tab accepts.

---

## Test file layout

```
tests/tui/test_composer_ghost_channel.py
    TestComp1WireSuggestion          # 6 tests — COMP-1 call-site wiring
    TestComp2AcceptGhost             # 6 tests — COMP-2 action_cursor_right + _cursor_at_end
```
