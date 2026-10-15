# Spec: Prose Output Visual Polish

**Status:** IMPLEMENTED  
**Date:** 2026-05-19  
**Issues:** M-ARG-TRUNC-1, L-SCROLL-1  
**Source audit:** `tui_audit_report_2026_05_19_screenshot.md`

---

## Scope

Two cosmetic/UX issues in prose and tool block body rendering. No state-machine changes. No concept doc changes.

Split criteria check: both issues are independent and cosmetic. Estimated tests ≤ 6 total, so one spec is fine.

**Note:** L-PROSE-RAIL-1 dropped. Audit premise is incorrect: `CopyableBlock` has no `border-left` CSS in either `renderers.py:DEFAULT_CSS` or `hermes.tcss`. No prose block rail exists, so there is nothing to recolor.

---

## M-ARG-TRUNC-1 — browser_console body lacks continuation marker

### Problem

`BrowserConsoleRenderer.build()` (`body_renderers/browser_console.py:50`) returns a `rich.console.Group` that may contain many message rows. The base `build_widget()` (`base.py:226`) wraps the output in a `CopyableRichLog`. When content is taller than the block's visible area, the viewer sees a hard cut with no indicator that more rows exist.

`_fmt_arg_preview()` in `tool_panel/_completion.py:22` handles single-line header previews with `…` at 120 chars. The multi-line body rendering path has no equivalent.

### Fix

In `BrowserConsoleRenderer.build()`, add a `_MSG_VISIBLE_CAP = 8` constant. Apply the cap to the `messages` list only — before the `js_errors` section is appended. The `js_errors` section has a separator + badge + error items and must not be sliced mid-structure.

```python
# body_renderers/browser_console.py

_MSG_VISIBLE_CAP = 8   # module-level constant

# Inside build(), after building `group` from messages but BEFORE the js_errors section:
hidden_msg_count = 0
if len(messages) > _MSG_VISIBLE_CAP:
    hidden_msg_count = len(messages) - _MSG_VISIBLE_CAP
    messages = messages[:_MSG_VISIBLE_CAP]   # slice the source list, not group

# ... existing loop over messages builds group from the sliced list ...

# After the messages loop, before js_errors section:
if hidden_msg_count:
    from rich.text import Text as _Text
    group.append(_Text(f"  ↓ +{hidden_msg_count} more messages", style="dim"))

# ... js_errors section appended after (unchanged) ...
```

This keeps the `js_errors` section intact and places the hint between the messages section and the errors section.

**Architecture note:** `build()` returns Rich renderables, not Textual widgets. The base `build_widget()` writes them into a `CopyableRichLog`. Continuation hints must be Rich objects appended to the group, not `Static` DOM widgets.

**Test gotcha:** `build()` calls `self.colors` which safely falls back to `SkinColors._fallback()` when `self._app is None`. No Textual app is needed for unit tests.

### Test

**`tests/tui/test_prose_output_polish.py`**

```
test_regression_m_arg_trunc_1_continuation_hint_shown
  - Build a mock ToolPayload with output_raw = JSON of 20 console_messages
  - Construct BrowserConsoleRenderer(payload, cls_result) with app=None
  - Call build() directly
  - Cast result to Group; collect text from renderables
  - Assert one renderable contains "↓ +12 more messages"
  - Assert exactly _MSG_VISIBLE_CAP=8 message lines precede the hint

test_regression_m_arg_trunc_1_short_expression_no_hint
  - Same setup but 4 console_messages (≤ _MSG_VISIBLE_CAP)
  - Assert no renderable contains "more messages"
```

---

## L-SCROLL-1 — `↓ 1 new` scroll badge text alignment

### Problem

`OutputPanelScrollBadge` (`widgets/output_panel.py:761`) renders at the bottom of the output panel. The badge is a full-width `dock: bottom` widget but its text is left-aligned, so the scroll indicator `↓ N new` appears at the far left. Most apps place scroll-position indicators at the bottom-right of a panel.

### Fix

Add `text-align: right` to the `OutputPanelScrollBadge` TCSS rule. In Textual 8.x, `text-align: right` right-aligns text content within the widget's bounds without changing its layout:

```css
/* hermes.tcss — update existing OutputPanelScrollBadge rule */
OutputPanelScrollBadge {
    dock: bottom;
    text-align: right;           /* ← move text to right side */
    background: $surface;
    color: $text-muted;
    padding: 0 1;
    height: 1;
    display: none;
}
```

No Python changes. The badge still occupies the full bottom strip; only the text position changes.

### Test

```
test_regression_l_scroll_1_badge_text_right_aligned
  - Check hermes.tcss for the OutputPanelScrollBadge rule
  - Assert it contains "text-align: right"
  (Source-text check; no Textual app needed)
```

---

## Implementation order

1. L-SCROLL-1 first — single TCSS line, zero risk.
2. M-ARG-TRUNC-1 second — `build()` change + 2 pure-Python tests (no Textual app).

---

## Tests file

`tests/tui/test_prose_output_polish.py` — 3 tests total (2 M-ARG-TRUNC-1 + 1 L-SCROLL-1).

Run gate: `pytest tests/tui/test_prose_output_polish.py`
