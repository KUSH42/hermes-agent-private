# Config Picker Overlays Spec

**Branch:** `feat/tool-panel-v4`  
**Commands:** `/model`, `/reasoning`, `/skin`, `/yolo`, `/verbose`  
**Target:** ~60 tests across 5 new overlays + `_handle_tui_command` wiring

---

## Goals

Replace CLI agent fallback for 5 config commands with custom TUI overlays. Each overlay:
- Shows current state immediately on open
- Allows selection/toggle with keyboard + mouse
- Persists the change to config / live session state
- Dismisses cleanly to `HermesInput` focus

Non-goals: no new config keys, no YAML write-back for session-only state, no network calls.

---

## Shared Overlay Pattern

All 5 overlays follow the established `overlays.py` conventions:

```
DEFAULT_CSS:
    layer: overlay
    dock: top
    display: none
    height: auto
    max-height: <N>
    width: 1fr
    max-width: 80
    margin: 1 2
    padding: 1 2
    background: $surface
    border: tall $primary 15%

.--visible { display: block; }
```

**Show:** `overlay.add_class("--visible")`  
**Hide:** `overlay.remove_class("--visible")` then `app.query_one(HermesInput).focus()`  
**Escape:** `BINDINGS = [Binding("escape", "dismiss", priority=True)]`  
**App-level escape** (priority=-2 in `on_key`) also calls `_dismiss_all_info_overlays()` — each overlay must register itself there.

**`_dismiss_all_info_overlays()`** in `app.py`: add each new overlay's `remove_class("--visible")` call.

### Config persistence pattern

There is **no** `cli.config.set()` method. All config writes use:

```python
from hermes_cli.config import read_raw_config, save_config, _set_nested
cfg = read_raw_config()
_set_nested(cfg, "dotted.key", value)
save_config(cfg)
```

This is the same pattern used in `_persist_anim_config()`.

### App attribute: `app.cli` (not `app._cli`)

### Widget imports required in overlays.py

Add to the existing imports at the top of `overlays.py`:

```python
from textual.widgets import Button, Checkbox, OptionList  # Checkbox and OptionList are new
```

`OptionList` (not `_OptionList`) is the Textual 8.x widget class. The spec diagrams show `_OptionList` as a label for layout diagrams only — implement as `OptionList`.

### OptionList pre-selection

`OptionList` in Textual 8.x does not have a `select_by_value()` method. Pre-select by index after mount:

```python
option_list = self.query_one("#xxx-list", OptionList)
option_list.highlighted = target_index  # 0-based index
```

### `_handle_tui_command` uses `if` blocks (not `elif`)

The existing `_handle_tui_command` uses separate `if` blocks, not `if/elif`. New handlers must follow the same pattern.

The CLI object is accessed as `self.app.cli` (public attribute, no underscore).

---

## Phase 1 — `/model` picker

### Widget: `ModelPickerOverlay`

**File:** `hermes_cli/tui/overlays.py`

**Note:** There is already a `ModelOverlay` (info-only, no picker). `ModelPickerOverlay` is a new, interactive widget. The existing `/model` bare handler in `_handle_tui_command` will be updated to use `ModelPickerOverlay` instead of `ModelOverlay`. `ModelOverlay` stays in the codebase (used in compose/dismiss) but `/model` bare no longer opens it.

**Compose layout:**
```
ModelPickerOverlay (Vertical)
├── Static "  Model"  (header, id="mpo-header")
├── Static ""  (current label, id="mpo-current", dim)
└── _OptionList  (id="mpo-list", height: auto, max-height: 20)
    └── Option per available model alias
```

**Data source:**

There is no `cli.agent.available_models()` method and no `cli.switch_model()`. Available models are derived from the config's `models` section (if present) plus the current model from `getattr(cli.agent, "model", None) or getattr(cli, "model", "unknown")`. For a working minimal list, read:

```python
from hermes_cli.config import read_raw_config
cfg = read_raw_config()
models = list(cfg.get("models", {}).keys())
current = getattr(getattr(cli, "agent", None), "model", None) or getattr(cli, "model", "unknown")
if current and current not in models:
    models.insert(0, current)
```

Provider-keyed groups via `OptionList` separator items are optional; implement flat list first.

