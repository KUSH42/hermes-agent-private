# Browse Mode Navigation Markers — Spec

**Status:** Implemented  
**Date:** 2026-04-19  
**Scope:** Extend browse mode to support code blocks, diff blocks, and user message (turn-start) anchors. Does NOT redesign existing ToolHeader cycling.

---

## 1. Problem Statement

Browse mode (`browse_mode: reactive[bool]`) currently cycles only `ToolHeader` widgets via Tab/Shift+Tab. Three important content types have no browse navigation support:

| Content type | Widget | Currently browseable? |
|---|---|---|
| Fenced code block | `StreamingCodeBlock` | ❌ |
| Diff block (injected via `inject_diff`) | Existing `ToolHeader` inside `StreamingToolBlock` | ❌ no distinct label prefix |
| User message / turn start | `UserMessagePanel` | ❌ |

Note: `inject_diff()` does NOT create a new `ToolHeader` — `StreamingToolBlock` inherits one from `ToolBlock`. `inject_diff` adds diff content to the existing STB body. Those existing ToolHeaders are already Tab-reachable but have no diff-specific label prefix.

Users cannot jump to "the code block in this response" or "the start of the previous turn" without scrolling manually.

---

## 2. Design Goals

- **G1** — Unified anchor list: one ordered list of all navigable anchors in document order, covering all three new types plus existing ToolHeaders.
- **G2** — Type-filtered jump: `[` / `]` jump backward/forward among all anchors; `{` / `}` (Shift+`[`/`]`) jump only among code blocks; `Alt+↑` / `Alt+↓` jump only among turn starts.
- **G3** — No DOM regression: existing Tab/Shift+Tab ToolHeader cycling is unchanged.
- **G4** — Scroll into view: every anchor jump scrolls the target to the center of the viewport.
- **G5** — Status feedback: `_browse_hint` reactive updates StatusBar with anchor context ("Code 2/3 · Turn 4").
- **G6** — No anchor duplication: each `ToolHeader` appears exactly once in the anchor list regardless of whether it wraps a diff or a regular tool call.

---

## 3. Anchor Types

```python
from enum import Enum

class BrowseAnchorType(Enum):
    TURN_START   = "turn_start"    # UserMessagePanel
    CODE_BLOCK   = "code_block"    # StreamingCodeBlock
    TOOL_BLOCK   = "tool_block"    # ToolHeader (existing)
```

---

## 4. Anchor Registry

### 4.1 BrowseAnchor dataclass

```python
@dataclass
class BrowseAnchor:
    anchor_type: BrowseAnchorType
    widget: Widget            # The widget to scroll_to_widget / focus
    label: str                # Short label for status bar display
    turn_id: int              # Which turn this belongs to (0 = pre-first-message)
```

### 4.2 State on HermesApp

```python
# In HermesApp class body
_browse_anchors: list[BrowseAnchor] = []
_browse_cursor: int = 0              # position in unified anchor list ([]/{}/ Alt+↑↓ path)
_browse_hint: reactive[str] = reactive("")  # shown in StatusBar when non-empty
```

**Separation of concerns:**
- `browse_index` (existing reactive) — Tab/Shift+Tab position within the ToolHeader-only list. StatusBar already renders `BROWSE ▸{browse_index+1}/{browse_total}` from it.
- `_browse_cursor` (new plain int) — position within `_browse_anchors` (all types). Updated by `_jump_anchor` / `_focus_anchor`.
- `_browse_hint` (new reactive str) — set by `_update_browse_status`; displayed by StatusBar when non-empty; cleared on browse mode exit.

These are independent. Tab cycling does NOT update `_browse_cursor`. `[`/`]` cycling does NOT update `browse_index`.

### 4.3 Rebuilding the anchor list

