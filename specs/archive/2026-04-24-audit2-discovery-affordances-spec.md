# Audit 2 Discovery & Affordances Spec

**Status:** IMPLEMENTED

**Date:** 2026-04-24  
**Branch base:** feat/textual-migration  
**Source audit:** 2026-04-24-tui-audit-2-tool-call-surface.md  
**Issues:** B1, B5, B9  
**Estimated tests:** 35

These address the DISCOVERY-DEBT theme: action affordances are hidden until the user expands a tool block, action row is visually interactive but keyboard-only, and 30+ bindings have no on-screen discovery path.

---

## B1 — Collapsed+focused action strip

**Goal:** When a ToolPanel is collapsed AND focused, show a 1-line strip below the header with the 3–5 most useful actions for that panel. Strip disappears when unfocused.

### Implementation

**New widget:** `_CollapsedActionStrip(Static)` in `tool_panel.py`.

```python
class _CollapsedActionStrip(Static):
    DEFAULT_CSS = """
    _CollapsedActionStrip {
        display: none;
        height: 1;
        color: $text-muted 70%;
        padding: 0 2;
    }
    _CollapsedActionStrip.--visible { display: block; }
    """
```

**`ToolPanel.__init__` addition:**
```python
self._collapsed_strip: _CollapsedActionStrip | None = None
```
(Declare alongside `self._accent`, `self._body_pane`, etc. at the bottom of the existing `__init__` attr block.)

**Compose change in `ToolPanel.compose()`:** assign and yield `_CollapsedActionStrip` after `_accent` and before `_body_pane`. It must appear in DOM always so show/hide is a class toggle:
```python
self._collapsed_strip = _CollapsedActionStrip()
yield self._accent
yield self._collapsed_strip
yield self._body_pane
...
```

**`_COLLAPSED_ACTIONS` map** — per-category set of (hotkey, label) pairs to show in strip:

```python
_COLLAPSED_ACTIONS: dict[ToolCategory, list[tuple[str, str]]] = {
    ToolCategory.SHELL:  [("r", "retry"), ("e", "err"), ("y", "copy"), ("?", "keys")],
    ToolCategory.FILE:   [("o", "open"), ("y", "copy"), ("c", "diff"), ("?", "keys")],
    ToolCategory.SEARCH: [("y", "copy"), ("o", "open"), ("?", "keys")],
    ToolCategory.WEB:    [("o", "open"), ("y", "copy"), ("?", "keys")],
    ToolCategory.CODE:   [("y", "copy"), ("r", "retry"), ("?", "keys")],
    ToolCategory.AGENT:  [("?", "keys")],
    ToolCategory.MCP:    [("y", "copy"), ("?", "keys")],
}
```

**`_refresh_collapsed_strip()` method on `ToolPanel`:**
```python
def _refresh_collapsed_strip(self) -> None:
    strip = getattr(self, "_collapsed_strip", None)
    if strip is None:
        return
    focused = self.has_focus
    if not focused or not self.collapsed:
        strip.remove_class("--visible")
        return
    # Check if result is complete (no strip during streaming)
    if self._result_summary_v4 is None:
        strip.remove_class("--visible")
        return
    actions = _COLLAPSED_ACTIONS.get(self._category, [("?", "keys")])
    # Filter to only actions that apply (retry only on error, err only with stderr)
    filtered = []
    for hotkey, label in actions:
        if hotkey == "r" and not getattr(self._result_summary_v4, "is_error", False):
            continue
        if hotkey == "e" and not getattr(self._result_summary_v4, "stderr_tail", ""):
            continue
        filtered.append((hotkey, label))
    if not filtered:
        strip.remove_class("--visible")
        return
    from rich.text import Text
    t = Text()
    for hotkey, label in filtered:
        t.append(f"[{hotkey}]", style="dim bold")
        t.append(f" {label}  ", style="dim")
    strip.update(t)
    strip.add_class("--visible")
```

**Wire to focus events:**
```python
def on_focus(self, event) -> None:
    self._refresh_collapsed_strip()
    # existing _has_affordances guard (already present)
    ...

def on_blur(self, event) -> None:
    strip = getattr(self, "_collapsed_strip", None)
    if strip is not None:
        strip.remove_class("--visible")
```

**Wire to collapse watcher** — call `_refresh_collapsed_strip()` at end of `watch_collapsed`.

**Deterministic guard:** Under `HERMES_DETERMINISTIC=1`, collapsed strip is suppressed (return early in `_refresh_collapsed_strip` if env var set). This simplifies tests.

### Tests (12) — `tests/tui/test_collapsed_action_strip.py`

