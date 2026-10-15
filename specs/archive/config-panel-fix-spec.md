# Config Panel — Interaction Fix Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** CO-H1, CO-H2, CO-M1, CO-L1
**Test file:** `tests/tui/test_config_panel_fix.py`
**Estimated tests:** 19

---

## Summary

The ConfigOverlay has two high-severity bugs. First (CO-H1): `_focus_active_tab()` is called from `watch_active_tab` during `self.active_tab = tab` — before `add_class("--visible")`. `Widget.focus()` defers via `call_later`, so the focus callback fires in the next event tick alongside Textual's layout processing for the newly-visible overlay. This creates non-deterministic focus: the OptionList may or may not receive focus depending on event-loop ordering. Moving the explicit focus call to AFTER `add_class("--visible")` makes focus deterministic and semantically correct (focus a widget that is visually present). Second (CO-H2): `watch_active_tab` never calls the new tab's data-refresh method, so navigating to model/skin/syntax/reasoning tabs manually shows empty lists. This spec also fixes three silent exception swallows (CO-M1) and adds the missing `/syntax` slash command (CO-L1).

---

## CO-H1 — Focus non-deterministic on overlay open

### Problem

`show_overlay` at `hermes_cli/tui/overlays/config.py:190-195`:

```python
def show_overlay(self, tab: str = "model") -> None:
    if tab not in _TAB_KEYS:
        tab = "model"
    self.active_tab = tab          # fires watch_active_tab synchronously → _focus_active_tab()
    self.add_class("--visible")    # overlay shown AFTER focus is queued
```

`watch_active_tab` at line 218-223 calls `_focus_active_tab()` unconditionally. `_focus_active_tab()` calls `ol.focus()`. In Textual 8.2.3, `Widget.focus()` defers via `call_later`:

```python
def focus(self, scroll_visible: bool = True) -> Self:
    def set_focus(widget: Widget) -> None:
        try:
            widget.screen.set_focus(self, scroll_visible=scroll_visible)
        except NoScreen:
            pass
    self.refresh()
    self.app.call_later(set_focus, self)   # ← deferred to next event tick
    return self
```

Note: `Widget.visible` in Textual 8.2.3 checks the CSS `visibility` rule — NOT `display`. A widget inside a `display:none` container has `visible == True` and `focusable == True`. The `call_later` focus call will attempt to set focus to the OptionList in the next tick, which is valid. However, the timing is non-deterministic: the `call_later` fires alongside Textual's layout callbacks from `add_class("--visible")`, and event-loop ordering between the two may vary. In practice, the overlay may open with HermesInput still focused.

An additional structural issue: `watch_active_tab` also fires when the user switches tabs via number keys or Tab (while overlay is already visible). In that case, a `_focus_active_tab()` call from `watch_active_tab` is correct. But when `show_overlay` calls `add_class("--visible")` and then (with the fix) also calls `_focus_active_tab()` explicitly, there would be two `_focus_active_tab()` calls if the guard is not in place. The guard eliminates this.

### Fix

**Step 1** — Guard `_focus_active_tab()` in `watch_active_tab` so it only runs when the overlay is already visible (tab switching while open). The CO-H2 `_refresh_active_tab()` call is added to the same guard block in step 3 of CO-H2:

```python
def watch_active_tab(self, old: str, new: str) -> None:
    if not self.is_mounted:
        return
    self._update_tab_bar()
    self._update_body_visibility()
    if self.has_class("--visible"):   # only focus/refresh when already visible
        self._focus_active_tab()
    # NOTE: _refresh_active_tab() call is added here in CO-H2 step 3
```

**Step 2** — Call `_focus_active_tab()` explicitly at the end of `show_overlay`, after `add_class("--visible")` has committed the overlay to the DOM as visible. Focus is now deterministic — it fires after CSS layout is settled:

```python
def show_overlay(self, tab: str = "model") -> None:
    if tab not in _TAB_KEYS:
        tab = "model"
    self.active_tab = tab
    self.add_class("--visible")
    self._focus_active_tab()       # focus AFTER visible — deterministic
```

**Step 3** — Add a comment to the `except NoMatches: pass` at line 259-260 in `_focus_active_tab` explaining the narrow swallow (picked up by CO-M1):

```python
        try:
            self.query_one(sel).focus()
        except NoMatches:
            pass  # expected on first show_overlay before compose completes; focus silently skipped
```

