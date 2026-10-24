# Tabbed Skin Picker Spec

**Status:** READY  
**Branch:** feat/textual-migration  
**Replaces:** `SkinPickerOverlay` in `hermes_cli/tui/overlays.py`

---

## Overview

Replace the current single-pane `SkinPickerOverlay` with a three-tab `TabbedSkinOverlay`:

```
┌──────────────────────────────────────────────────┐
│  [Skin ●]  [Syntax]  [Options]          Esc=close │
├──────────────────────────────────────────────────┤
│  (active tab content)                             │
└──────────────────────────────────────────────────┘
```

The key improvement: **syntax theme and per-user tweaks live independently of skin files** via a new `display.skin_overrides` dict in `config.yaml`. Selecting a skin no longer locks the syntax theme; the user can mix freely.

---

## Background: two separate syntax systems

The codebase has two parallel syntax coloring systems:

| System | Config key | Controls | Where read |
|---|---|---|---|
| `skin_engine.SkinConfig.syntax_scheme` | `syntax_scheme:` in skin YAML | ANSI/banner Rich output | `skin_engine.py` |
| `preview-syntax-theme` CSS var | `vars: preview-syntax-theme:` in skin YAML | Textual code block widgets (Pygments) | `response_flow.py`, `code_blocks.py`, `execute_code_block.py`, `preview_panel.py` |

Tab 2 of this overlay controls only `preview-syntax-theme` (the Textual/Pygments system). `syntax_scheme` (ANSI) is unrelated and untouched.

`preview-syntax-theme` is already in active use as a raw CSS var stored in `ThemeManager._css_vars`. It is NOT a component_var and does NOT need a COMPONENT_VAR_DEFAULTS entry or tcss declaration — it is Python-read-only.

---

## Invocation

- `/skin` (no args) → opens `TabbedSkinOverlay`, focused on **Tab 1**
- `/skin <name>` → direct apply, bypass overlay (unchanged)
- Tab-bar keyboard shortcuts work while overlay is visible (see §Keyboard)

---

## Tab 1 — Skin

Identical behaviour to current `SkinPickerOverlay`:

- Lists all `~/.hermes/skins/*.yaml` + `default`, alphabetical
- Arrow-key navigation live-previews skins via `app.apply_skin(skin_path)`
- Enter persists `display.skin` to `config.yaml` + flashes hint
- Escape reverts to original skin + closes overlay

**Snapshot on open**: capture `_css_vars` + `_component_vars` from `ThemeManager` for escape-revert (same as current `SkinPickerOverlay._original_css_vars/component_vars` pattern).

**After confirming a skin** (Enter), persist to config. No additional apply needed — `ThemeManager.load()` already called `_apply_overrides()` during arrow-key preview, so the active state already has overrides merged.

Tab indicator: bullet `●` on active tab label.

---

## Tab 2 — Syntax

Live-cycle the `preview-syntax-theme` CSS var independently of the active skin.

```
┌──────────────────────────────────────────────────┐
│  [Skin]  [Syntax ●]  [Options]          Esc=close │
├──────────────────────────────────────────────────┤
│  Syntax theme                                     │
│  Current: monokai                                 │
│  ────────────────────────────────────────────     │
│  ○ hermes          ● monokai                      │
│    dracula           one-dark                     │
│    github-dark       nord                         │
│    catppuccin        tokyo-night                  │
│    gruvbox           solarized-dark               │
│  ────────────────────────────────────────────     │
│  def fibonacci(n):                                │
│      if n <= 1:  # base case                      │
│          return n                                 │
│      return fibonacci(n-1) + fibonacci(n-2)       │
│                                                   │
│  result = [fibonacci(i) for i in range(10)]       │
│  print(f"sequence: {result}")  # [0,1,1,2,3...]   │
└──────────────────────────────────────────────────┘
```

### Code fixture

A 7-line Python snippet (keywords, string, f-string, comment, list-comp, number literal) rendered via `rich.syntax.Syntax(FIXTURE_CODE, "python", theme=name)` as a `Static` widget. Updates on every highlight event.

`FIXTURE_CODE` is a module-level constant in `overlays.py`.

### apply_skin call for live preview