**Behaviour:**
- On open: pre-select the row matching the current model. Scroll to it.
- `Enter` / click: switching a model in the TUI is done by forwarding the slash command to the CLI. Call `app._route_model_switch(selected_id)` (a new private helper on HermesApp that calls the CLI's handle_input path, equivalent to the user typing `/model <name>` with args and pressing Enter). Specifically: set `app.query_one(HermesInput).value = f"/model {selected_id}"` then call `app.query_one(HermesInput).action_submit()`. Flash `"  Model → {name}"` in status, dismiss.
- No args typed (`/model` bare): open picker.
- Args typed (`/model claude-opus-4-7`): skip picker, apply directly (existing behaviour — `return False` falls through to CLI agent).

**`_handle_tui_command` wiring:**
```python
# Replace the existing stripped == "/model" block:
if stripped == "/model":
    self._dismiss_all_info_overlays()
    try:
        overlay = self.query_one(ModelPickerOverlay)
        overlay.refresh_data(self.cli)
        overlay.add_class("--visible")
        overlay.query_one("#mpo-list").focus()
    except NoMatches:
        pass
    return True
# /model <name> with args: stripped.startswith("/model ") → return False (falls to CLI)
```

**CSS additions in `hermes.tcss`:** none required beyond shared pattern.

**Tests (`tests/tui/test_config_picker_overlays.py`):**
1. `test_model_picker_opens_on_bare_slash_model`
2. `test_model_picker_preselects_current_model`
3. `test_model_picker_enter_applies_and_dismisses`
4. `test_model_picker_escape_dismisses_no_change`
5. `test_model_with_args_bypasses_picker`

---

## Phase 2 — `/reasoning` panel

### Widget: `ReasoningPickerOverlay`

**File:** `hermes_cli/tui/overlays.py`

**Config keys:**
- `display.show_reasoning` (bool) — whether reasoning panel is visible
- `display.rich_reasoning` (bool) — whether reasoning shows footnotes/citations

There is **no** `_reasoning_level` reactive on `HermesApp`. Level is session-only state that is sent to the CLI via the normal submit path. The overlay tracks the last selected level locally as `self._current_level` (str, default `"medium"`), set during `refresh_data()`.

**Compose layout:**
```
ReasoningPickerOverlay (Vertical)
├── Static "  Reasoning"  (header, id="rpo-header")
├── _LevelRow (Horizontal, id="rpo-levels")
│   └── Button × 6: [none] [low] [minimal] [medium] [high] [xhigh]
│       (variant="default"; active level gets variant="primary")
├── _TogglesRow (Horizontal, id="rpo-toggles")
│   ├── Checkbox "Show panel"  (id="rpo-show", value=display.show_reasoning)
│   └── Checkbox "Rich mode"   (id="rpo-rich", value=display.rich_reasoning)
└── Static ""  (hint, id="rpo-hint", dim)
```

**Behaviour:**
- On open: highlight `self._current_level` button (default `"medium"`). Check boxes from `read_raw_config()`.
- Level button click: update `self._current_level`, re-render button highlights. Send level to CLI by injecting `/reasoning <level>` via submit path: `app.query_one(HermesInput).value = f"/reasoning {level}"` + `app.query_one(HermesInput).action_submit()`. Dismiss after sending.
- Checkbox toggle `rpo-show`: persist `display.show_reasoning` immediately via `read_raw_config()` + `_set_nested` + `save_config()`.
- Checkbox toggle `rpo-rich`: persist `display.rich_reasoning` immediately via the same pattern.
- `Escape`: dismiss, no change.

There is no `app._toggle_reasoning_panel()` method. The `show_reasoning` config change affects the next session load only (same as current behavior). Do not add a live panel toggle — persist to config only.

**`_handle_tui_command` wiring:**
```python
elif stripped == "/reasoning":
    self._dismiss_all_info_overlays()
    try:
        overlay = self.query_one(ReasoningPickerOverlay)
        overlay.refresh_data(self.cli)
        overlay.add_class("--visible")
    except NoMatches:
        pass
    return True
elif stripped.startswith("/reasoning ") and stripped.split()[1] in ("show", "hide"):
    # direct toggle, no overlay — fall through to CLI
    return False
# all other /reasoning <level> args: return False (falls to CLI agent)
```

**Tests:**
6. `test_reasoning_picker_opens_on_bare_slash_reasoning`
7. `test_reasoning_level_buttons_rendered`
8. `test_reasoning_level_click_sends_command`
9. `test_reasoning_show_checkbox_toggles_config`
10. `test_reasoning_rich_checkbox_toggles_config`
11. `test_reasoning_with_level_arg_bypasses_picker`
12. `test_reasoning_show_hide_args_bypass_picker`

---

## Phase 3 — `/skin` picker (with live preview)

### Widget: `SkinPickerOverlay`

**File:** `hermes_cli/tui/overlays.py`

**Config key:** `display.skin` (str)

**Data source:**

`ThemeManager` has **no** `available_skins()` method. Skin discovery:

```python
from hermes_cli.config import get_hermes_home
skins_dir = get_hermes_home() / "skins"
if skins_dir.is_dir():
    names = sorted(
        p.stem for p in skins_dir.iterdir()
        if p.suffix in (".json", ".yaml", ".yml")
    )
else:
    names = []
# Always include "default" (resets to built-in vars)
if "default" not in names:
    names.insert(0, "default")
```

Current skin from `read_raw_config().get("display", {}).get("skin", "default")`.

**Compose layout:**
```
SkinPickerOverlay (Vertical)
├── Static "  Skin"  (header, id="spo-header")
├── Static ""  (current label, id="spo-current", dim)
└── _OptionList  (id="spo-list", height: auto, max-height: 20)
    └── Option per skin name
```

**Live preview on arrow navigation:**

There is no `skin_vars_for(name)` helper. For live preview, pass a `Path`:

```python
from hermes_cli.config import get_hermes_home
skins_dir = get_hermes_home() / "skins"
skin_path = skins_dir / f"{name}.yaml"
if not skin_path.exists():
    skin_path = skins_dir / f"{name}.json"
if skin_path.exists():
    self.app.apply_skin(skin_path)
```

For "default", call `self.app.apply_skin({})` (empty dict resets to COMPONENT_VAR_DEFAULTS).

**Escape revert mechanism:**

On open, snapshot the current skin vars:
```python
tm = getattr(self.app, "_theme_manager", None)
self._original_css_vars = dict(getattr(tm, "_css_vars", {}))
self._original_component_vars = dict(getattr(tm, "_component_vars", {}))
```

On escape revert:
```python
combined = {**self._original_css_vars, "component_vars": self._original_component_vars}
self.app.apply_skin(combined)
```

**`apply_skin_by_name` does NOT exist on HermesApp.** The `/skin <name>` with args case must `return False` to fall through to the CLI agent (same pattern as `/model <name>`).

**`_handle_tui_command` wiring:**
```python
elif stripped == "/skin":
    self._dismiss_all_info_overlays()
    try:
        overlay = self.query_one(SkinPickerOverlay)
        overlay.refresh_data(self.cli)
        overlay.add_class("--visible")
        overlay.query_one("#spo-list").focus()
    except NoMatches:
        pass
    return True
# /skin <name> with args: return False (falls to CLI agent)
```

**Tests:**
13. `test_skin_picker_opens_on_bare_slash_skin`
14. `test_skin_picker_preselects_current_skin`
15. `test_skin_picker_arrow_applies_live_preview`
16. `test_skin_picker_escape_reverts_skin`
17. `test_skin_picker_enter_persists_skin`
18. `test_skin_with_name_arg_bypasses_picker`

---

## Phase 4 — `/yolo` toggle

### Widget: `YoloConfirmOverlay`

**File:** `hermes_cli/tui/overlays.py`

**Config key:** `approvals.mode` (str: `"manual"` | `"smart"` | `"off"`)

YOLO = `approvals.mode == "off"`. The runtime live state is tracked by `app.yolo_mode` reactive (bool), which is initialized from `os.environ.get("HERMES_YOLO_MODE") == "1"` at startup.

**Enable/Disable must update both:**
1. `app.yolo_mode` reactive (live effect: chevron CSS class update)
2. `os.environ["HERMES_YOLO_MODE"]` = `"1"` or `""` (live effect for CLI agent checks)
3. `approvals.mode` in config via `read_raw_config()` + `_set_nested` + `save_config()` (persistence)

**`_previous_mode` storage:** Store as instance attribute on the overlay. Set to the current `approvals.mode` when it's not `"off"` (so it's set on `refresh_data()` when YOLO is currently inactive). When YOLO is active, `_previous_mode` retains its last non-`"off"` value (default: `"manual"`).

