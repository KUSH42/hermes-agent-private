# OmissionBar Polish + ChildPanel Keybind Alignment Spec

**Issues addressed:** D-1, E-1, E-2 from 2026-04-23-tool-block-ux-audit.md  
**Priority:** P1 (E-1) and P2 (D-1, E-2)  
**Status:** IMPLEMENTED

---

## Summary

Three UX polish changes. E-1 renames an ambiguous button and makes its
disabled state informative. E-2 makes the OmissionBar bottom widget visible
at 80% of the cap threshold so the user is forewarned before truncation
(both bars are already pre-mounted with `display=False` — no DOM change needed).
D-1 aligns ChildPanel's `space` keybind with top-level ToolPanel.

---

## E-1 — OmissionBar: rename `[hide]` → `[reset]`; never fully disabled

**File:** `hermes_cli/tui/tool_blocks/_shared.py:546–554, 643–650, 685–688`

**Problem:** The `[hide]` button label suggests "hide this bar" but actually
resets the visible window to the default view. When the view is already at
default (`at_default==True`), the button is disabled — so the very first
time a user sees the OmissionBar they see a disabled `[hide]` with no
explanation.

### Fix A — Rename button label

In `compose()` (line 549):
```python
# before:
yield Button(_T("[hide]"), classes="--ob-cap")

# after:
yield Button(self._reset_label(), classes="--ob-cap")
```

**Note:** Use the existing `_reset_label()` static method (already used for
the advanced `--ob-cap-adv` button at line 553). This returns a mode-aware
label: `"[reset]"` in ascii mode, `" reset"` in nerdfont mode, `"🔄 reset"`
in emoji mode. Do **not** use `_T("[reset]")` — that would hard-code the
ascii label and break nerdfont/emoji icon modes.

### Fix B — Dim-not-disabled at default state

Remove `at_default` disable for the `--ob-cap` button. Instead, toggle
a `--at-default` CSS class and show a tooltip:

```python
# In set_counts(), bottom position block (around line 649):

# before:
self.query_one(".--ob-cap", Button).disabled = at_default

# after:
reset_btn = self.query_one(".--ob-cap", Button)
reset_btn.disabled = False  # never fully disabled
if at_default:
    reset_btn.add_class("--at-default")
else:
    reset_btn.remove_class("--at-default")
```

**CSS in `hermes.tcss`:**
```css
OmissionBar Button.--at-default {
    color: $text-muted 50%;
}
```

**Tooltip:** The `OmissionBar` already inherits `TooltipMixin` and declares
`_tooltip_text = "Scroll output window"` as a class attribute (line 496).
`TooltipMixin._show_tooltip` reads `self._tooltip_text` at hover time, so
setting an instance attribute in `set_counts()` will override the class
attribute correctly:

```python
if at_default:
    self._tooltip_text = "Already at default view"
else:
    self._tooltip_text = "Scroll output window"
```

### Fix C — Advanced `[↑]` button stays enabled at default

The advanced `[↑]` button also gets `disabled = at_default` (line 652).
This is correct behavior (can't scroll up when already at top of default
window), so leave it as-is. Only the `--ob-cap` reset button changes.

---

## E-2 — Show OmissionBar bottom at 80% threshold (warn before cap)

**File:** `hermes_cli/tui/tool_blocks/_streaming.py:555–603`

**Problem:** Both the top and bottom OmissionBars are already pre-mounted in
`StreamingToolBlock.on_mount` (lines 176–190) with `display = False`. The
bottom bar becomes visible inside `_refresh_omission_bars()` only when
`visible_end < total or cap_msg`, i.e. exactly at the truncation threshold
(line 200). For a streaming tool crossing 200 lines, the bar becomes visible
only after the cap is hit — giving the user no forewarning.

No insertion jump occurs (the widget is already in the DOM), but the
`display` change at line 200 is still surprising. Adding an 80% warn
threshold makes the bar fade in naturally at line 160, before truncation.

### Fix — 80% warn threshold in `_refresh_omission_bars`

**Step 1:** Add `_OB_WARN_THRESHOLD` constant to `hermes_cli/tui/tool_blocks/_shared.py`
(next to `_VISIBLE_CAP`):

```python
_OB_WARN_THRESHOLD = int(_VISIBLE_CAP * 0.8)  # 160 when cap=200
```

Export it from `_shared.py` and import it in `_streaming.py` alongside
`_VISIBLE_CAP`.

**Step 2:** In `_refresh_omission_bars()` in `_streaming.py` (around line 593),
replace the existing bottom-bar show condition:

```python
# before (line 593):
show_bottom = (visible_end < total) or bool(cap_msg)

# after:
warn_threshold = int(visible_cap * 0.8)  # use per-block cap, not constant
show_bottom = (total >= warn_threshold) or (visible_end < total) or bool(cap_msg)
```

**Note:** Use `>=` (not `>`) so the bar appears at exactly the threshold line
(e.g. line 160 with `visible_cap=200`). Use `visible_cap` (the per-block
runtime value already available in `_refresh_omission_bars`) rather than the
module-level `_OB_WARN_THRESHOLD` constant, so custom cap overrides are
respected. The constant can still be exported from `_shared.py` for tests.