Dict-based `apply_skin` calls use flat keys (not the nested `vars:` structure of skin files):

```python
# Correct — preview-syntax-theme lands in ThemeManager._css_vars
self.app.apply_skin({"preview-syntax-theme": name})

# WRONG — load_dict() does not unpack nested "vars:" key
self.app.apply_skin({"vars": {"preview-syntax-theme": name}})
```

### Behaviour

- Arrow nav → `app.apply_skin({"preview-syntax-theme": name})` called immediately (live preview)
- Enter → persists via `save_skin_override("vars.preview-syntax-theme", name)` + flash hint `Syntax → monokai`
- Escape → revert `preview-syntax-theme` to original value via `app.apply_skin({"preview-syntax-theme": original})`, close
- Original value snapshotted from `ThemeManager._css_vars.get("preview-syntax-theme", "monokai")` at open

### Schemes list

Sourced from `list(skin_engine.SYNTAX_SCHEMES.keys())` — single source of truth, no hardcoding in overlay.  
Current 10 schemes: `hermes`, `monokai`, `dracula`, `one-dark`, `github-dark`, `nord`, `catppuccin`, `tokyo-night`, `gruvbox`, `solarized-dark`

---

## Tab 3 — Options

A small form of per-user toggles. Each applies live and persists to `display.skin_overrides` on Enter.

```
┌──────────────────────────────────────────────────┐
│  [Skin]  [Syntax]  [Options ●]          Esc=close │
├──────────────────────────────────────────────────┤
│  Options                                          │
│                                                   │
│  Bold keywords   [✓ On ]  [ Off ]                 │
│  Cursor colour   [cream] [cyan ] [pink ] [amber]  │
│  Anim colour     [cyan ] [pink ] [green] [amber]  │
│  Spinner         [dots ] [pulse] [moon ] [grow ]  │
│                                                   │
│  Enter=apply  Esc=close                           │
└──────────────────────────────────────────────────┘
```

### Option A — Bold keywords

**CSS var:** `preview-syntax-bold` (`"true"` / `"false"`, default `"true"`)

This var lives in `ThemeManager._css_vars` (raw CSS vars layer), NOT in `_component_vars`. It is Python-read-only and does NOT require a COMPONENT_VAR_DEFAULTS entry or tcss declaration.

**Effect:** These three widget classes read `css_vars.get("preview-syntax-bold", "true")` in their skin-refresh callback. When `"false"`, strip bold/italic token modifiers before rendering via Pygments.

- `StreamingCodeBlock` and `ExecuteCodeBlock`: callback is `refresh_skin(css_vars)` (existing method name)
- `PreviewPanel`: callback is `refresh_theme()` (existing method name)

**New helper in `code_blocks.py`:**
```python
def _strip_bold(style_str: str) -> str:
    """Remove bold and italic modifiers from a Pygments style string."""
    return re.sub(r'\b(bold|italic|underline)\b\s*', '', style_str).strip()
```

Apply in the existing `refresh_skin(css_vars)` / `refresh_theme()` callback of each widget, immediately after reading the theme name:

```python
# In StreamingCodeBlock.refresh_skin(css_vars) and ExecuteCodeBlock.refresh_skin(css_vars):
theme = css_vars.get("preview-syntax-theme", self._pygments_theme)
if css_vars.get("preview-syntax-bold", "true") == "false":
    # re-highlight with bold stripped — handled by _strip_bold in the render path
    self._syntax_bold = False
else:
    self._syntax_bold = True
self._pygments_theme = theme
self.refresh()

# _strip_bold is applied during the actual render, not here — keeps the callback lean.
```

`_strip_bold` is called inside the token-style generation step of the render path, not in the callback itself.

**Persist:** `save_skin_override("vars.preview-syntax-bold", "false")`

### Option B — Cursor colour

**Component var:** `cursor-color` (already in `COMPONENT_VAR_DEFAULTS`, default `"#FFF8DC"`)

Note: `cursor-style` (block/line/underscore) is NOT implemented — `HermesInput` extends Textual's `TextArea` which does not expose `cursor_type` as a settable property in Textual 8.x. Cursor colour is the supported alternative.