```python
def _rebuild_browse_anchors(self) -> None:
    """Rebuild anchor list in DOM (document) order. Clamp cursor to valid range."""
    from hermes_cli.tui.tool_blocks import ToolHeader
    output = self.query_one(OutputPanel)
    anchors: list[BrowseAnchor] = []
    turn_id = 0

    for widget in output.walk_children(with_self=False):
        if isinstance(widget, UserMessagePanel):
            turn_id += 1
            anchors.append(BrowseAnchor(
                anchor_type=BrowseAnchorType.TURN_START,
                widget=widget,
                label=f"Turn {turn_id}",
                turn_id=turn_id,
            ))
        elif isinstance(widget, StreamingCodeBlock):
            # Exclude blocks still streaming (content partial, label unstable)
            if widget.is_mounted and widget._state != "STREAMING":
                anchors.append(BrowseAnchor(
                    anchor_type=BrowseAnchorType.CODE_BLOCK,
                    widget=widget,
                    label=f"Code · {widget._lang or 'text'}",
                    turn_id=turn_id,
                ))
        elif isinstance(widget, ToolHeader):
            label = widget._label or "Tool"
            if widget.has_class("--diff-header"):
                label = f"Diff · {label}"
            anchors.append(BrowseAnchor(
                anchor_type=BrowseAnchorType.TOOL_BLOCK,
                widget=widget,
                label=label,
                turn_id=turn_id,
            ))

    self._browse_anchors = anchors
    # Clamp cursor to valid range after rebuild
    if anchors:
        self._browse_cursor = min(self._browse_cursor, len(anchors) - 1)
    else:
        self._browse_cursor = 0
```

**Streaming attribute:** `StreamingCodeBlock._state` is a three-state machine: `"STREAMING"` (initial), `"COMPLETE"` (set in `finalize_syntax()`), `"FLUSHED"` (set in `flush()`). Check `widget._state != "STREAMING"` — not a boolean flag.

**ToolHeader label attribute:** `ToolHeader._label` (not `_title`). Set in `ToolHeader.__init__`.

**Cursor reset vs clamp:** `_rebuild_browse_anchors` always **clamps** `_browse_cursor` to a valid range (preserves position). Callers that want a reset must set `_browse_cursor = 0` explicitly before calling rebuild.

Call `_rebuild_browse_anchors()`:
- `watch_browse_mode(True)`: set `self._browse_cursor = 0` first, then call rebuild (clamp preserves 0)
- `watch_agent_running(False)`: call rebuild directly — clamp preserves user's current position
- NOT on every keypress

---

## 5. Key Bindings

### 5.1 Browse mode entry guard change

Current guard (line ~3045 of app.py) requires ToolHeaders to exist before allowing entry:
```python
# Current (to be removed):
if no_overlay and not self.agent_running:
    headers = list(self.query(ToolHeader))
    if headers:
        self.browse_mode = True
```

New guard — allow entry even with zero anchors:
```python
# New:
if no_overlay and not self.agent_running:
    self.browse_mode = True
```

Rationale: with the unified anchor list, the user may want to navigate to `TURN_START` anchors even when no tool blocks exist.

### 5.2 New bindings

Added to `on_key` browse mode block, as explicit `elif key ==` branches **before** the printable catch-all (currently the last branch in the browse block). Position matters: `[`, `]`, `{`, `}` are printable characters and would otherwise exit browse mode.

```
[           — jump to previous anchor (any type)      → _jump_anchor(-1)
]           — jump to next anchor (any type)           → _jump_anchor(+1)
{           — jump to previous CODE_BLOCK anchor       → _jump_anchor(-1, CODE_BLOCK)
}           — jump to next CODE_BLOCK anchor            → _jump_anchor(+1, CODE_BLOCK)
Alt+Up      — jump to previous TURN_START anchor       → _jump_anchor(-1, TURN_START)
Alt+Down    — jump to next TURN_START anchor            → _jump_anchor(+1, TURN_START)
```

### 5.3 Existing bindings — unchanged

```
Tab         — next ToolHeader (TOOL_BLOCK type only, legacy behavior)
Shift+Tab   — previous ToolHeader (TOOL_BLOCK type only, legacy behavior)
Enter       — toggle focused tool block
c           — copy focused tool block
a           — expand all
A           — collapse all
Escape      — exit browse mode
```

Tab/Shift+Tab continue using `list(self.query(ToolHeader))` path with `browse_index`. No change.

