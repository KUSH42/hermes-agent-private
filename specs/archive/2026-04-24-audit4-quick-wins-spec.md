# TUI Audit 4 — Quick Wins Spec

**Status:** IMPLEMENTED
**Date:** 2026-04-24
**Branch base:** `feat/textual-migration`
**Addresses:** TRIGGER-01, TRIGGER-02, TRIGGER-04, INTR-01, INTR-05, INTR-06, PANE-01, PANE-02, CONFIG-02, CONFIG-03, CONFIG-04, REF-02, REF-03, BROWSE-02, SESS-01
**Test file:** `tests/tui/test_audit4_quick_wins.py`
**Estimated tests:** 33

---

## Summary

Addresses 15 low-risk issues from Audit 4 (overlays, navigation, IA). Fixes broken keybindings (browse has no chord, f3/f4 unbound, ctrl+b wasted on animation config), removes countdown timers from interrupt kinds where timeout-means-deny is wrong (APPROVAL/SUDO/SECRET), guards the border-flash animation against reduced-motion, forces the empty right pane collapsed, removes duplicate sessions tab from WorkspaceOverlay, adds skin preview-on-highlight without committing, and fixes a handful of P2 polish items (syntax fixture language, reasoning tab wrapping, `q` binding robustness, session relative time overflow).

---

## TRIGGER-01 / TRIGGER-04 — ctrl+b → browse mode; free it from anim-config

### Problem

`app.py:272` binds `ctrl+b` to `open_anim_config` — a niche feature that already has `ctrl+shift+a` (`app.py:271`). Browse mode (BrowseMinimap, Alt+↑↓ turn jump, `{`/`}` code-block jump) has no chord — it only activates via Escape-on-empty-input as a side effect.

```python
# app.py:271-272
Binding("ctrl+shift+a", "open_anim_config", "Animation config", show=False, priority=True),
Binding("ctrl+b", "open_anim_config", show=False, priority=True),  # ← steals browse chord
```

No `action_toggle_browse_mode` exists. Browse mode is toggled by setting `self.browse_mode = not self.browse_mode` directly (reactive at `app.py:323`).

### Fix

**`app.py:271`** — Update the existing `ctrl+shift+a` binding to `show=True` so it surfaces in the Keys tab (TRIGGER-03):
```python
Binding("ctrl+shift+a", "open_anim_config", "Animation config", show=True, priority=True),
```

**`app.py:272`** — Replace the second anim-config binding with browse-mode:
```python
Binding("ctrl+b", "toggle_browse_mode", "Browse", show=True, priority=True),
```

`ctrl+shift+a` remains the canonical anim-config chord. It is **not removed**. Only the redundant `ctrl+b` alias is repurposed. Anim-config is left with one discoverable binding.

**`app.py`** — Add action method (near `action_toggle_minimap`):
```python
def action_toggle_browse_mode(self) -> None:
    self.browse_mode = not self.browse_mode
```

### Tests (4)

- `test_ctrl_b_not_anim_config` — assert `action_open_anim_config` is NOT called when `on_key` receives `ctrl+b`
- `test_ctrl_b_toggles_browse_mode` — mock app with `browse_mode=False`; call `action_toggle_browse_mode` once; assert `browse_mode is True`; call again; assert `browse_mode is False`
- `test_ctrl_shift_a_still_opens_anim_config` — assert binding `ctrl+shift+a` still resolves to `action_open_anim_config`
- `test_ctrl_shift_a_binding_show_true` — assert the `ctrl+shift+a` Binding has `show=True`

---

## TRIGGER-02 — f3 → show_commands, f4 → show_workspace

### Problem

`app.py` BINDINGS define `f1=show_help`, `f2=show_usage`, then skip to `f5–f9` for pane navigation. `f3` and `f4` are unbound. CommandsOverlay (`/commands`) and WorkspaceOverlay (`w` / `/workspace`) have no function-key shortcut. Users scanning the F-row see a gap.

### Fix

**`app.py` BINDINGS** — after the `f2` binding at line 266:
```python
Binding("f3", "show_commands", "Commands", show=False),
Binding("f4", "toggle_workspace", "Workspace", show=False),
```

`action_toggle_workspace` already exists (`app.py:1149`), so `f4` binding works as-is.

**`app.py`** — Add `action_show_commands` near `action_show_help`:
```python
def action_show_commands(self) -> None:
    try:
        self.query_one(CommandsOverlay).show_overlay()
    except NoMatches:
        pass
```