Four preset buttons with hardcoded values: Cream `#FFF8DC`, Cyan `#00f0ff`, Pink `#ff2d95`, Amber `#ffab00`.

Sets `component_vars["cursor-color"]` live via `app.apply_skin({"component_vars": {"cursor-color": value}})`.

**Persist:** `save_skin_override("component_vars.cursor-color", value)`

### Option C — Animation colour

Four preset buttons with hardcoded values: Cyan `#00d7ff`, Pink `#ff2d95`, Green `#00ff41`, Amber `#ffab00`.

Sets `component_vars["drawille-canvas-color"]` live via `app.apply_skin({"component_vars": {"drawille-canvas-color": value}})`.

**Persist:** `save_skin_override("component_vars.drawille-canvas-color", value)`

### Option D — Spinner style

Four hardcoded preset buttons: `dots`, `pulse`, `moon`, `grow`. (No `SPINNER_STYLES` constant in `skin_engine.py` — use hardcoded list in overlay. If more styles are added later, the overlay can be extended.)

Sets config key `display.spinner_style` directly (this key already exists in config DEFAULTS at `config.py` line ~429). The override is persisted directly to `display.spinner_style`, NOT nested under `skin_overrides`.

**Persist:** `_cfg_set_nested(cfg, "display.spinner_style", style)` + `_cfg_save_config(cfg)`

Note: spinner style is not part of the skin system — it's a standalone display preference. It does not participate in the `skin_overrides` merge.

---

## Override persistence layer

New config key: `display.skin_overrides` — a dict merged on top of every skin load.

### Config schema addition (config.py DEFAULTS)

Add to `DEFAULT_CONFIG["display"]` immediately after the `"skin": "default"` entry:

```python
# In hermes_cli/config.py, inside DEFAULT_CONFIG["display"]:
"skin": "default",
"skin_overrides": {      # ← add this
    "vars": {},
    "component_vars": {},
},
```

This ensures `read_skin_overrides()` can also be used to validate structure on upgrade, and aligns with every other config section's pattern of declaring defaults explicitly.

### Structure in config.yaml (user-facing)

```yaml
display:
  skin: matrix
  spinner_style: pulse        # standalone, not under skin_overrides
  skin_overrides:
    vars:
      preview-syntax-theme: dracula
      preview-syntax-bold: "false"
    component_vars:
      cursor-style: line
      drawille-canvas-color: "#ff2d95"
```

### New helpers (add to `config.py`)

Both `overlays.py` and `theme_manager.py` already import from `config.py`, so this is the correct shared location — no new module needed, no circular import risk.

Actual import pattern from `overlays.py` (lines 24–28) — use these exact names:
```python
from hermes_cli.config import (
    _set_nested as _cfg_set_nested,        # private
    read_raw_config as _cfg_read_raw_config,  # public, no underscore prefix
    save_config as _cfg_save_config,          # public, no underscore prefix
)
```

New public helpers to add to `config.py`:
```python
def read_skin_overrides() -> dict:
    """Read display.skin_overrides from config; return {} if absent."""
    cfg = read_raw_config()                   # public function — no underscore
    return cfg.get("display", {}).get("skin_overrides", {})

def save_skin_override(key_path: str, value: str) -> None:
    """Persist a nested key into display.skin_overrides.

    key_path: dot-separated e.g. "vars.preview-syntax-theme"
    Not thread-safe — caller must serialize calls (acceptable: UI is single-threaded).
    """
    cfg = read_raw_config()                   # public function — no underscore
    overrides = cfg.setdefault("display", {}).setdefault("skin_overrides", {})
    _set_nested(overrides, key_path, value)   # private — already imported in config.py
    _set_nested(cfg, "display.skin_overrides", overrides)
    save_config(cfg)                          # public function — no underscore
```

Import in `overlays.py` and `theme_manager.py`:
```python
from hermes_cli.config import read_skin_overrides, save_skin_override
```

### ThemeManager additions

**New method `_apply_overrides(overrides: dict) -> None`** on `ThemeManager`:

```python
def _apply_overrides(self, overrides: dict) -> None:
    """Merge skin_overrides on top of currently loaded skin vars."""
    self._css_vars.update(overrides.get("vars", {}))
    self._component_vars.update(overrides.get("component_vars", {}))
```

