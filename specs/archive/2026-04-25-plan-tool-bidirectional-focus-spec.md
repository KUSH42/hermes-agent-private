# PlanPanel ↔ ToolPanel — Bidirectional Focus Spec

**Status:** DRAFT
**Date:** 2026-04-25
**Branch base:** `feat/textual-migration`
**Addresses:** Audit issue (PlanPanel ↔ ToolPanel focus, tool-call-system UX audit, 2026-04-25)
**Test file:** `tests/tui/test_plan_tool_bidirectional_focus.py`
**Estimated tests:** 12

---

## Summary

Today the PlanPanel → ToolPanel direction works: clicking a plan entry scrolls the response pane to the matching ToolBlock. The reverse direction does not exist — focusing a ToolBlock in the response pane does not highlight its plan entry. With long transcripts (10+ tools per turn), users lose orientation: "which plan step am I looking at?" requires manual cross-reference. This spec wires the reverse signal: when a ToolBlock is focused (keyboard or mouse), the PlanPanel highlights the corresponding entry. Optionally adds a keyboard binding to jump from a focused ToolBlock back to its plan entry.

---

## NAV-1 — Tool focus emits a `ToolFocused` message

### Problem

`tool_blocks/_block.py` ToolBlock receives focus events but does not emit a message identifying the tool. PlanPanel has no observable signal to react to.

### Fix

ToolBlock gains:

```python
class ToolFocused(Message):
    """Posted when a ToolBlock receives focus. Bubbles to App."""
    def __init__(self, tool_id: str) -> None:
        super().__init__()
        self.tool_id = tool_id

def on_focus(self, event: events.Focus) -> None:
    super().on_focus(event)
    self.post_message(self.ToolFocused(self.tool_id))
```

`tool_id` is the existing stable identifier already used by PlanPanel for its entry-to-tool mapping (per plan_panel_r1 spec — the `tool_batch_callback` already passes it).

### Tests (3)

- `test_tool_focus_emits_tool_focused_message`
- `test_message_carries_correct_tool_id`
- `test_message_bubbles_to_app`

---

## NAV-2 — PlanPanel listens and highlights matching entry

### Problem

PlanPanel has no `on_tool_focused` handler.

### Fix

`widgets/plan_panel.py` adds:

```python
def on_tool_focused(self, message: ToolBlock.ToolFocused) -> None:
    self._highlight_entry(message.tool_id)

def _highlight_entry(self, tool_id: str) -> None:
    for entry in self.query(_PlanEntry):
        entry.set_class(entry.tool_id == tool_id, "--focused-mirror")
    # Auto-scroll PlanPanel so the highlighted entry is visible
    target = next((e for e in self.query(_PlanEntry) if e.tool_id == tool_id), None)
    if target is not None:
        self.scroll_to_widget(target, animate=False)
```

The `--focused-mirror` CSS class applies a left-edge accent stripe (1 cell, `roles.accent_active`). It is **distinct** from `:focus` styling because the plan entry itself is not focused — only mirrored. Visual cue is muted (50% alpha if supported, else dim) to avoid "stealing" focus appearance.

### Behavior table

| Action | PlanPanel state |
|--------|------------------|
| User Tab-focuses ToolBlock #3 | Entry #3 gets `--focused-mirror` class, scrolls into view |
| User Tab-focuses ToolBlock #4 | Entry #3 loses class, entry #4 gets it |
| User clicks PlanPanel entry #5 | Pre-existing scroll-to behavior; `--focused-mirror` does not apply (only mirrors *from tools*) |
| Focus leaves response pane entirely | All `--focused-mirror` classes cleared |

### Tests (5)

- `test_plan_panel_mirrors_focus_on_message`
- `test_only_one_entry_mirrored_at_a_time`
- `test_focus_change_clears_previous_mirror`
- `test_plan_panel_scrolls_to_mirrored_entry`
- `test_focus_leaving_response_pane_clears_all_mirrors`

---

## NAV-3 — Keyboard binding to jump from tool to plan entry

### Problem

Even with mirroring, a user reading a long ToolBlock has no fast way to jump focus to the corresponding plan entry (e.g. to re-read the original task, or to navigate to a sibling plan step).

### Fix

ToolBlock gains a binding `g p` ("go plan") — when a ToolBlock is focused, pressing `g` then `p` moves focus to the corresponding plan entry. Uses Textual's chord binding pattern (already in use elsewhere in the repo).

The reverse — `g t` from a plan entry — already works by clicking, but adding it as a keyboard chord on `_PlanEntry` is cheap and symmetric: focus the plan entry, press `g t`, focus moves to the linked ToolBlock and scrolls into view.

Both bindings appear in the focused widget's footer hint when active.

### Behavior table

| Focus | Chord | Result |
|-------|-------|--------|
| ToolBlock | `g p` | Focus moves to matching plan entry; entry briefly flashes |
| Plan entry | `g t` | Focus moves to matching ToolBlock; ToolBlock scrolls into view + briefly flashes |
| ToolBlock with no plan entry (e.g. orphan tool, manual invocation) | `g p` | No-op + flash hint "no plan entry" via FeedbackService |
| Plan entry whose tool was unmounted | `g t` | No-op + flash hint "tool unavailable" |

### Tests (4)

- `test_g_p_chord_focuses_plan_entry`
- `test_g_t_chord_focuses_tool_block`
- `test_chord_handles_missing_plan_entry`
- `test_chord_handles_unmounted_tool`

---

## NAV-4 — Mirror suppression during streaming

### Problem

While a tool is streaming, focus events fire frequently as the user scrolls or as the ToolBlock auto-resizes. Mirroring every focus event would cause the PlanPanel to flicker.

### Fix

Debounce `on_tool_focused` in PlanPanel: ignore subsequent focus events for the same `tool_id` within 50ms. Use the existing debounce helper from `_grammar.py` or add one if none exists.

Streaming itself does not suppress mirroring entirely — the user can still focus a streaming tool and see its plan entry highlighted; only rapid re-fires for the same id are debounced.

### Tests — none additional

(Covered indirectly by NAV-2 tests; debounce is implementation detail. No dedicated test required to keep this spec ≤12 tests.)

---

## Implementation order

1. **NAV-1** first — message contract; no UI change yet.
2. **NAV-2** — PlanPanel mirror handler; visible change.
3. **NAV-3** — keyboard chord; depends on NAV-2 being stable so users have visual confirmation that the chord worked.
4. **NAV-4** — debounce; ship with NAV-2.

---

## Open questions

1. Should `--focused-mirror` persist after focus leaves the response pane (sticky last-viewed) or clear (current spec)? Current spec: clear. Worth revisiting after dogfooding.
2. Should there be a "lock" mode where the PlanPanel always mirrors the *currently visible* tool (scroll-driven, not focus-driven)? Out of scope for this spec; would be a follow-up.

---

## Test file layout

```python
# tests/tui/test_plan_tool_bidirectional_focus.py

class TestNav1ToolFocusedMessage: ...   # 3 tests
class TestNav2PlanPanelMirror: ...      # 5 tests
class TestNav3KeyboardChords: ...       # 4 tests
# Total: 12 tests
```

Tests use a small mounted DOM with one PlanPanel and 3 ToolBlocks (Pilot fixture). Focus is driven via `pilot.press("tab")` and chords via `pilot.press("g", "p")`.