### Tests (3)

- `test_f3_binding_resolves_to_show_commands` — check BINDINGS list for `key="f3"`, `action="show_commands"`
- `test_f4_binding_resolves_to_toggle_workspace` — check BINDINGS list for `key="f4"`, `action="toggle_workspace"`
- `test_action_show_commands_calls_show_overlay` — mock CommandsOverlay, call `action_show_commands`, assert `show_overlay` called

---

## INTR-01 / INTR-05 — Remove countdown from APPROVAL, SUDO, SECRET

### Problem

`overlays/interrupt.py:376-384` starts a countdown timer whenever `payload.countdown_s is not None and payload.countdown_s > 0`, regardless of interrupt kind. `_tick_countdown` at line 459 calls `dismiss_current("")` (empty = cancelled) on expiry, regardless of kind.

For **APPROVAL**: a cancelled / timed-out APPROVAL means the agent is *denied* — the opposite of what a user walking back to their terminal expects. Border escalates to `--urgency-danger` at ≤3s regardless of kind (`interrupt.py:454`).

For **SUDO / SECRET**: the user is mid-typing a password. Auto-cancel after N seconds loses their input silently.

For **CLARIFY**: timeout is a valid "skip clarification" signal — countdown is appropriate.

### Fix

**`overlays/interrupt.py` — `_activate_payload`** (around line 376):

```python
# Before:
if payload.countdown_s is not None and payload.countdown_s > 0:
    ...start timer...

# After:
_COUNTDOWN_ALLOWED = {InterruptKind.CLARIFY}
if (
    payload.countdown_s is not None
    and payload.countdown_s > 0
    and payload.kind in _COUNTDOWN_ALLOWED
):
    ...start timer...
```

Define `_COUNTDOWN_ALLOWED` as a module-level frozenset just above the class:
```python
_COUNTDOWN_ALLOWED: frozenset[InterruptKind] = frozenset({InterruptKind.CLARIFY})
```

**`overlays/interrupt.py` — `_tick_countdown`** — add a kind guard as defense-in-depth at the top of the method, after the None check:

```python
def _tick_countdown(self) -> None:
    payload = self._current_payload
    if payload is None or payload.countdown_s is None:
        self._stop_countdown_timer()
        return
    if payload.kind not in _COUNTDOWN_ALLOWED:          # ← new: belt-and-suspenders
        self._stop_countdown_timer()
        return
    # ... rest unchanged
```

This makes `_tick_countdown` independently safe if the timer is somehow started outside `_activate_payload`. The `_refresh_countdown_display` guard at line 463 already returns early when `payload.countdown_s is None`, so no further changes are needed there. The `--urgency-danger` escalation only fires in `_tick_countdown` which is now doubly gated for non-CLARIFY kinds.

### Behavior table

| Kind | `countdown_s` set? | Timer starts? | Timeout action |
|------|--------------------|---------------|----------------|
| CLARIFY | yes | yes | dismiss `""` (skip) |
| APPROVAL | yes | **no** | never auto-dismiss |
| SUDO | yes | **no** | never auto-dismiss |
| SECRET | yes | **no** | never auto-dismiss |
| UNDO | n/a (always None) | no | — |
| NEW_SESSION | n/a (always None) | no | — |
| MERGE_CONFIRM | n/a (always None) | no | — |

### Tests (5)

- `test_countdown_starts_for_clarify` — present CLARIFY payload with `countdown_s=5`; assert `_countdown_timer is not None`
- `test_countdown_not_started_for_approval` — present APPROVAL payload with `countdown_s=5`; assert `_countdown_timer is None`
- `test_countdown_not_started_for_sudo` — present SUDO payload with `countdown_s=5`; assert `_countdown_timer is None`
- `test_countdown_not_started_for_secret` — present SECRET payload with `countdown_s=5`; assert `_countdown_timer is None`
- `test_timeout_does_not_dismiss_approval` — call `_tick_countdown` directly with APPROVAL payload; assert `dismiss_current` not called

---

## INTR-06 — Reduced-motion guard on `_flash_replace_border`

### Problem

`overlays/interrupt.py:830-836`:
```python
def _flash_replace_border(self) -> None:
    self.add_class("--flash-replace")
    try:
        self.set_timer(0.3, lambda: self.remove_class("--flash-replace"))
    except Exception:
        self.remove_class("--flash-replace")
```