Called at the END of `load()` ONLY — **not** in `load_dict()`:

```python
# In ThemeManager.load(), after successful _load_path():
from hermes_cli.config import read_skin_overrides
self._apply_overrides(read_skin_overrides())
# HermesApp.apply_skin(Path) then calls self._theme_manager.apply()
```

**Why not `load_dict()`?** Dict-based `apply_skin()` calls are used for live overlay preview (e.g. `apply_skin({"preview-syntax-theme": "dracula"})` during Tab 2 arrow-key navigation). If `_apply_overrides()` ran inside `load_dict()`, a persisted `preview-syntax-theme` override would immediately overwrite the live preview value, making Tab 2 non-functional. Dict-based loads are transient; override merging happens only on full skin file loads.

After Tab 1 Enter (skin switch), the overlay only persists `display.skin` to config and flashes a hint — no additional apply call. The skin state is already correct: arrow-key preview triggered `apply_skin(path)` → `load()` → `_apply_overrides()`, so overrides are already merged. `_apply_override_dict()` is NOT called on Tab 1 Enter.

**Tab confirm independence:** Each tab's Enter persists only that tab's setting. Tab 2 Enter persists only `preview-syntax-theme`; it does NOT confirm any Tab 1 preview skin. If the user previewed skins in Tab 1 but never pressed Enter there, then moved to Tab 2 and pressed Enter, the live state still reflects the Tab 1 preview — but it is not persisted. Pressing Escape after Tab 2 Enter reverts the live theme state to the open-time snapshot while the Tab 2 config change stays persisted.

### App startup flow

At startup `HermesApp` calls `apply_skin(skin_path)` → `ThemeManager.load([skin_path])` → `_apply_overrides()` merges `skin_overrides` on top → `apply()`. Overrides are automatically active from first frame.

### Helper for overlay — apply override dict without full reload

The overlay can call `_apply_override_dict()` on the app to apply the in-memory override dict live without reloading the skin from disk:

```python
def _apply_override_dict(self, overrides: dict) -> None:
    tm = self._theme_manager
    tm._apply_overrides(overrides)
    tm.apply()
```

---

## Escape revert semantics

**Escape reverts ALL previewed changes from ALL tabs back to the state captured at overlay open**, regardless of which tabs were visited or whether any tab's Enter was pressed.

Snapshot captured at `show_overlay()` / `refresh_data()` call:
- `_snap_css_vars: dict[str, str]` = `{k: v for k, v in tm._css_vars.items() if k != "component_vars"}` — strip the `"component_vars"` key if present (it can appear in `_css_vars` when `apply_skin(dict)` is called with a `"component_vars"` key, since `load_dict()` extracts it but a prior partial dict call may have left traces). Stripping prevents dict-merge collision in `action_dismiss()` where we reconstruct `combined["component_vars"] = _snap_component_vars`.
- `_snap_component_vars: dict[str, str]` = copy of `ThemeManager._component_vars`
- `_snap_skin_name: str` = current skin from config

Tab-local Enter does NOT close the overlay — it persists only that tab's change to config and reflects it in the overlay state. The user must press Escape to close (which reverts in-session previews) or navigate away; the persisted config change remains even after revert.

To revert on Escape (safe: no dict-merge collision because `"component_vars"` is stripped during snapshot):
```python
def action_dismiss(self) -> None:
    combined = dict(self._snap_css_vars)   # already excludes "component_vars" key
    combined["component_vars"] = self._snap_component_vars
    self.app.apply_skin(combined)
    super().action_dismiss()
```

---

## Keyboard navigation

| Key | Action |
|---|---|
| `Tab` | Next tab (priority=True binding) |
| `Shift+Tab` | Prev tab (priority=True binding) |
| `1` `2` `3` | Jump to tab by index (priority=True) |
| `↑` `↓` | Navigate list / options in active tab |
| `Enter` | Confirm / persist active tab's selection |
| `Escape` | Revert ALL previewed changes + close (priority=True) |
| `Space` | Toggle option (Options tab button groups) |