- `test_strip_hidden_when_unfocused_collapsed` — collapsed panel without focus → strip has no `--visible`
- `test_strip_visible_when_focused_collapsed` — focus + collapsed + result set → strip `--visible`
- `test_strip_hidden_when_focused_expanded` — focused but not collapsed → no strip
- `test_strip_hidden_during_streaming` — `_result_summary_v4 is None` → no strip
- `test_strip_retry_only_on_error` — category=SHELL, `is_error=False` → "r" not in strip text
- `test_strip_retry_shown_on_error` — category=SHELL, `is_error=True` → "r" in strip text
- `test_strip_err_only_with_stderr` — `stderr_tail=""` → "e" not in strip
- `test_strip_err_shown_with_stderr` — `stderr_tail="something"` → "e" in strip
- `test_strip_keys_always_present` — "?" always in strip for shell category
- `test_strip_updates_on_collapse` — expand then re-collapse while focused → strip re-renders
- `test_strip_clears_on_blur` — blur after focused+collapsed → strip hidden
- `test_strip_no_duplicate_in_footer_pane` — FooterPane and strip don't both show same info (footer hidden when collapsed)

---

## B5 — FooterPane action row: real Buttons

**Goal:** Convert the plain-text action row (`[r] retry  [e] copy err`) to real `Button` widgets in a `Horizontal` container. Mouse-click works. Style consistent with artifact chips (which already use Buttons).

### Current state

`_render_footer()` around line 299–305 builds a `Rich Text` string with `parts.append(f"[{action.hotkey}]", style="dim bold")` etc. and assigns to `self._content.update(parts)`.

### New design

**Replace** the action-row portion of `_content` with a dedicated `_action_row: Horizontal` widget mounted in `compose()`, parallel to `_artifact_row`.

**`FooterPane` has no `__init__`, so declare `_action_row` directly in `compose()` (consistent with the existing pattern for `_artifact_row`, `_content`, etc.):**

```python
# In FooterPane.compose() — add after _artifact_row:
self._action_row = Horizontal(classes="action-row")
yield self._action_row
```

Add CSS to `FooterPane.DEFAULT_CSS`:
```css
FooterPane > .action-row {
    height: 1;
    layout: horizontal;
    display: none;
}
FooterPane.has-actions > .action-row { display: block; }
FooterPane > .action-row > .--action-chip {
    height: 1;
    border: none;
    background: transparent;
    min-width: 0;
    color: $text-muted 80%;
    padding: 0 1;
}
FooterPane > .action-row > .--action-chip:hover {
    color: $accent;
    background: $accent 10%;
}
```

**`_rebuild_action_buttons(summary, actions_to_render)`** — replaces the inline `parts.append` loop:
```python
def _rebuild_action_buttons(self, summary, actions_to_render) -> None:
    from textual.widgets import Button
    from rich.text import Text
    try:
        for btn in list(self._action_row.query(".--action-chip")):
            btn.remove()
    except Exception:
        pass
    if not actions_to_render:
        self.remove_class("has-actions")
        return
    for action in actions_to_render:
        if action.kind not in _IMPLEMENTED_ACTIONS:
            continue
        label = Text(f"[{action.hotkey}] {action.label}", no_wrap=True)
        btn = Button(label, classes="--action-chip", name=action.kind)
        self._action_row.mount(btn)
    self.add_class("has-actions")
```

**Extend the existing `on_button_pressed` in `FooterPane`** (do NOT define a new method — one already exists handling artifact chips at lines 393–419). Add the `--action-chip` block at the TOP of the existing method, before the `--artifact-overflow` check:

```python
def on_button_pressed(self, event: Button.Pressed) -> None:
    """B3: artifact overflow; D2: artifact chip click; D4: collapse; B5: action chip."""
    # B5: action chip buttons
    if "--action-chip" in event.button.classes:
        kind = event.button.name
        panel = self.parent
        if isinstance(panel, ToolPanel):
            _CHIP_ACTION_MAP = {
                "retry":     panel.action_retry,
                "copy_err":  panel.action_copy_err,
                "open_first": panel.action_open_primary,
                "copy_body": panel.action_copy_result,
            }
            handler = _CHIP_ACTION_MAP.get(kind)
            if handler is not None:
                try:
                    handler()
                except Exception:
                    pass
        event.stop()
        return
    # ... existing artifact-overflow / artifact-collapse / artifact-chip handling below ...
```

**Call site:** In `_render_footer`, replace the `parts.append(f"[{action.hotkey}]", ...)` action-row block with a call to `self._rebuild_action_buttons(summary, filtered_actions)`. `_render_footer` is already called from `update_summary_v4` and `_rebuild_chips` — no additional wiring needed. The `_content` Static now carries only non-action content (exit chip, duration, linecount).

**`test_copy_err_button_click_calls_action`** and **`test_copy_button_click_calls_action`** must use the correct kind names:
- Copy result: `name="copy_body"` (maps to `action_copy_result`)
- Open: `name="open_first"` (maps to `action_open_primary`)