### Behavior table

| Scenario | Before fix | After fix |
|----------|------------|-----------|
| Type `/model`, OptionList receives focus | Non-deterministic — may land on HermesInput | Deterministic — OptionList has focus after overlay opens |
| Overlay open, press number key | Fires on OptionList → ConfigOverlay's priority binding catches it | Same — ConfigOverlay's priority binding catches it |
| Overlay open, press `Tab` | Same timing issue applies | ConfigOverlay's `priority=True` binding cycles tabs; OptionList Tab is superseded by ancestor priority |
| Overlay open, press `Escape` | Handled by keys.py Escape handler → `action_dismiss()` | Same; no change needed here |

> **Note on Tab key behavior:** When OptionList has focus and Tab is pressed, ConfigOverlay's `Binding("tab", "next_tab", priority=True)` takes precedence over OptionList's own Tab handling because `priority=True` is evaluated before child widget bindings. This works correctly in both before and after states; the fix does not change this.

### Tests (5)

> **Note:** Focus is set via `call_later` — all tests asserting `app.focused` after a tab-switch or show_overlay action must `await pilot.pause()` to flush the deferred callback before asserting.

- `test_focus_on_open_goes_to_option_list` — `show_overlay(tab="model")` → `await pilot.pause()` → `app.focused` is `#co-model-list`
- `test_focus_on_open_skin_tab` — `show_overlay(tab="skin")` → `await pilot.pause()` → `app.focused` is `#co-skin-list`
- `test_number_key_switches_tab_when_list_focused` — open model tab → `await pilot.pause()` → press `"2"` → `active_tab == "skin"`
- `test_tab_key_cycles_tab_when_list_focused` — open model tab → `await pilot.pause()` → press Tab on focused OptionList → `active_tab` advances to "skin"
- `test_focus_moves_on_tab_switch_while_visible` — show overlay, press `"5"` (verbose) → `await pilot.pause()` → `app.focused` is `#co-verbose-list`

---

## CO-H2 — Tab content stale/empty on manual switch

### Problem

`watch_active_tab` at line 218-223 only calls layout and focus helpers — never the new tab's data-refresh method:

```python
def watch_active_tab(self, old: str, new: str) -> None:
    if not self.is_mounted:
        return
    self._update_tab_bar()
    self._update_body_visibility()
    self._focus_active_tab()
    # ← no refresh call; model/skin/syntax/reasoning lists remain empty on manual switch
```

`refresh_data` is only called from `commands.py` when the overlay is opened via a slash command. If the user opens with `/verbose` then presses `1` to reach the model tab, the model OptionList is empty (only the verbose OptionList is pre-populated in `on_mount`). Similarly for skin/syntax/reasoning.

**Double-refresh analysis:** When a slash command opens the overlay, the sequence is:
```
show_overlay(tab=X)  →  active_tab = X  →  watch_active_tab fires
                     →  has_class("--visible") is False (add_class not yet called)
                     →  guard suppresses _refresh_active_tab()
                     →  add_class("--visible")
                     →  _focus_active_tab() (explicit, Step 2 of CO-H1)
refresh_data(cli)    →  _last_cli = cli  →  _refresh_active_tab() called once
```
No double-refresh. The guard (`has_class("--visible") is False` at watcher fire time) correctly suppresses the early refresh.

### Fix

**Step 1** — Add `self._last_cli: object = None` to `__init__` (after line 121):

```python
def __init__(self, **kwargs: object) -> None:
    super().__init__(**kwargs)
    ...
    self._last_cli: object = None   # stored for tab-switch refresh
```

**Step 2** — Add `_refresh_active_tab()` helper. This is safe to call with `_last_cli=None`: only the model tab uses `cli`, and it uses `getattr(..., None)` guards throughout `_refresh_model_tab`, so `None` yields `current = "unknown"` and still reads models from config. All other tabs (`skin`, `syntax`, `reasoning`, `verbose`, `yolo`) read exclusively from `_cfg_read_raw_config()` and don't use `cli`:

```python
def _refresh_active_tab(self) -> None:
    """Refresh current tab's data. Safe to call with _last_cli=None."""
    tab = self.active_tab
    if tab == "model":
        self._refresh_model_tab(self._last_cli)
    elif tab == "skin":
        if not self._snap_css_vars:   # snapshot once per session when tm is available;
            self._take_skin_snapshot() # when tm is None, dict stays empty and revert short-circuits
        self._refresh_skin_tab()
    elif tab == "syntax":
        if not self._snap_css_vars:   # same guard
            self._take_skin_snapshot()
        self._refresh_syntax_tab()
    elif tab == "reasoning":
        self._refresh_reasoning_tab()
    elif tab == "verbose":
        self._refresh_verbose_tab()
    elif tab == "yolo":
        self._refresh_yolo_tab()
```

> **Snapshot guard rationale:** `_take_skin_snapshot()` captures `tm._css_vars` at the moment of the call. If the user has previewed a skin (live CSS applied but not persisted), `tm._css_vars` holds the previewed skin's vars. Calling `_take_skin_snapshot()` again on every tab switch would overwrite the open-time snapshot with the previewed state, breaking Escape revert. The guard `if not self._snap_css_vars` ensures the snapshot is taken only once — on first access to a skin/syntax tab during this overlay session. The open-time `_take_skin_snapshot()` in `refresh_data` (called from slash-command open) remains the primary path; this guard covers the case where the user reaches skin/syntax tab via manual tab switch without a prior slash-command open.

**Step 3** — Add `_refresh_active_tab()` call to `watch_active_tab` inside the CO-H1 guard block (full final form):

```python
def watch_active_tab(self, old: str, new: str) -> None:
    if not self.is_mounted:
        return
    self._update_tab_bar()
    self._update_body_visibility()
    if self.has_class("--visible"):
        self._refresh_active_tab()   # ← added here
        self._focus_active_tab()
```

**Step 4** — Simplify `refresh_data` to delegate to `_refresh_active_tab`, eliminating the duplicate dispatch:

```python
def refresh_data(self, cli: object) -> None:
    """Populate active tab from config/app state. Called by slash handlers."""
    self._last_cli = cli
    self._refresh_active_tab()
```

### Behavior table

| User action | Before fix | After fix |
|-------------|------------|-----------|
| `/verbose` → press `1` (model) | Model OptionList empty | Model OptionList populated from config |
| `/model` → press `2` (skin) | Skin OptionList empty | Skin OptionList populated; preview snapshot taken |
| `/model` → press `4` (reasoning) | Reasoning OptionList empty | 6 levels shown with current marked |
| `/skin` → press `3` (syntax) | Syntax OptionList empty | Syntax OptionList populated; code fixture rendered |
| Any tab → press `6` (yolo) | Enable/Disable buttons state stale | Buttons reflect current YOLO mode |

### Tests (7)

- `test_tab_switch_populates_model_list` — open via show_overlay("verbose"), set active_tab="model" → `#co-model-list` has options (patching `_cfg_read_raw_config`)
- `test_tab_switch_populates_verbose_markers` — open verbose, switch to verbose (refresh) → highlighted row matches config value
- `test_tab_switch_populates_reasoning_list` — switch to reasoning → 6 options in `#co-rpo-list`
- `test_tab_switch_populates_skin_list` — switch to skin → `#co-skin-list` has options
- `test_tab_switch_populates_syntax_list` — switch to syntax → `#co-syntax-list` has options
- `test_tab_switch_yolo_shows_correct_buttons` — YOLO active in config, switch to yolo → Disable visible, Enable hidden
- `test_refresh_data_stores_cli_for_later` — `refresh_data(fake_cli)`, then trigger tab switch → `_last_cli` is `fake_cli`; model current reads `fake_cli.model`

---

## CO-M1 — Silent exception swallows in interactive handlers

### Problem

Four locations violate the project exception-handling contract:

**Location 1** — `_focus_active_tab` at line 258-260 (narrow type, missing comment):
```python
        try:
            self.query_one(sel).focus()
        except NoMatches:
            pass   # ← narrow type, allowed, but missing justification comment
```

**Location 2** — `on_checkbox_changed` at line 548-551 (bare swallow):
```python
        try:
            ...
            _cfg_save_config(cfg)
        except Exception:
            pass   # config write failure invisible
```

**Location 3** — `_inject_reasoning_command` at line 641-644 (bare swallow):
```python
        try:
            ...
            inp.action_submit()
        except Exception:
            pass   # command injection failure invisible
```

**Location 4** — `_revert_skin_preview_if_any` at line 484-488 (bare swallow):
```python
        try:
            ...
            tm.refresh_css()
        except Exception:
            pass   # skin revert failure invisible
```