All tab-level bindings use `priority=True` to avoid conflicts with `OptionList` and `HermesInput` key handling. The `[` and `]` aliases proposed in the initial design are dropped — they conflict with markdown input and OptionList option characters.

---

## Implementation plan

### Phase A — TabbedSkinOverlay skeleton (Tab 1 + Tab 2)

1. New `TabbedSkinOverlay` widget in `overlays.py`
   - Tab bar: `Static` with Rich markup for active tab (e.g. `[bold]Skin[/bold]` vs `Skin`)
   - `_active_tab: int = 0`; tab content sections toggled `display: none` / `display: block`
   - Snapshot `_snap_*` fields captured in `refresh_data()`
2. Tab 1 pane: copy existing `SkinPickerOverlay` logic into `_tab1_*` methods
3. Tab 2 pane: `OptionList` of scheme names + `Static` fixture below
   - `on_highlight` → `app.apply_skin({"preview-syntax-theme": name})`
   - Fixture `Static` re-rendered with `rich.syntax.Syntax(FIXTURE_CODE, "python", theme=name)`
4. Escape revert: restore `_snap_*` snapshot across both tabs
5. Wire `app.py` to yield `TabbedSkinOverlay` instead of `SkinPickerOverlay`
6. `_app_commands.py` `_cmd_skin`: opens `TabbedSkinOverlay`
7. Module-level alias: `SkinPickerOverlay = TabbedSkinOverlay`

### Phase B — Override layer

8. Add `skin_overrides` key to config DEFAULTS in `config.py`
9. Add `read_skin_overrides()` + `save_skin_override()` to `config.py` (already imported by both `overlays.py` and `theme_manager.py` — no new module, no circular risk)
10. Add `ThemeManager._apply_overrides()` method; call in `load()` ONLY (not in `load_dict()`)
11. Add `HermesApp._apply_override_dict()` convenience method
12. Tab 1 Enter: persist skin, then re-apply overrides via `_apply_override_dict()`
13. Tab 2 Enter: persist `preview-syntax-theme` override, flash hint

### Phase C — Options tab

14. Add `_strip_bold(style_str: str) -> str` helper in `code_blocks.py`
15. Add `preview-syntax-bold` reading in `StreamingCodeBlock`, `ExecuteCodeBlock`, `PreviewPanel`
16. Options tab form: 4 button-group rows with live apply + config persist on Enter
17. Option D (spinner): persist directly to `display.spinner_style`, not to `skin_overrides`
18. No `cursor-style` component_var needed — Option B uses existing `cursor-color`

---

## Test IDs

### Phase A

| ID | Description |
|---|---|
| T-TSO-01 | `TabbedSkinOverlay` mounts with 3 tab labels in tab bar |
| T-TSO-02 | `Tab` key cycles active tab 1→2→3→1 |
| T-TSO-03 | `1` / `2` / `3` keys jump directly to respective tab |
| T-TSO-04 | Tab 1 OptionList populated with skin names including `default` |
| T-TSO-05 | Tab 1 highlight fires `apply_skin(skin_path)` |
| T-TSO-06 | Tab 1 Enter persists `display.skin` to config + flashes hint |
| T-TSO-07 | Escape from Tab 1 reverts to snapshot skin |
| T-TSO-08 | Tab 2 OptionList populated from `list(SYNTAX_SCHEMES.keys())` |
| T-TSO-09 | Tab 2 highlight fires `apply_skin({"preview-syntax-theme": name})` (flat dict, not nested) |
| T-TSO-10 | Tab 2 code fixture Static is present and non-empty on mount |
| T-TSO-11 | Tab 2 highlight updates fixture Static content with new Pygments render |
| T-TSO-12 | Escape from Tab 2 reverts `preview-syntax-theme` to snapshot value |
| T-TSO-13 | Escape after visiting Tab 1 AND Tab 2 reverts both to open-time snapshot |
| T-TSO-14 | `SkinPickerOverlay` module alias resolves to `TabbedSkinOverlay` |
| T-TSO-15 | `Tab` key fires tab-switch even when inner `OptionList` has focus (priority=True) |

### Phase B