---

## 6. Navigation Implementation

### 6.1 `_jump_anchor(direction, filter_type=None)`

```python
def _jump_anchor(
    self,
    direction: int,                         # +1 = forward, -1 = backward
    filter_type: BrowseAnchorType | None = None,
) -> None:
    """Jump to next/previous anchor in the list, optionally filtered by type."""
    if not self._browse_anchors:
        self._rebuild_browse_anchors()
    if not self._browse_anchors:
        return

    candidates = [
        (i, a) for i, a in enumerate(self._browse_anchors)
        if filter_type is None or a.anchor_type == filter_type
    ]
    if not candidates:
        return

    if direction == 1:
        for idx, anchor in candidates:
            if idx > self._browse_cursor:
                self._focus_anchor(idx, anchor)
                return
        self._focus_anchor(*candidates[0])   # wrap to first
    else:
        for idx, anchor in reversed(candidates):
            if idx < self._browse_cursor:
                self._focus_anchor(idx, anchor)
                return
        self._focus_anchor(*candidates[-1])  # wrap to last
```

### 6.2 `_focus_anchor(idx, anchor)`

```python
def _focus_anchor(self, idx: int, anchor: BrowseAnchor, *, _retry: bool = True) -> None:
    w = anchor.widget
    if not w.is_mounted:
        # Widget removed from DOM between rebuild and focus — rebuild and retry once
        if _retry:
            self._rebuild_browse_anchors()
            # Find same anchor type at same position if possible
            for new_idx, new_anchor in enumerate(self._browse_anchors):
                if new_anchor.anchor_type == anchor.anchor_type:
                    self._focus_anchor(new_idx, new_anchor, _retry=False)
                    return
        return  # give up gracefully

    self._browse_cursor = idx
    self.query_one(OutputPanel).scroll_to_widget(w, animate=True, center=True)
    self._clear_browse_highlight()
    w.add_class("--browse-focused")
    self._update_browse_status(anchor)
```

### 6.3 `_clear_browse_highlight()`

```python
def _clear_browse_highlight(self) -> None:
    for w in self.query(".--browse-focused"):
        w.remove_class("--browse-focused")
```

Called before each new `_focus_anchor` call and in `watch_browse_mode(False)`.

---

## 7. CSS Markers

Add to `hermes_cli/tui/hermes.tcss`:

```css
/* Browse mode — unified anchor highlight */
.--browse-focused {
    border: tall $accent 40%;
    background: $accent 8%;
}

StreamingCodeBlock.--browse-focused {
    border: tall $success 40%;
    background: $success 8%;
}

UserMessagePanel.--browse-focused {
    border: tall $warning 40%;
    background: $warning 8%;
}
```

Color semantics:
- `$accent` — tool blocks (blue/teal, existing accent color)
- `$success` — code blocks (green)
- `$warning` — turn starts (amber)

The existing `.focused` class on `ToolHeader` (used by Tab/Shift+Tab) is unchanged.

---

## 8. Status Bar Integration

### 8.1 Current behavior

`StatusBar.render()` in `widgets.py` shows `BROWSE ▸{idx+1}/{total}` based on `browse_mode`, `browse_index`, and `_browse_total` reactives. This is the Tab/Shift+Tab path display.

### 8.2 New `_browse_hint` reactive

Add `_browse_hint: reactive[str] = reactive("")` to `HermesApp`. StatusBar reads it: when non-empty, append it after the existing `BROWSE ▸N/M` prefix. When empty, StatusBar shows the default hint text unchanged.

```
BROWSE ▸3/7 · Code 2/3 · Turn 4  ·  [ ] any  { } code  Alt+↑↓ turn
```

### 8.3 `_update_browse_status(anchor)`

```python
def _update_browse_status(self, anchor: BrowseAnchor) -> None:
    anchors = self._browse_anchors
    # Position within type
    typed = [a for a in anchors if a.anchor_type == anchor.anchor_type]
    pos = next((i + 1 for i, a in enumerate(typed) if a is anchor), 1)
    total = len(typed)
    label = anchor.label
    # Turn ID always shown for context
    self._browse_hint = f"{label} {pos}/{total} · Turn {anchor.turn_id}"
```