No check for reduced-motion. `HERMES_REDUCED_MOTION` env var or `app.has_class("reduced-motion")` are both ignored. Users who set either still see the 300ms flash.

### Fix

```python
def _flash_replace_border(self) -> None:
    if getattr(self, "app", None) and self.app.has_class("reduced-motion"):
        return
    self.add_class("--flash-replace")
    try:
        self.set_timer(0.3, lambda: self.remove_class("--flash-replace"))
    except Exception:
        self.remove_class("--flash-replace")
```

The `getattr(self, "app", None)` guard protects tests that construct the overlay without a running app.

### Tests (2)

- `test_flash_replace_border_skipped_with_reduced_motion` — mock `app.has_class("reduced-motion")` returning True; call `_flash_replace_border`; assert `--flash-replace` class NOT added
- `test_flash_replace_border_runs_without_reduced_motion` — mock `app.has_class` returning False; call `_flash_replace_border`; assert `--flash-replace` class added

---

## PANE-01 — Force right pane collapsed when v2 has no content

### Problem

`pane_manager.py:81`: `self._start_collapsed_right: bool = bool(lv2.get("start_collapsed_right", False))`. The default is `False` (expanded), but the right pane (`#pane-right`) has no mounted content widget. Users enabling `display.layout=v2` lose 24–32 cells to an empty panel.

### Fix

**`pane_manager.py`** — add a module-level constant just before the class:
```python
# Right pane content not yet implemented. Keep collapsed until filled.
_RIGHT_PANE_HAS_CONTENT: bool = False
```

In `PaneManager.__init__`, after reading `_start_collapsed_right`:
```python
self._right_collapsed: bool = (
    self._start_collapsed_right if _RIGHT_PANE_HAS_CONTENT else True
)
```

When content is eventually added, flip `_RIGHT_PANE_HAS_CONTENT = True` and the config setting takes effect again.

### Tests (2)

- `test_right_pane_collapsed_by_default_when_no_content` — construct `PaneManager` with empty v2 config; assert `_right_collapsed is True`
- `test_right_pane_respects_config_when_has_content` — monkeypatch `_RIGHT_PANE_HAS_CONTENT = True`, pass `start_collapsed_right: false`; assert `_right_collapsed is False`

---

## PANE-02 — Remove no-op `PaneContainer.compose`

### Problem

`widgets/pane_container.py:29-31`:
```python
def compose(self) -> ComposeResult:
    return
    yield  # noqa: unreachable — needed to satisfy ComposeResult type
```

`return` exits immediately; the `yield` is dead. The comment is wrong — `Widget`'s default `compose()` returns an empty iterator without any special annotation needed.

### Fix

Delete the entire `compose` method. `Widget` base class provides a no-op compose by default.

### Tests (1)

- `test_pane_container_has_no_compose_method` — assert `"compose" not in PaneContainer.__dict__` (not overridden on the concrete class)

---

## CONFIG-02 — Skin preview-on-highlight (no-commit)

### Problem

`overlays/config.py` handles `on_option_list_option_selected` (Enter) via `_confirm_skin` at line 585, which immediately calls `_take_skin_snapshot` (committing the preview as the new baseline). There is no `on_option_list_option_highlighted` handler, so skins can only be sampled by committing them. With 10+ skins, the only workflow is commit → cycle → commit until satisfied.

`_revert_skin_preview_if_any` already exists (`config.py:489`) and restores the open-time snapshot on Esc.

### Fix

**`config.py`** — Add a handler for highlight events:
```python
def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
    """Preview skin on highlight WITHOUT committing to disk."""
    if event.option_list.id != "co-skin-list":
        return
    opt_id = getattr(event.option, "id", None) or ""
    if not opt_id.startswith("co-skin-opt-"):
        return
    name = opt_id[len("co-skin-opt-"):]
    tm = getattr(self.app, "_theme_manager", None)
    if tm is None:
        return
    if not hasattr(tm, "load_skin"):
        return
    try:
        tm.load_skin(name)
    except Exception:
        pass
    event.stop()
```

`_confirm_skin` (Enter / `on_option_list_option_selected`) still calls `cfg_set_nested` to persist and calls `_take_skin_snapshot` to update the baseline. Esc triggers `_revert_skin_preview_if_any` as before.

**Behavior table:**