| ID | Description |
|---|---|
| T-OVR-01 | `read_skin_overrides` returns `{}` when `skin_overrides` key absent |
| T-OVR-02 | `save_skin_override("vars.preview-syntax-theme", "nord")` writes nested key correctly |
| T-OVR-03 | `save_skin_override("component_vars.cursor-style", "line")` writes nested key correctly |
| T-OVR-04 | `ThemeManager._apply_overrides` merges `overrides["vars"]` into `_css_vars` |
| T-OVR-05 | `ThemeManager._apply_overrides` merges `overrides["component_vars"]` into `_component_vars` |
| T-OVR-06 | `ThemeManager.load()` calls `_apply_overrides()` after base skin load |
| T-OVR-06b | `ThemeManager.load_dict()` does NOT call `_apply_overrides()` (preserves live preview) |
| T-OVR-07 | Switching skins (Tab 1 Enter) re-applies overrides on top of new skin |
| T-OVR-08 | Tab 2 Enter persists override + flashes hint; config reload shows key persisted |
| T-OVR-09 | App restart with persisted `skin_overrides` in config applies overrides on first frame |

### Phase C

| ID | Description |
|---|---|
| T-OPT-01 | Options tab renders 4 labeled option rows |
| T-OPT-02 | Bold Off button → `apply_skin({"preview-syntax-bold": "false"})` called |
| T-OPT-03 | `preview-syntax-bold == "false"` → `StreamingCodeBlock._strip_bold` applied |
| T-OPT-04 | `preview-syntax-bold == "false"` → `ExecuteCodeBlock._strip_bold` applied |
| T-OPT-05 | `_strip_bold("bold #ff0000")` → `"#ff0000"` |
| T-OPT-06 | Cursor Pink button → `app.apply_skin({"component_vars": {"cursor-color": "#ff2d95"}})` |
| T-OPT-07 | Cursor colour applies live (component_vars["cursor-color"] updated) |
| T-OPT-08 | Cursor colour persists to `skin_overrides.component_vars.cursor-color` |
| T-OPT-09 | Anim Pink button → `drawille-canvas-color == "#ff2d95"` in component_vars |
| T-OPT-10 | Anim colour persists to `skin_overrides.component_vars.drawille-canvas-color` |
| T-OPT-11 | Spinner `pulse` button → persists to `display.spinner_style` (NOT under `skin_overrides`) |
| T-OPT-12 | Escape from Options tab reverts all previewed option changes to open-time snapshot |

---

## Notes

- `preview-syntax-bold` is a Python-read-only CSS var. It does NOT need a `COMPONENT_VAR_DEFAULTS` entry, a tcss declaration, or any Textual CSS wiring — code block widgets read it directly from `ThemeManager._css_vars` (or `app.get_css_variables()`).
- Option B uses existing `cursor-color` component_var (already in `COMPONENT_VAR_DEFAULTS`). `cursor_type` shape control is not available on Textual 8.x `TextArea` — do not attempt to add `cursor-style`.
- The code fixture string is a module-level constant in `overlays.py`, not user-configurable.
- Tab bar uses Rich markup in a `Static`, not Textual `TabbedContent`, to avoid nested focus complexity and keep the overlay lightweight.
- `[` and `]` aliases for tab switching are omitted — conflict risk with markdown input and OptionList.
- `ThemeManager` imports from `config.py`, not `overlays.py`. No circular import. Helpers go in `config.py`.
- `save_skin_override()` is not thread-safe (read-modify-write without lock). Acceptable because all Tab 3 interactions are single-threaded UI events; document in docstring.
- `apply_skin()` in `HermesApp` already accepts both `Path` and `dict` arguments (`def apply_skin(self, skin_vars: dict | Path)`). No signature change needed.
- Snapshot capture and revert are not lock-protected. Acceptable: the UI event loop is single-threaded and no background tasks modify ThemeManager state.
- `_apply_override_dict()` helper exists for use by Tab 3 live previews and any future call site that needs to re-merge overrides without a full disk load. It is NOT called on Tab 1 Enter (overrides already applied by `load()`).
- Snapshot strips `"component_vars"` key from `_css_vars` capture — prevents dict-merge collision in `action_dismiss`.