### 8.4 StatusBar update

In `StatusBar.render()` (`widgets.py`), read `self.app._browse_hint` (type-ignore or pass via reactive watcher is acceptable). When `_browse_hint` is non-empty, include it between the position indicator and the key hint text.

On browse mode exit (`watch_browse_mode(False)`), reset `self._browse_hint = ""`.

---

## 9. Diff Block Handling

`inject_diff()` (`tool_blocks.py`, line 950, signature: `(self, diff_lines: list[str], header_stats: ToolHeaderStats | None) -> None`) adds diff content to the existing `StreamingToolBlock` body. The `ToolHeader` is inherited — `inject_diff` does not create a new one.

To distinguish diff ToolHeaders in the anchor list label:

```python
# In StreamingToolBlock.inject_diff(), add after existing logic:
self._header.add_class("--diff-header")
```

`_rebuild_browse_anchors` checks `widget.has_class("--diff-header")` on ToolHeaders and prefixes label with `"Diff · "`.

---

## 10. Walk-Children Order Guarantee

`OutputPanel.walk_children(with_self=False)` returns widgets in mount order (depth-first). Since `UserMessagePanel` mounts before each `MessagePanel`, and `StreamingCodeBlock` / `ToolHeader` mount inside `MessagePanel` in response order, the resulting `_browse_anchors` list is correctly document-ordered. No sort required.

`ThinkingWidget`, `LiveLineWidget`, `TitledRule`, `CopyableBlock`, `ReasoningPanel`, `ToolBodyContainer` are all safely skipped (no isinstance match).

---

## 11. Edge Cases

| Edge case | Handling |
|---|---|
| No anchors of requested filter type | Return early — no movement, no crash |
| All anchors empty (zero total) | `_jump_anchor` returns early; browse entry allowed (§5.1 guard change) |
| Agent still running | `_rebuild_browse_anchors` skips `_state == "STREAMING"` code blocks; called again on `watch_agent_running(False)` |
| Single anchor | `[`/`]` wraps to `candidates[0]` = same widget; effectively stays in place |
| Turn 0 (before first user message) | `turn_id = 0` at start; first `UserMessagePanel` sets `turn_id = 1` |
| `_browse_cursor` out of range after rebuild | Clamped at end of `_rebuild_browse_anchors` to `min(cursor, len-1)` |
| Widget unmounted between rebuild and focus | `_focus_anchor` checks `is_mounted`; rebuilds + retries once on **first** same-type anchor found (lowest index) |
| `Alt+Up` / `Alt+Down` intercepted by terminal | Fallback keys (`t`/`T` for turn navigation) to be decided at impl time and tested |

---

## 12. Non-Goals

- **Redesign Tab/Shift+Tab** — existing ToolHeader cycling is unchanged.
- **Persistent bookmarks** — no saved-position API; anchors rebuild on each browse entry.
- **Navigation outside browse mode** — `[`/`]`/`{`/`}` keys only active while `browse_mode=True`.
- **ReasoningPanel navigation** — excluded; content is collapsible but not primary navigation target.
- **LiveLineWidget / streaming blocks** — excluded while streaming; included only after turn completes.
- **Keyboard accessibility / ARIA** — out of scope; this is terminal TUI, not browser DOM.

---

## 13. Design Decisions

| Decision | Chosen | Rejected | Reason |
|---|---|---|---|
| Separate cursor for `[`/`]` vs Tab | `_browse_cursor` (plain int) + `browse_index` (reactive) | Single shared cursor | Tab path needs reactive for StatusBar `▸N/M`; `[`/`]` path needs unified list — merging them would break existing reactives |
| Rebuild strategy | On demand (browse entry + agent stop) | Reactive DOM observer | Textual has no DOM mutation events; polling on every key is O(n) DOM traversal |
| Status hint mechanism | `_browse_hint: reactive[str]` on app | StatusBar reads cursor directly | Reactive triggers proper re-render; direct read in `render()` works but bypasses Textual's update cycle |
| Streaming exclusion | `_state != "STREAMING"` | Include streaming, mark `(live)` | Partial content gives misleading navigation; stable label requires completed language detection |
| Diff label prefix | `--diff-header` CSS class + label prefix | New ToolHeader subclass | Class-based is minimal change; subclassing STB header adds complexity across ToolBlock hierarchy |
| Browse entry guard | Remove ToolHeader requirement | Keep guard | User should reach turn-start anchors even in pure-text conversations with no tool calls |