| Action | Applied? | Saved to config? | Snapshot updated? |
|--------|----------|-----------------|-------------------|
| Arrow key (highlight) | yes (preview) | no | no |
| Enter (select) | yes | yes | yes |
| Esc | reverted to open-time snapshot | no | no |

### Tests (4)

- `test_highlight_applies_skin_without_saving` — mock `tm.load_skin`; fire `OptionHighlighted` on `#co-skin-list`; assert `tm.load_skin` called, `_confirm_skin` NOT called
- `test_highlight_on_other_list_is_ignored` — fire `OptionHighlighted` on `#co-model-list`; assert `tm.load_skin` NOT called
- `test_select_still_persists_skin` — fire `OptionSelected` on `#co-skin-list`; assert `_confirm_skin` called (existing behavior unchanged)
- `test_esc_reverts_preview` — fire highlight (assert `tm.load_skin` called once), then call `_revert_skin_preview_if_any`; assert css vars restored to open-time snapshot AND `_cfg_save_config` NOT called (skin not persisted)

---

## REF-02 — Delete sessions tab from WorkspaceOverlay

### Problem

`overlays/reference.py:629, 637-638`: WorkspaceOverlay composes a `"[ Sessions ]"` tab button and a `_SessionsTab` widget. `SessionOverlay` (`_legacy.py:68`) is the canonical session list with keyboard navigation. Two surfaces, same data, different affordances.

### Fix

**`reference.py` — `WorkspaceOverlay.compose()`**: remove:
```python
yield Button("[ Sessions ]", id="ws-tab-sessions")  # line 629
...
from hermes_cli.tui.session_widgets import _SessionsTab
yield _SessionsTab(id="ws-sessions-pane")           # line 637-638
```

**`reference.py` — `on_button_pressed`**: remove the `elif btn_id == "ws-tab-sessions":` block (lines 646-649).

**`reference.py` — `_switch_tab`**: remove the `ws-sessions-pane` / `sess_btn` references in lines 657-666.

**`reference.py`**: delete `_refresh_sessions_tab` method entirely (lines 670-681).

No TCSS changes needed — `ws-sessions-pane` has no dedicated rule.

### Tests (2)

- `test_workspace_overlay_has_no_sessions_tab` — assert `WorkspaceOverlay` compose does not yield any widget with `id="ws-tab-sessions"` (inspect `compose()` or check `"ws-tab-sessions" not in` class source)
- `test_workspace_overlay_has_no_sessions_pane` — assert `_SessionsTab` is not imported/instantiated in WorkspaceOverlay

---

## BROWSE-02 — Replace hard-coded `"cyan"` with `$accent` in BrowseMinimap

### Problem

`browse_minimap.py:71`:
```python
style = Style(reverse=True) if i == cursor else Style(color="cyan")
```

`"cyan"` is hard-coded. On light/sepia skins, cyan is unreadable. Skin theming does not cover this widget.

### Fix

```python
# browse_minimap.py — in render_line():
_accent = "cyan"
try:
    _accent = self.app.get_css_variables().get("accent", "cyan")
except Exception:
    pass
style = Style(reverse=True) if i == cursor else Style(color=_accent)
```

`get_css_variables()` is called per-render but `render_line` is only invoked when the widget is dirty (anchor change or scroll). The call is fast (~0.1ms) and the widget is narrow (1 cell). No caching needed.

### Tests (2)

- `test_minimap_uses_accent_color` — mock `app.get_css_variables()` returning `{"accent": "#ff0000"}`; call `render_line(0)` with an anchor at that band; assert segment style color is `"#ff0000"`, not `"cyan"`
- `test_minimap_falls_back_to_cyan_on_error` — mock `get_css_variables()` raising; assert segment still renders (cyan fallback, no crash)

---

## CONFIG-03 — Syntax fixture uses last-edited file language

### Problem

`overlays/config.py:485`: `self.query_one("#co-syntax-fixture", Static).update(FIXTURE_CODE)`. `FIXTURE_CODE` is a static Python fibonacci snippet imported from `_legacy.py`. A JS/Go/Rust developer evaluates themes against a language they don't write.

### Fix

**`config.py` — `_refresh_syntax_tab`**:

Add `from pathlib import Path` to the module-level imports at the top of `config.py` (it is not currently imported there).