**Compose layout:**
```
YoloConfirmOverlay (Vertical)
├── Static "  YOLO mode"  (header, id="yco-header")
├── Static ""  (state label, id="yco-state")  ← "ACTIVE ⚡" or "inactive"
├── Static ""  (description, id="yco-desc", dim)
│   "YOLO skips all tool approval prompts.\nAll tool calls run without confirmation."
└── _ButtonRow (Horizontal, id="yco-buttons")
    ├── Button "Enable"   (id="yco-enable",  variant="warning")  — hidden when active
    └── Button "Disable"  (id="yco-disable", variant="success")  — hidden when inactive
    └── Button "Cancel"   (id="yco-cancel",  variant="default")
```

**Behaviour:**
- On open: read `read_raw_config().get("approvals", {}).get("mode", "manual")`, show current state. Focus `Enable` or `Disable` as appropriate.
- `Enable` clicked: set `approvals.mode="off"` in config, set `os.environ["HERMES_YOLO_MODE"]="1"`, set `app.yolo_mode = True`. Flash `"⚡  YOLO mode enabled"`. Dismiss.
- `Disable` clicked: restore `_previous_mode` to config, set `os.environ["HERMES_YOLO_MODE"]=""`, set `app.yolo_mode = False`. Flash `"  YOLO mode disabled"`. Dismiss.
- `Cancel` / `Escape`: dismiss, no change.
- `/yolo` with no args: always open overlay.