---

## 14. Implementation Plan

**Step 0 — Add `_browse_hint` reactive to app**
- Add `_browse_hint: reactive[str] = reactive("")` to `HermesApp` class body
- Clear in `watch_browse_mode(False)`: `self._browse_hint = ""`

**Step 1 — Define `BrowseAnchorType` and `BrowseAnchor`**
- Add `BrowseAnchorType` enum and `BrowseAnchor` dataclass near top of `app.py` (before `HermesApp`)
- Add `_browse_anchors: list[BrowseAnchor] = []` and `_browse_cursor: int = 0` to `HermesApp`

**Step 2 — Implement `_rebuild_browse_anchors`**
- Add method per §4.3 pseudocode
- Wire into `watch_browse_mode(True)` (reset cursor to 0 first) and `watch_agent_running(False)`

**Step 3 — Implement `_clear_browse_highlight`, `_update_browse_status`, `_focus_anchor`**
- Add all three methods per §6.2 / §6.3 / §8.3 pseudocode

**Step 4 — Implement `_jump_anchor`**
- Add per §6.1 pseudocode

**Step 5 — Wire new key bindings**
- In `on_key` browse block: add `[`/`]`/`{`/`}`/`Alt+Up`/`Alt+Down` as explicit branches before printable catch-all
- Simplify browse entry guard per §5.1

**Step 6 — `inject_diff` diff-header class**
- In `tool_blocks.py` `inject_diff()`: add `self._header.add_class("--diff-header")`

**Step 7 — StatusBar `_browse_hint` integration**
- In `widgets.py` `StatusBar.render()`: read `self.app._browse_hint`; when non-empty, append after position indicator

**Step 8 — CSS**
- Add `.--browse-focused` variants to `hermes.tcss`

**Step 9 — Tests**
- Add `tests/tui/test_browse_nav_markers.py` with 24 tests per §18

---

## 15. Backward Compatibility

- **`browse_mode=False` (default):** No behavioral change. All new code paths gated on `browse_mode=True` or `watch_browse_mode`.
- **Existing Tab/Shift+Tab behavior:** Unchanged — uses `browse_index` and `list(self.query(ToolHeader))`. New code does not touch this path.
- **`_browse_hint` default:** `reactive("")` — StatusBar treats empty string as "no hint", so existing hint text renders unchanged when `[`/`]` haven't been used.
- **Entry guard relaxation:** Previously required ≥1 ToolHeader; now allows entry with zero. Users in text-only conversations can now browse turn starts. No regression for tool-heavy sessions.
- **`--diff-header` CSS class on inject_diff:** Purely additive. No existing CSS rule targets `--diff-header`.

---

## 16. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| `Alt+Up`/`Alt+Down` swallowed by terminal / OS | Medium | Medium | Fallback `t`/`T` keys; document in §11 open questions; xfail test #16 in CI |
| `walk_children` order changes across Textual versions | Low | High | `§10` documents the invariant; pin Textual version; integration test #6 catches regression |
| `_browse_cursor` stale after unmount race | Low | Low | `_focus_anchor` `is_mounted` check + rebuild-and-retry guards this path; test #21 covers it |
| Browse entry with 0 anchors confuses user (blank mode) | Medium | Low | StatusBar shows `BROWSE ▸0/0` — visually indicates nothing navigable; exit via Escape unchanged |
| `_browse_hint` reactive triggering excessive repaints | Low | Low | Hint only updated on `_focus_anchor` call (user keypress) — not on timer or streaming events |

---

## 17. Files Changed