```python
# Determine language from last active file
active = getattr(self.app, "status_active_file", "") or ""
ext = Path(active).suffix.lstrip(".").lower() if active else ""
_EXT_TO_LANG = {
    "py": "python", "js": "javascript", "ts": "typescript",
    "go": "go", "rs": "rust", "rb": "ruby", "sh": "bash",
    "java": "java", "cpp": "cpp", "c": "c", "md": "markdown",
}
lang = _EXT_TO_LANG.get(ext, "python")
fixture = _FIXTURE_BY_LANG.get(lang, FIXTURE_CODE)
self.query_one("#co-syntax-fixture", Static).update(fixture)
```

Add `_FIXTURE_BY_LANG: dict[str, str]` to `_legacy.py` with short 5-line samples for the common languages in `_EXT_TO_LANG`. Fallback to existing `FIXTURE_CODE` (Python) for unknown extensions.

### Tests (2)

- `test_syntax_fixture_uses_last_file_extension` — set `app.status_active_file = "main.rs"`; call `_refresh_syntax_tab`; assert fixture widget text is NOT the python fibonacci snippet
- `test_syntax_fixture_falls_back_to_python` — set `app.status_active_file = ""`; call `_refresh_syntax_tab`; assert fixture widget text contains `FIXTURE_CODE`

---

## CONFIG-04 — Reasoning tab: replace button bar with OptionList

### Problem

`overlays/config.py:172-175`: the reasoning-level selector is a `Horizontal` of Buttons:
```python
with Horizontal(id="co-rpo-levels", classes="co-row"):
    for lvl in _REASONING_LEVELS:
        yield Button(lvl, id=f"co-rpo-{lvl}", ...)
```

At terminal width ≤ 40, `none low minimal medium high xhigh` (6 buttons × ~8 cells) wraps and loses the visual selection state entirely. Inconsistent with model/skin/verbose tabs which all use `OptionList`.

### Fix

**`config.py` — `compose()`, reasoning tab body**:
```python
# Replace Horizontal of Buttons with OptionList
with Vertical(id="co-body-reasoning"):
    yield Static("  Reasoning", classes="co-section-header")
    yield OptionList(id="co-rpo-list", classes="co-list")
    with Horizontal(id="co-rpo-toggles", classes="co-row"):
        yield Checkbox("Show panel", id="co-rpo-show", value=False)
        yield Checkbox("Rich mode",  id="co-rpo-rich", value=True)
    yield Static(
        "[dim]Select a level to set reasoning effort. Esc to close.[/dim]",
        classes="co-footer",
    )
```

**`config.py` — `_update_reasoning_highlights`**: replace button-variant logic with OptionList population:
```python
def _update_reasoning_highlights(self) -> None:
    try:
        ol = self.query_one("#co-rpo-list", OptionList)
        ol.clear_options()
        for lvl in _REASONING_LEVELS:
            marker = "● " if lvl == self._reasoning_current_level else "  "
            ol.add_option(Option(f"{marker}{lvl}", id=f"co-rpo-opt-{lvl}"))
        if self._reasoning_current_level in _REASONING_LEVELS:
            ol.highlighted = _REASONING_LEVELS.index(self._reasoning_current_level)
    except NoMatches:
        pass
```

**`config.py` — `on_option_list_option_selected`**: add branch for `#co-rpo-list`:
```python
elif event.option_list.id == "co-rpo-list":
    lvl = (getattr(event.option, "id", None) or "").removeprefix("co-rpo-opt-")
    if lvl in _REASONING_LEVELS:
        self._apply_reasoning_level(lvl)
```

Remove the old `on_button_pressed` branch that handled `co-rpo-*` buttons.

**`config.py` — `show_overlay`**: update the focus map at `_DEFAULT_FOCUS_IDS` to map `"reasoning"` to `"co-rpo-list"`.

### Tests (2)

- `test_reasoning_tab_has_option_list_not_buttons` — inspect `compose()` source or `DEFAULT_CSS`; assert `OptionList` used for levels, no `Button` with id `co-rpo-none` etc.
- `test_reasoning_option_selected_applies_level` — fire `OptionSelected` with option id `co-rpo-opt-medium`; assert `_apply_reasoning_level("medium")` called

---

## REF-03 — HelpOverlay `q` binding: explicit `on_key` override

### Problem

`overlays/reference.py:128`: `Binding("q", "dismiss", priority=False)`. This relies on the Textual binding priority system to not interfere with the `#help-search` Input. If any other widget adds `priority=True` for `q`, the behaviour silently breaks (input `q` dismisses the overlay).