**`_handle_tui_command` wiring:**
```python
elif stripped == "/yolo":
    self._dismiss_all_info_overlays()
    try:
        overlay = self.query_one(YoloConfirmOverlay)
        overlay.refresh_data(self.cli)
        overlay.add_class("--visible")
    except NoMatches:
        pass
    return True
```

**Tests:**
19. `test_yolo_overlay_opens_on_slash_yolo`
20. `test_yolo_overlay_shows_active_state`
21. `test_yolo_overlay_shows_inactive_state`
22. `test_yolo_enable_sets_approvals_off`
23. `test_yolo_disable_restores_previous_mode`
24. `test_yolo_cancel_no_change`
25. `test_yolo_escape_no_change`

---

## Phase 5 — `/verbose` radio

### Widget: `VerbosePickerOverlay`

**File:** `hermes_cli/tui/overlays.py`

**Config key:** `display.tool_progress` (str: `"off"` | `"new"` | `"all"` | `"verbose"`)

Default value: `"all"` (from config migration default).

Read current value via `read_raw_config().get("display", {}).get("tool_progress", "all")`.

There is **no** `app.tool_progress_mode` reactive. Config write only.

**Compose layout:**
```
VerbosePickerOverlay (Vertical)
├── Static "  Tool progress"  (header, id="vpo-header")
└── _OptionList  (id="vpo-list", height: auto, max-height: 6)
    ├── Option "off      — no streaming tool output"
    ├── Option "new      — stream output for new tools only"
    ├── Option "all      — stream all tool output"
    └── Option "verbose  — stream + expanded collapse thresholds"
```

**Behaviour:**
- On open: pre-select current mode row via `read_raw_config()`.
- `Enter` / click: persist via `read_raw_config()` + `_set_nested(cfg, "display.tool_progress", selected)` + `save_config(cfg)`. Flash `"  Tool progress → {mode}"`. Dismiss.
- Escape: dismiss, no change.
- `/verbose` always opens overlay.

**`_handle_tui_command` wiring:**
```python
elif stripped == "/verbose":
    self._dismiss_all_info_overlays()
    try:
        overlay = self.query_one(VerbosePickerOverlay)
        overlay.refresh_data(self.cli)
        overlay.add_class("--visible")
        overlay.query_one("#vpo-list").focus()
    except NoMatches:
        pass
    return True
```

**Tests:**
26. `test_verbose_picker_opens_on_slash_verbose`
27. `test_verbose_picker_preselects_current_mode`
28. `test_verbose_picker_enter_applies_and_dismisses`
29. `test_verbose_picker_escape_no_change`
30. `test_verbose_all_four_options_rendered`

---

## Compose registration (`app.py`)

In `HermesApp.compose()`, yield all 5 new overlays **inside the `if self._use_hermes_input:` block**, after the existing overlay yields and before the `with Horizontal(id="input-row"):` block:

```python
yield ModelPickerOverlay(id="model-picker-overlay")
yield ReasoningPickerOverlay(id="reasoning-picker-overlay")
yield SkinPickerOverlay(id="skin-picker-overlay")
yield YoloConfirmOverlay(id="yolo-confirm-overlay")
yield VerbosePickerOverlay(id="verbose-picker-overlay")
```

Add all 5 to `_dismiss_all_info_overlays()`:

```python
for cls in (HelpOverlay, UsageOverlay, CommandsOverlay, ModelOverlay, WorkspaceOverlay,
            SessionOverlay, _AGA,
            ModelPickerOverlay, ReasoningPickerOverlay, SkinPickerOverlay,
            YoloConfirmOverlay, VerbosePickerOverlay):
    try:
        self.query_one(cls).remove_class("--visible")
    except NoMatches:
        pass
```

Import the 5 new classes in `app.py`'s `from hermes_cli.tui.overlays import (...)` block.

---

## Test file layout

Single file: `tests/tui/test_config_picker_overlays.py`

**Test harness pattern** (matches existing overlay tests like `test_workspace_overlay.py`):

```python
from unittest.mock import MagicMock
from hermes_cli.tui.app import HermesApp

def _make_app() -> HermesApp:
    cli = MagicMock()
    cli.agent = None
    return HermesApp(cli=cli)
```

Use `async with app.run_test(size=(80, 30)) as pilot:` for each async test.

- Skin tests mock `ThemeManager.apply` to track calls (patch `hermes_cli.tui.theme_manager.ThemeManager.apply`)
- Reasoning level tests mock `HermesInput.action_submit` to capture injected command text
- Model tests mock `HermesInput.action_submit` similarly
- Yolo/verbose tests call `read_raw_config()` directly after action to verify config write

**Test isolation — critical:**

Config write tests (yolo, verbose, reasoning checkboxes) must mock `read_raw_config` and `save_config` to avoid writing to the real `~/.hermes/config.yaml`:

```python
from unittest.mock import patch, MagicMock

@pytest.mark.asyncio
async def test_verbose_picker_enter_applies_and_dismisses():
    app = _make_app()
    mock_cfg = {"display": {"tool_progress": "new"}}
    with patch("hermes_cli.tui.overlays.read_raw_config", return_value=mock_cfg), \
         patch("hermes_cli.tui.overlays.save_config") as mock_save:
        async with app.run_test(size=(80, 30)) as pilot:
            ...
            assert mock_save.called
```

Yolo tests that call `Enable`/`Disable` must restore `os.environ`:

```python
import os

@pytest.mark.asyncio
async def test_yolo_enable_sets_approvals_off(monkeypatch):
    monkeypatch.setenv("HERMES_YOLO_MODE", "")
    ...
```

Use `monkeypatch.setenv` / `monkeypatch.delenv` — pytest restores env automatically.

For model/reasoning tests that verify command injection, mock `HermesApp._handle_tui_command` rather than `HermesInput.action_submit` (submit clears `value` before calling `_handle_tui_command`; mocking `action_submit` prevents the dispatch chain). Alternative: read `app._last_submitted_text` if available, or inspect `HermesInput.value` before submit fires.

**Target total:** ~60 tests (30 core + ~30 edge-case variants per reviewer pass)

---

## Implementation order

1. Phase 5 (`/verbose`) — simplest, no external calls, pure config write
2. Phase 4 (`/yolo`) — confirmation pattern, tests state machine
3. Phase 2 (`/reasoning`) — buttons + checkboxes, tests live dispatch
4. Phase 1 (`/model`) — option list + data source wiring
5. Phase 3 (`/skin`) — live preview, escape-revert pattern

---

## Open questions — RESOLVED

**Q: Does `app._cli.switch_model(name)` exist?**  
A: No. There is no `_cli` attribute (it's `app.cli`) and no `switch_model` method. Model switching is done by injecting `/model <name>` back through `HermesInput.action_submit()`.

**Q: Does `ThemeManager` expose `available_skins()`?**  
A: No. Scan `get_hermes_home() / "skins"` for `.json`/`.yaml`/`.yml` files; prepend `"default"`.

**Q: Does `app._reasoning_level` reactive exist?**  
A: No. Track `_current_level` as an instance attribute on the overlay (default `"medium"`).

**Q: For `/reasoning` level dispatch: fire a non-turn agent call or update a config key?**  
A: Inject `/reasoning <level>` back through `HermesInput.action_submit()` so it goes through the normal CLI handler path. Do not add a new config key.