### Fix

**Location 1** — Add justification comment:
```python
        except NoMatches:
            pass  # expected on first show_overlay before compose completes; focus silently skipped
```

**Location 2** — `on_checkbox_changed`:
```python
        except Exception:
            _log.warning("on_checkbox_changed: config write failed for %r", cb_id, exc_info=True)
```

**Location 3** — `_inject_reasoning_command`:
```python
        except Exception:
            _log.warning("_inject_reasoning_command: command injection failed for %r", level, exc_info=True)
```

**Location 4** — `_revert_skin_preview_if_any`. A failure here leaves the UI in a visually incorrect state (user pressed Escape expecting revert, skin is still showing the previewed value). Use `_log.warning` to surface this as a recoverable failure with visible diagnostics:
```python
        except Exception:
            _log.warning("_revert_skin_preview_if_any: CSS restore failed", exc_info=True)
```

### Tests (4)

- `test_focus_active_tab_nomatches_is_silent` — call `_focus_active_tab()` with no OptionList mounted → no exception raised, no log call
- `test_checkbox_changed_logs_on_save_failure` — mock `_cfg_save_config` to raise, call `on_checkbox_changed` → `_log.warning` called with exc_info
- `test_inject_reasoning_command_logs_on_failure` — mock HermesInput query to raise `NoMatches`, call `_inject_reasoning_command` → `_log.warning` called
- `test_revert_skin_logs_on_failure` — mock `tm.refresh_css` to raise, call `_revert_skin_preview_if_any` → `_log.warning` called with exc_info

---

## CO-L1 — Missing `/syntax` slash command

### Problem

`hermes_cli/tui/services/commands.py` at line 136-142:
```python
_TAB_FOR_CMD = {
    "/model":     "model",
    "/verbose":   "verbose",
    "/yolo":      "yolo",
    "/reasoning": "reasoning",
    "/skin":      "skin",
    # ← "/syntax" absent
}
```

Users must type `/skin` and navigate to tab 3 to change the syntax theme. The syntax tab deserves a direct command matching the other 5 tabs.

### Fix

```python
_TAB_FOR_CMD = {
    "/model":     "model",
    "/verbose":   "verbose",
    "/yolo":      "yolo",
    "/reasoning": "reasoning",
    "/skin":      "skin",
    "/syntax":    "syntax",   # ← new
}
```

### Tests (3)

Test strategy: unit-test `_TAB_FOR_CMD` dict content directly (no app instantiation needed), plus one integration test using a minimal fake app that exposes `query_one`, `_dismiss_all_info_overlays`, and `cli` attributes.

- `test_syntax_in_tab_for_cmd_dict` — assert `"/syntax" in _TAB_FOR_CMD` and `_TAB_FOR_CMD["/syntax"] == "syntax"` (pure dict unit test, no app)
- `test_syntax_command_returns_true` — call `handle_tui_command("/syntax")` on a fake `CommandsService` with a minimal stub app → returns `True`
- `test_syntax_command_opens_syntax_tab` — fake app with mounted ConfigOverlay → `handle_tui_command("/syntax")` → `overlay.active_tab == "syntax"` and `overlay.has_class("--visible")`

---

## Implementation order

1. **CO-H1** first — establishes the guard in `watch_active_tab` and explicit focus in `show_overlay`
2. **CO-H2** second — fills in `_refresh_active_tab()` helper and adds it to the guard block established in CO-H1
3. **CO-M1** third — mechanical comment/log fixes; the `_focus_active_tab` comment is written as part of CO-H1 Step 3 but counted here
4. **CO-L1** last — one-liner in a different file, fully independent

---

## Test file layout

```python
# tests/tui/test_config_panel_fix.py

class TestCO_H1_FocusCaptured:      # 5 tests — await pilot.pause() before all focus assertions
    ...

class TestCO_H2_TabContentRefresh:  # 7 tests
    ...

class TestCO_M1_SilentSwallows:     # 4 tests
    ...

class TestCO_L1_SyntaxCommand:      # 3 tests
    ...
# Total: 19 tests
```

All tests use isolated `App` subclasses with `ConfigOverlay` mounted directly (not `HermesApp`). Model tab tests patch `hermes_cli.tui.overlays.config._cfg_read_raw_config`. CO-L1 integration test uses a minimal stub app with `query_one`, `_dismiss_all_info_overlays`, `cli` attributes.