**Tests (11)** — `tests/tui/test_footer_action_buttons.py`:
- `test_action_buttons_mounted_on_update` — after `update_summary_v4` with retry action, `_action_row` has a `Button` child
- `test_action_button_label_format` — button label contains "[r] retry"
- `test_retry_button_click_calls_action` — clicking button with `name="retry"` calls `panel.action_retry()`
- `test_copy_err_button_click_calls_action` — clicking `name="copy_err"` calls `panel.action_copy_err()`
- `test_open_button_click_calls_action` — clicking `name="open_first"` calls `panel.action_open_primary()`
- `test_copy_button_click_calls_action` — clicking `name="copy_body"` calls `panel.action_copy_result()`
- `test_no_action_buttons_when_streaming` — `_is_streaming=True` → no action buttons
- `test_action_row_hidden_when_empty` — no actions → `has-actions` class absent
- `test_action_row_shown_when_has_actions` — actions present → `has-actions` class present
- `test_action_buttons_rebuilt_on_summary_update` — second `update_summary_v4` removes old buttons, mounts new ones
- `test_action_button_style_matches_artifact_chip` — both `.--action-chip` and `.--artifact-chip` have `border: none; background: transparent`

---

## B9 — Action discovery: `[?]` focus-hint pill on first focus

**Goal:** When a ToolPanel gains focus for the first time in a session, flash a hint-bar message: `[?] or F1 → tool keys`. The hint fires once per panel (tracked with a `_discovery_shown` flag), disappears after 3 s, and is suppressed in accessibility mode.

This is lighter-weight than a full command-palette integration. It anchors discovery on `[?]` (which maps to `action_show_help`, the existing binding that shows `ToolPanelHelpOverlay`).

### Implementation

**Flag on `ToolPanel`:**
```python
self._discovery_shown: bool = False
```

**`_maybe_show_discovery_hint()` method:**
```python
def _maybe_show_discovery_hint(self) -> None:
    from hermes_cli.tui.constants import accessibility_mode
    if _DISCOVERY_GLOBAL_SHOWN or self._discovery_shown or accessibility_mode():
        return
    if self._result_summary_v4 is None:
        return  # streaming — too noisy
    self._discovery_shown = True
    try:
        from hermes_cli.tui.services.feedback import FeedbackService
        self.app.feedback.flash(
            "hint-bar",
            "  [?] or F1 → tool keys",
            duration=3.0,
            priority=FeedbackService.LOW,   # == 0; yields to any real message
            key="tool-discovery",
        )
    except Exception:
        pass
```

**Wire into `on_focus`:**
```python
def on_focus(self, event) -> None:
    self._maybe_show_discovery_hint()
    self._refresh_collapsed_strip()   # B1
    ...
```

**Session-global suppress:** Declare a module-level flag `_DISCOVERY_GLOBAL_SHOWN: bool = False` at the top of `tool_panel.py`. `_maybe_show_discovery_hint` checks it (already shown in code above); pressing `?` sets it `True`. This prevents the hint repeating on every new panel after the user has found the help overlay.

```python
_DISCOVERY_GLOBAL_SHOWN: bool = False

# In action_show_help (existing binding handler):
def action_show_help(self) -> None:
    global _DISCOVERY_GLOBAL_SHOWN
    _DISCOVERY_GLOBAL_SHOWN = True
    ...  # existing code
```

### Tests (12) — `tests/tui/test_tool_panel_discovery.py`

- `test_hint_fires_on_first_focus_with_result` — focus ToolPanel with result → feedback.flash called with "tool-discovery" key
- `test_hint_not_fired_during_streaming` — focus while `_result_summary_v4 is None` → no flash
- `test_hint_not_fired_twice` — focus twice same panel → flash called once
- `test_hint_not_fired_after_global_suppress` — `_DISCOVERY_GLOBAL_SHOWN = True` → no flash
- `test_action_show_help_sets_global_flag` — calling `action_show_help()` → `_DISCOVERY_GLOBAL_SHOWN is True`
- `test_hint_not_fired_in_accessibility_mode` — `HERMES_ACCESSIBLE=1` → no flash
- `test_hint_priority_is_zero` — flash priority == 0 (lowest — yields to real messages)
- `test_hint_duration_is_3s` — flash duration == 3.0
- `test_hint_key_is_tool_discovery` — flash key == "tool-discovery"
- `test_discovery_flag_reset_between_test_panels` — `_DISCOVERY_GLOBAL_SHOWN` is module-level; test must reset it to False in teardown
- `test_hint_text_references_question_mark` — flash message contains "?" and "F1"
- `test_global_flag_persists_across_panel_instances` — flag is module-level not per-instance; second panel doesn't show hint after first panel triggered help

---

## Commit order

1. B5 (action buttons) — contained in FooterPane, self-testing
2. B1 (collapsed action strip) — adds new widget, safe to ship
3. B9 (discovery hint) — depends on FeedbackService already wired; ship last

---

## Constraints

- **B1 strip vs B5 action row** — these are not duplicates. B5 action row is visible in the expanded (FooterPane visible) state. B1 strip is visible in the collapsed+focused state. They show the same logical actions but at different panel states.
- **`on_button_pressed` bubbling** — the `FooterPane.on_button_pressed` handler must call `event.stop()` to prevent double-handling with `ToolPanel.on_button_pressed` (which handles artifact chip opens).
- **No `action_show_help` rename** — `action_show_help` is in `ToolPanel.BINDINGS` as the `?` handler; touching BINDINGS risks test failures in `test_tui_polish.py` binding count assertions. Add `global _DISCOVERY_GLOBAL_SHOWN` inside the existing method body only.