This means: the bar becomes visible at line 160 (80% of 200-line cap),
before the user hits the cap at line 200. The top OmissionBar remains
unchanged: it shows when `visible_start > 0` (already correct).

**`display` property:** `.display` is a valid settable property on Textual 8.2.3
`Widget` objects, confirmed by existing usage at lines 581 and 595.

**No DOM change needed:** Both bars are already pre-mounted in `on_mount`.
This fix only changes the visibility threshold logic in `_refresh_omission_bars`.

---

## D-1 — ChildPanel `space` keybind: align with top-level ToolPanel

**File:** `hermes_cli/tui/child_panel.py:15–19`

**Problem:** `ChildPanel.BINDINGS` adds `space → toggle_compact`. Top-level
`ToolPanel` removed `space` (comment at `tool_panel.py:456`:
`# space removed (C2): inherits container page-down default`). A user who
learned keyboard navigation on top-level panels enters a sub-agent and
`space` now toggles compact mode instead of page-down.

**Decision:** Remove `space` from `ChildPanel.BINDINGS`. Bind compact-toggle
to `alt+c` (mnemonic: compact child).

**Why `alt+c`?** `ctrl+m` sends `\r` (Enter) in xterm/alacritty/kitty and
must not be used. A codebase-wide grep of all `BINDINGS` confirms `alt+c` is
not used anywhere in the TUI. `alt+c` is unlikely to conflict with any
standard terminal or app shortcut.

```python
# child_panel.py:
class ChildPanel(ToolPanel):
    BINDINGS = [
        *ToolPanel.BINDINGS,
        # D-1: space removed (diverged from top-level); alt+c = compact child
        Binding("alt+c", "toggle_compact",  show=False, priority=True),
        Binding("enter", "toggle_collapse", show=False, priority=True),
    ]
```

**F1 help entry:** add `"alt+c: compact child"` to the keybindings section
of `HelpOverlay` or `KeymapOverlay`. This divergence from top-level should
be documented rather than hidden.

---

## Tests

**File:** `tests/tui/test_omissionbar_childpanel_polish.py` (new)

| ID | Test | Assertion |
|----|------|-----------|
| OP-E1-01 | Bottom OmissionBar `--ob-cap` button label matches `_reset_label()` | `str(btn.label) == OmissionBar._reset_label()` and `"hide" not in str(btn.label)` |
| OP-E1-02 | `at_default=True`: reset button enabled (not disabled) | `btn.disabled == False` |
| OP-E1-03 | `at_default=True`: reset button has `--at-default` CSS class | `btn.has_class("--at-default")` |
| OP-E1-04 | `at_default=False`: reset button lacks `--at-default` class | class absent |
| OP-E1-05 | `at_default=True`: tooltip text is "Already at default view" | `bar._tooltip_text == "Already at default view"` |
| OP-E1-06 | `at_default=False`: tooltip text is "Scroll output window" | default text |
| OP-E2-01 | Bottom OmissionBar pre-mounted with `display=False` at line 0 | widget in DOM; `_omission_bar_bottom_mounted==True`; `display==False` |
| OP-E2-02 | At 80% of cap (160 lines): `_refresh_omission_bars` sets `show_bottom=True` | set `_all_plain` to 160 entries, `_visible_start=0`, `_visible_count=160`; call `_refresh_omission_bars()`; assert `_omission_bar_bottom.display==True` |
| OP-E2-03 | At 79% (159 lines, no cap_msg, no truncation): `show_bottom=False` | set `_all_plain` to 159 entries, `_visible_start=0`, `_visible_count=159`; call `_refresh_omission_bars()`; assert `display==False` |
| OP-E2-04 | At 100% (200 lines): bar visible (already transitioned at 80%) | `display==True` |
| OP-E2-05 | `cap_msg` present at any count: bar visible | `display==True` when cap_msg set |
| OP-D1-01 | `"space"` not in `ChildPanel.BINDINGS` keys | key absent |
| OP-D1-02 | `"alt+c"` (or chosen key) in `ChildPanel.BINDINGS` | key present |
| OP-D1-03 | `action_toggle_compact` accessible via new binding | action callable |
| OP-D1-04 | Top-level `ToolPanel`: `space` absent from BINDINGS | regression guard |

**Total: 15 tests.**

---

## Implementation order

1. Rename `[hide]` → `self._reset_label()` in `OmissionBar.compose()` (E-1A) — 1 line
2. Remove `disabled = at_default` for `--ob-cap`; add `--at-default` class + `_tooltip_text` update in `set_counts()` (E-1B) — ~8 lines
3. `OmissionBar Button.--at-default` CSS rule in `hermes.tcss` (E-1)
4. Add `_OB_WARN_THRESHOLD` constant in `_shared.py` next to `_VISIBLE_CAP`; export it (E-2) — 1 line
5. Update `_refresh_omission_bars()` in `_streaming.py`: replace `show_bottom` condition with 80% warn threshold using `visible_cap` (E-2) — ~3 lines
6. Remove `space` from `ChildPanel.BINDINGS`; add `alt+c` (D-1) — 2 lines
7. Tests

**Note:** No DOM change is required for E-2 — both OmissionBars are already
pre-mounted in `StreamingToolBlock.on_mount` with `display=False`.