| File | Change |
|---|---|
| `hermes_cli/tui/app.py` | `BrowseAnchorType`, `BrowseAnchor`, `_browse_anchors`, `_browse_cursor`, `_browse_hint` reactive, `_rebuild_browse_anchors`, `_jump_anchor`, `_focus_anchor`, `_clear_browse_highlight`, `_update_browse_status`; browse entry guard simplified; new key handlers in `on_key` browse block before printable catch-all; `watch_browse_mode` calls rebuild + resets hint; `watch_agent_running(False)` calls rebuild |
| `hermes_cli/tui/tool_blocks.py` | `inject_diff()`: add `self._header.add_class("--diff-header")` |
| `hermes_cli/tui/widgets.py` | `StatusBar.render()`: read `self.app._browse_hint`; append when non-empty |
| `hermes_cli/tui/hermes.tcss` | `.--browse-focused` variants for 3 anchor types |
| `tests/tui/test_browse_nav_markers.py` | New test file (see §18) |

---

## 18. Tests (24 targeted)

### Anchor Registry (8)

1. `test_rebuild_anchors_empty` — no widgets → empty list, cursor clamped to 0
2. `test_rebuild_anchors_turn_start` — UserMessagePanel → 1 TURN_START anchor, turn_id=1
3. `test_rebuild_anchors_code_block_complete` — `_state == "COMPLETE"` SCB included
4. `test_rebuild_anchors_code_block_streaming` — `_state == "STREAMING"` SCB excluded
5. `test_rebuild_anchors_tool_header` — ToolHeader → 1 TOOL_BLOCK anchor, label = `_label`
6. `test_rebuild_anchors_document_order` — TURN_START before CODE_BLOCK before TOOL_BLOCK
7. `test_rebuild_anchors_diff_header_label` — `--diff-header` class → label prefixed "Diff ·"
8. `test_rebuild_anchors_cursor_clamp` — cursor=99 after rebuild with 3 anchors → clamped to 2

### Jump Navigation (8)

9. `test_jump_anchor_forward_any` — `]` advances `_browse_cursor` and calls `_focus_anchor`
10. `test_jump_anchor_backward_any` — `[` retreats `_browse_cursor`
11. `test_jump_anchor_forward_wrap` — `]` at last anchor wraps to first (index 0)
12. `test_jump_anchor_backward_wrap` — `[` at first anchor wraps to last
13. `test_jump_code_block_filtered` — `}` skips TURN_START and TOOL_BLOCK anchors
14. `test_jump_code_block_no_blocks` — `}` with no CODE_BLOCK anchors → no crash, no move
15. `test_jump_turn_start_forward` — `Alt+Down` skips CODE_BLOCK and TOOL_BLOCK, lands on TURN_START
16. `test_jump_turn_start_backward` — `Alt+Up` lands on previous TURN_START

### Focus & CSS (4)

17. `test_focus_anchor_adds_class` — `_focus_anchor` adds `--browse-focused` to widget
18. `test_focus_anchor_clears_previous` — second jump removes `--browse-focused` from prior widget
19. `test_focus_anchor_scroll_called` — `scroll_to_widget` invoked with `center=True`
20. `test_clear_browse_highlight_removes_all` — all `--browse-focused` widgets cleaned

### Edge Cases (4)

21. `test_focus_anchor_unmounted_widget` — unmounted widget → rebuild + retry on next same-type anchor; no crash
22. `test_tab_path_unchanged` — Tab still cycles only ToolHeaders via `browse_index` (regression guard)
23. `test_browse_entry_no_anchors_allowed` — browse mode enters even with zero ToolHeaders (new guard)
24. `test_rebuild_called_on_agent_stop` — `watch_agent_running(False)` triggers `_rebuild_browse_anchors`

---

## 19. Open Questions

1. **`Alt+Up/Down` terminal compatibility** — May be intercepted. Fallback `t`/`T` keys TBD at impl time. Test #16 should be marked xfail if terminal escape sequence can't be simulated in headless test.
2. **`_browse_hint` in StatusBar** — Direct `self.app._browse_hint` read in `StatusBar.render()` is simplest; a watcher-based approach is acceptable if the direct read causes lint errors.