### Fix

Remove the `q` Binding from `HelpOverlay.BINDINGS`. Add an explicit `on_key` override:

```python
def on_key(self, event: events.Key) -> None:
    if event.key != "q":
        return
    try:
        search = self.query_one("#help-search", Input)
        if self.screen.focused is search:
            return  # let q insert normally into the search field
    except NoMatches:
        pass
    self.action_dismiss()
    event.prevent_default()
```

`Widget.focused` does not exist in Textual 8.x (`has_focus` is the bool reactive). `self.screen.focused` is a `Reactive[Widget | None]` that holds the currently focused widget.

`events` is already imported in `reference.py`.

### Tests (2)

- `test_q_dismisses_when_overlay_focused` — construct HelpOverlay with a fake `screen.focused` returning a non-search widget; call `on_key` with key `"q"`; assert `action_dismiss` called
- `test_q_inserts_when_search_input_focused` — mock `screen.focused` returning the `#help-search` Input instance; call `on_key` with key `"q"`; assert `action_dismiss` NOT called

---

## SESS-01 — Session relative time: YYYY-MM-DD after 8 weeks

### Problem

`overlays/_legacy.py:264-265`:
```python
else:
    rel = f"{int(diff/604800)}w ago"
```

Sessions older than 1 week keep accumulating: `"13w ago"`, `"52w ago"`. After 8 weeks the week count is unhelpful compared to an absolute date.

### Fix

**`_legacy.py`** — in `_SessionRow._build_line`, replace the final else branch:
Add `from datetime import datetime` to the module-level imports at the top of `_legacy.py`.

```python
elif diff < 604800:
    rel = f"{int(diff/86400)}d ago"
elif diff < 4838400:  # < 56 days (8 weeks)
    rel = f"{int(diff/604800)}w ago"
else:
    rel = datetime.fromtimestamp(float(last_active)).strftime("%Y-%m-%d") if last_active else "?"
```

`4838400 = 56 * 86400`.

### Tests (2)

- `test_session_rel_time_over_8_weeks_shows_date` — pass `last_active` = now − 60 days; assert `rel` matches `r"\d{4}-\d{2}-\d{2}"`
- `test_session_rel_time_under_8_weeks_shows_weeks` — pass `last_active` = now − 14 days; assert `"2w ago"` in rendered line

---

## Implementation order

1. PANE-02 — trivial deletion, no logic risk
2. TRIGGER-01/04 — binding change, adds action method
3. TRIGGER-02 — adds bindings and `action_show_commands`
4. PANE-01 — adds constant + `__init__` conditional
5. INTR-01/05 — countdown guard in `_activate_payload`
6. INTR-06 — reduced-motion guard in `_flash_replace_border`
7. BROWSE-02 — color resolution in `render_line`
8. SESS-01 — date branch in `_SessionRow._build_line`
9. REF-02 — delete sessions tab from WorkspaceOverlay
10. REF-03 — swap Binding for explicit `on_key`
11. CONFIG-02 — add `on_option_list_option_highlighted` for skin
12. CONFIG-03 — language-aware syntax fixture
13. CONFIG-04 — reasoning OptionList (largest change, do last)

---

## Test file layout

```python
# tests/tui/test_audit4_quick_wins.py

class TestTriggerBindings:      # 7 tests (TRIGGER-01/02/04)
class TestInterruptCountdown:   # 5 tests (INTR-01/05)
class TestFlashReducedMotion:   # 2 tests (INTR-06)
class TestPaneManager:          # 3 tests (PANE-01/02)
class TestSkinPreview:          # 4 tests (CONFIG-02)
class TestSyntaxFixture:        # 2 tests (CONFIG-03)
class TestReasoningOptionList:  # 2 tests (CONFIG-04)
class TestWorkspaceNoSessions:  # 2 tests (REF-02)
class TestHelpOverlayQKey:      # 2 tests (REF-03)
class TestBrowseMinimapAccent:  # 2 tests (BROWSE-02)
class TestSessionRelTime:       # 2 tests (SESS-01)
# Total: 33 tests
```

All tests use `types.SimpleNamespace` or `__new__`-pattern fakes where no DOM is needed. INTR-01/05 tests can use `InterruptOverlay.__new__` + mock `set_interval`.
