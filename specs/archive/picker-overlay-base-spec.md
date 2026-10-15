# Picker Overlay Base Class — Feature Spec

**Branch:** `feat/textual-migration`  
**File target:** `hermes_cli/tui/overlays.py`  
**Date:** 2026-04-21

---

## Overview

Five config-picker overlays — `VerbosePickerOverlay`, `ModelPickerOverlay`,
`SkinPickerOverlay`, `YoloConfirmOverlay`, and `ReasoningPickerOverlay` — each
independently implement a similar scaffold:

- An accent-coloured title header
- A choice widget (OptionList or Buttons) with arrow-key navigation
- A `● current` marker pre-selecting the active value on open
- Esc → dismiss + restore focus to `HermesInput`
- Enter → confirm selection → write to config + dismiss
- Near-identical `DEFAULT_CSS` blocks (layer/dock/display/height/padding/border)

Three of these (`VerbosePickerOverlay`, `ModelPickerOverlay`, `SkinPickerOverlay`)
follow an `OptionList`-based pattern.  The duplicated scaffold is ~80 lines of
copy-pasted code.  This spec introduces a `PickerOverlay` base class that owns the
scaffold so each subclass provides only its domain-specific choices and confirmation
logic.

`YoloConfirmOverlay` is **structurally different** (Buttons, not an OptionList; three
actions one of which is Cancel; env-var side-effects) and does **not** fit the picker
pattern.  It remains a standalone class.  See §3.4 for the rationale.

`ReasoningPickerOverlay` is also **structurally different** (Button-strip levels plus
two independent Checkboxes).  It remains a standalone class.  See §3.5 for the
rationale.

---

## 1  Current State

### 1.1  Shared boilerplate duplicated across classes

| Class | Title widget | Choice widget | On-confirm | Config key | Migrates to `PickerOverlay`? |
|---|---|---|---|---|---|
| `VerbosePickerOverlay` | `Static` `#vpo-header` | `OptionList` `#vpo-list` | inline in `on_confirm` | `display.tool_progress` | **Yes** |
| `ModelPickerOverlay` | `Static` `#mpo-header` | `OptionList` `#mpo-list` | inline in `on_confirm` | via `/model <name>` command | **Yes** |
| `SkinPickerOverlay` | `Static` `#spo-header` | `OptionList` `#spo-list` | `_confirm_skin` | `display.skin` | **Yes** |
| `YoloConfirmOverlay` | `Static` `#yco-header` | `Horizontal` Buttons | `_set_yolo(True/False)` | `approvals.mode` + env var | **No — §3.4** |
| `ReasoningPickerOverlay` | `Static` `#rpo-header` | `Horizontal` Buttons | `_inject_level_command` | via `/reasoning <level>` command | **No — §3.5** |

The three OptionList-based classes (`VerbosePickerOverlay`, `ModelPickerOverlay`,
`SkinPickerOverlay`) additionally duplicate:
- `on_option_list_option_selected` parsing `<prefix>-opt-<value>` from option ID

All five classes duplicate:
- `BINDINGS = [Binding("escape", "dismiss", priority=True)]`
- `DEFAULT_CSS` block (layer/dock/display/max-height/width/margin/padding/background/border are near-identical)
- `action_dismiss` calling `_dismiss_overlay_and_focus_input(self)`

### 1.2  Existing open call sites in `_app_commands.py`

Every overlay is opened by `query_one(<ClassName>)` — the concrete subclass name:

```python
overlay = self.query_one(VerbosePickerOverlay)
overlay = self.query_one(YoloConfirmOverlay)
overlay = self.query_one(ReasoningPickerOverlay)
overlay = self.query_one(SkinPickerOverlay)
overlay = self.query_one(ModelPickerOverlay)
```

These **must not change** after refactoring.  All five names must remain importable
from `hermes_cli.tui.overlays` and usable as `query_one` type arguments.

### 1.3  Focus-restoration helper

The module-level function `_dismiss_overlay_and_focus_input(overlay)` already
centralises the dismiss-and-focus pattern.  The base class will call this internally.

---

## 2  Base Class Design

### 2.1  `PickerOverlay` — abstract base

```python
class PickerOverlay(Widget):
    """Abstract base for single-selection config-picker overlays.

    Subclasses must provide:
      - title        : str         — shown at top in accent colour
      - choices      : list[tuple[str, str]]   — (value, display_label) pairs
      - current_value: str         — value pre-selected on open
      - on_confirm(value: str) -> None   — called when user selects an item

    Optionally override:
      - on_highlight(value: str) -> None — called on arrow-key navigation (live preview)
      - refresh_data(cli) -> None        — populate choices / sync from config before open
    """

    # --- Subclass interface ---
    title: str = ""
    choices: list[tuple[str, str]] = []
    current_value: str = ""

    def on_confirm(self, value: str) -> None:
        """Called when user presses Enter on an item. Must be overridden.

        Note: this is NOT decorated with @abstractmethod (no ABC import) to avoid
        requiring the ABC metaclass in Textual widgets.  Enforcement is runtime-only:
        a subclass that forgets to override will raise NotImplementedError only when
        the user actually presses Enter.
        """
        raise NotImplementedError

    def on_highlight(self, value: str) -> None:
        """Called when arrow-key focus changes. No-op in base; override for live preview."""

    def refresh_data(self, cli: object) -> None:
        """Sync choices and current_value from config before the overlay opens.

        Base implementation calls _render_options() to repaint the OptionList.
        Subclasses must call super().refresh_data(cli) AFTER updating self.choices
        and self.current_value to get the repaint.  Alternatively they may call
        self._render_options() directly at the end of their override.
        """
        self._render_options()

    # --- Base implementation ---

    # Each subclass manually declares _css_prefix to match its existing widget IDs
    # (e.g. "vpo" for VerbosePickerOverlay).  This is NOT auto-derived from the class
    # name — it must be set explicitly.  Each subclass thereby keeps its own stable
    # widget IDs so existing test selectors and _app_commands focus calls remain valid.
    _css_prefix: str = "picker"

    DEFAULT_CSS = """
    PickerOverlay {
        layer: overlay;
        dock: top;
        display: none;
        height: auto;
        max-height: 14;
        width: 1fr;
        max-width: 80;
        margin: 1 2;
        padding: 1 2;
        background: $surface;
        border: tall $primary 15%;
    }
    PickerOverlay.--visible { display: block; }
    PickerOverlay > .picker-header { color: $accent; }
    """

    BINDINGS = [Binding("escape", "dismiss", priority=True)]

    def compose(self) -> ComposeResult:
        yield Static(f"  {self.title}", classes="picker-header",
                     id=f"{self._css_prefix}-header")
        yield OptionList(id=f"{self._css_prefix}-list")

    def on_mount(self) -> None:
        self._render_options()

    def _render_options(self) -> None:
        """Rebuild the OptionList from self.choices and self.current_value."""
        try:
            ol = self.query_one(f"#{self._css_prefix}-list", OptionList)
        except NoMatches:
            return
        ol.clear_options()
        for value, label in self.choices:
            marker = "● " if value == self.current_value else "  "
            ol.add_option(Option(f"{marker}{label}",
                                 id=f"{self._css_prefix}-opt-{value}"))
        # Pre-select highlighted row
        values = [v for v, _ in self.choices]
        if self.current_value in values:
            ol.highlighted = values.index(self.current_value)

    def on_option_list_option_highlighted(
            self, event: OptionList.OptionHighlighted) -> None:
        event.stop()
        prefix = f"{self._css_prefix}-opt-"
        opt_id = event.option_id or ""
        if opt_id.startswith(prefix):
            self.on_highlight(opt_id[len(prefix):])

    def on_option_list_option_selected(
            self, event: OptionList.OptionSelected) -> None:
        event.stop()
        prefix = f"{self._css_prefix}-opt-"
        opt_id = event.option_id or ""
        if opt_id.startswith(prefix):
            self.on_confirm(opt_id[len(prefix):])

    def action_dismiss(self) -> None:
        _dismiss_overlay_and_focus_input(self)
```

### 2.2  `refresh_data` contract

`_app_commands.py` calls `overlay.refresh_data(self.cli)` before making the overlay
visible.  The base `refresh_data` body calls `self._render_options()` — so the
OptionList is always repainted after any subclass override that ends with
`super().refresh_data(cli)`.

Subclasses **must** follow this sequence:
1. Update `self.choices` (instance attribute — see §2.5) and `self.current_value`.
2. Call `super().refresh_data(cli)` which triggers `_render_options()`.

**Do not** call `_render_options()` manually before calling `super()` — the call in
the base is sufficient and avoids a double repaint.

### 2.3  CSS prefix strategy

Each subclass declares a class-level `_css_prefix` that matches its existing widget
IDs:

| Subclass | `_css_prefix` | List widget ID | Header widget ID |
|---|---|---|---|
| `VerbosePickerOverlay` | `"vpo"` | `#vpo-list` | `#vpo-header` |
| `ModelPickerOverlay` | `"mpo"` | `#mpo-list` | `#mpo-header` |
| `SkinPickerOverlay` | `"spo"` | `#spo-list` | `#spo-header` |

This preserves all existing `_app_commands.py` focus calls such as:
```python
overlay.query_one("#vpo-list").focus()
overlay.query_one("#mpo-list").focus()
overlay.query_one("#spo-list").focus()
```
No changes to `_app_commands.py` are required.

### 2.4  `on_confirm` dismissal responsibility

`on_confirm` is a selection handler, not a dismiss handler.  However, each concrete
subclass is responsible for dismissing the overlay after a successful selection.  The
recommended pattern (as used by `VerbosePickerOverlay` and `ModelPickerOverlay`) is to
call `_dismiss_overlay_and_focus_input(self)` at the end of `on_confirm`.

`SkinPickerOverlay` delegates to `_confirm_skin(value)` which itself calls
`_dismiss_overlay_and_focus_input(self)` — the dismissal still happens, just one
call-level deeper.  Both patterns are valid.

The base class `action_dismiss` (Esc) is **separate** from the `on_confirm` path and
is inherited by all subclasses.  Subclasses that need to perform pre-dismiss cleanup
(e.g. `SkinPickerOverlay` reverting skin) **override** `action_dismiss` and call
`super().action_dismiss()` at the end.

### 2.5  Mutable class-level `choices` gotcha

`choices: list[tuple[str, str]] = []` is a class variable.  Subclasses that declare
**static** choices (like `VerbosePickerOverlay`) can set this at class level safely —
all instances share the same constant list.

Subclasses that **compute** choices dynamically in `refresh_data` (like
`ModelPickerOverlay` and `SkinPickerOverlay`) **must** assign to `self.choices` (an
instance attribute), not mutate `cls.choices`.  Mutating the class list would affect
every future instance in the process.

```python
def refresh_data(self, cli: object) -> None:
    # CORRECT — creates an instance attribute that shadows the class variable
    self.choices = [(m, m) for m in discovered_models]
    self.current_value = current
    super().refresh_data(cli)
```

### 2.6  `DEFAULT_CSS` inheritance

`PickerOverlay.DEFAULT_CSS` defines the common scaffold.  Each subclass still declares
its own `DEFAULT_CSS` for subclass-specific rules (e.g. header colour, extra
containers).  Textual merges `DEFAULT_CSS` from all ancestors, so the base rules are
always present.  The subclass `DEFAULT_CSS` must **not** re-declare the common rules
(layer, dock, display, etc.) — only subclass-specific additions.

---

## 3  Subclass Changes

### 3.1  `VerbosePickerOverlay`

**Fits the picker pattern: yes.**

Changes:
- Inherit from `PickerOverlay` instead of `Widget`
- Set `_css_prefix = "vpo"`, `title = "Tool progress"`
- Remove duplicated `DEFAULT_CSS` common scaffold; the subclass `DEFAULT_CSS` keeps only
  subclass-specific overrides (e.g. `max-height: 12`).  **Do not re-add**
  `#vpo-header { color: $accent; }` — the base class already applies `$accent` via the
  `.picker-header` CSS class selector.
- Remove duplicated `BINDINGS`, `action_dismiss`, `on_option_list_option_selected`
- Populate `choices` and `current_value` inside `refresh_data` then call
  `super().refresh_data(cli)` to trigger `_render_options()`
- `on_confirm(value)` → inline the config-write + flash-hint + dismiss logic (previously split across `_apply_and_dismiss`; now lives directly in `on_confirm`)

```python
class VerbosePickerOverlay(PickerOverlay):
    _css_prefix = "vpo"
    title = "Tool progress"
    choices = [
        ("off",     "off      — no streaming tool output"),
        ("new",     "new      — stream output for new tools only"),
        ("all",     "all      — stream all tool output"),
        ("verbose", "verbose  — stream + expanded collapse thresholds"),
    ]

    def refresh_data(self, cli: object) -> None:
        cfg = _cfg_read_raw_config()
        self.current_value = cfg.get("display", {}).get("tool_progress", "all")
        super().refresh_data(cli)

    def on_confirm(self, value: str) -> None:
        try:
            cfg = _cfg_read_raw_config()
            _cfg_set_nested(cfg, "display.tool_progress", value)
            _cfg_save_config(cfg)
        except Exception:
            pass
        try:
            self.app._flash_hint(f"  Tool progress → {value}", 2.0)
        except Exception:
            pass
        _dismiss_overlay_and_focus_input(self)
```

**Lines removed:** ~35 (duplicate CSS, BINDINGS, action_dismiss, compose, on_option_list_option_selected)

### 3.2  `ModelPickerOverlay`

**Fits the picker pattern: yes** (not in the original brief but is a natural candidate).

Changes mirror §3.1.  `refresh_data` builds `self.choices` from `cfg["models"]` keys
and sets `self.current_value` from the agent's active model.  `on_confirm` injects
`/model <name>` via `HermesInput.action_submit()`.

The `#mpo-current` `Static` ("Current: …") is a subclass-specific widget that appears
between the header and the OptionList.  Because generator-based `compose()` cannot
insert widgets in the middle of a `super().compose()` sequence, the subclass must
**override `compose()` fully** rather than delegating to `super()`:

```python
def compose(self) -> ComposeResult:
    # Override fully — use literal IDs to match existing call sites exactly.
    # _css_prefix is still used by _render_options / event handlers; the IDs
    # in compose must match _css_prefix or be kept in sync manually.
    yield Static(f"  {self.title}", classes="picker-header", id="mpo-header")
    yield Static("", id="mpo-current")
    yield OptionList(id="mpo-list")
```

The `refresh_data` override updates `#mpo-current` after building `self.choices`:

```python
def refresh_data(self, cli: object) -> None:
    models = list(_cfg_read_raw_config().get("models", {}).keys())
    current = (getattr(getattr(cli, "agent", None), "model", None)
               or getattr(cli, "model", None) or "unknown")
    if current and current not in models:
        models.insert(0, current)
    self.choices = [(m, m) for m in models]
    self.current_value = current
    try:
        self.query_one("#mpo-current", Static).update(f"Current: {current}")
    except NoMatches:
        pass
    super().refresh_data(cli)   # calls _render_options()
```

The `on_confirm` override injects `/model <name>` via `HermesInput.action_submit()`,
then flashes a hint and calls `_dismiss_overlay_and_focus_input(self)`.  (This logic
was previously held in a private `_select_model` helper; it now lives directly in
`on_confirm`.)

### 3.3  `SkinPickerOverlay`

**Fits the picker pattern: yes, with one extra hook.**

`SkinPickerOverlay` overrides `on_highlight(value)` for live preview and `action_dismiss`
to revert the skin on Escape.  The base class already calls `on_highlight` on every
`OptionList.OptionHighlighted` event, so no structural change is needed — just the override.

`SkinPickerOverlay` requires an `__init__` to initialise three instance variables used
by `action_dismiss` and `refresh_data`:

```python
def __init__(self, **kwargs: object) -> None:
    super().__init__(**kwargs)
    self._original_skin: str = "default"
    self._original_css_vars: dict[str, str] = {}
    self._original_component_vars: dict[str, str] = {}
```

Like `ModelPickerOverlay`, `SkinPickerOverlay` has a `#spo-current` "Current: …"
`Static` that sits between the header and the OptionList.  It must override `compose()`
fully (same pattern as §3.2) rather than calling `super().compose()`:

```python
def compose(self) -> ComposeResult:
    yield Static(f"  {self.title}", classes="picker-header", id="spo-header")
    yield Static("", id="spo-current")
    yield OptionList(id="spo-list")
```

Full method sketch:

```python
class SkinPickerOverlay(PickerOverlay):
    _css_prefix = "spo"
    title = "Skin"

    def __init__(self, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._original_skin: str = "default"
        self._original_css_vars: dict[str, str] = {}
        self._original_component_vars: dict[str, str] = {}

    def compose(self) -> ComposeResult:
        yield Static(f"  {self.title}", classes="picker-header", id="spo-header")
        yield Static("", id="spo-current")
        yield OptionList(id="spo-list")

    def on_highlight(self, value: str) -> None:
        self._apply_skin_preview(value)

    def action_dismiss(self) -> None:
        """Revert to original skin on Escape before base dismissal."""
        combined = {
            **self._original_css_vars,
            "component_vars": self._original_component_vars,
        }
        try:
            self.app.apply_skin(combined)
        except Exception:
            pass
        super().action_dismiss()   # calls _dismiss_overlay_and_focus_input

    def on_confirm(self, value: str) -> None:
        # _confirm_skin() persists to config, flashes hint, and calls
        # _dismiss_overlay_and_focus_input(self) — dismissal happens inside _confirm_skin.
        self._confirm_skin(value)
```

The `action_dismiss` override calls `super().action_dismiss()` after reverting the skin.
The base `action_dismiss` calls `_dismiss_overlay_and_focus_input` which calls
`remove_class("--visible")` — idempotent, so no double-dismiss risk.

### 3.4  `YoloConfirmOverlay` — does NOT subclass `PickerOverlay`

**Rationale:**

| Criterion | `PickerOverlay` pattern | `YoloConfirmOverlay` |
|---|---|---|
| Choice widget | `OptionList` with arrow nav | Three `Button` widgets |
| Selection model | single value from list | tri-state (Enable / Disable / Cancel) |
| Confirmation | `on_confirm(value: str)` | Two distinct actions: `_set_yolo(True/False)` |
| On dismiss | restore focus | restore focus |
| Side-effects | config write | config + `os.environ` + `app.yolo_mode` reactive |
| Cancel action | Esc only | explicit Cancel button + Esc |

Forcing `YoloConfirmOverlay` into the `PickerOverlay` pattern would require special-
casing Cancel, env-var mutation, and the reactive update — all of which would leak
into the base class.  The class is also the only one using a `Horizontal` button row
and a `#yco-state` status line.  It remains a standalone `Widget` subclass with no
changes.

### 3.5  `ReasoningPickerOverlay` — partial fit; stays standalone

**Rationale:**

`ReasoningPickerOverlay` has two structural elements that do not map to `PickerOverlay`:

1. **Level choices are rendered as Buttons** in a `Horizontal`, not as an `OptionList`.
   Arrow-key navigation highlights buttons by variant, not by OptionList index.

2. **Two `Checkbox` widgets** (`#rpo-show`, `#rpo-rich`) are additional controls that
   persist `display.show_reasoning` and `display.rich_reasoning` independently of any
   level selection.  They are not dismissal choices — the user can toggle them and then
   press Esc without selecting a level.

Forcing level buttons into an `OptionList` would change the UX (button-strip → list
row) and lose the multi-select-checkbox pattern entirely.

**Decision:** `ReasoningPickerOverlay` remains a standalone `Widget`.  It does inherit
the `action_dismiss` body via the module-level helper (already the case).

If a future redesign makes reasoning level use an `OptionList`, it can be migrated to
`PickerOverlay` at that time.

---

## 4  Migration Notes

### 4.1  File layout

All code stays in `hermes_cli/tui/overlays.py`.  No new file is created.  `PickerOverlay`
is defined above `VerbosePickerOverlay` in the file.  No circular import risk: the base
class uses only `Widget`, `ComposeResult`, `Binding`, `OptionList`, `Option`, `Static`,
and the module-level `_dismiss_overlay_and_focus_input` — all already imported or
defined in `overlays.py`.

### 4.2  Existing `query_one` call sites

All five concrete class names remain unchanged and importable:

```python
# _app_commands.py — no changes required
from hermes_cli.tui.overlays import (
    ..., VerbosePickerOverlay, YoloConfirmOverlay,
    ReasoningPickerOverlay, SkinPickerOverlay, ModelPickerOverlay,
)
self.query_one(VerbosePickerOverlay)   # still valid
self.query_one(YoloConfirmOverlay)     # still valid
self.query_one(ReasoningPickerOverlay) # still valid
self.query_one(SkinPickerOverlay)      # still valid
self.query_one(ModelPickerOverlay)     # still valid
```

`query_one` matches on widget class via `isinstance` — subclassing `PickerOverlay`
does not break this.

### 4.3  Widget ID stability

All `#vpo-*`, `#mpo-*`, `#spo-*`, `#rpo-*`, `#yco-*` IDs remain identical.  The
`_app_commands.py` focus calls (`overlay.query_one("#vpo-list").focus()` etc.) remain
valid.

- For `VerbosePickerOverlay` the IDs are produced by the base `compose()` via
  `_css_prefix = "vpo"`.
- For `ModelPickerOverlay` and `SkinPickerOverlay`, which override `compose()` fully,
  the IDs are literal strings in the subclass `compose()` — they must be kept in sync
  with `_css_prefix` manually (both are `"mpo"` and `"spo"` respectively, and the
  literal IDs in `compose()` match).

### 4.4  `refresh_data` call contract

`_app_commands.py` calls `overlay.refresh_data(self.cli)` before `add_class("--visible")`.
`ReasoningPickerOverlay` and `YoloConfirmOverlay` expose `refresh_data` with a `cli`
argument — this interface is unchanged.  Subclasses of `PickerOverlay` call
`super().refresh_data(cli)` which invokes `_render_options()`.

### 4.5  Test suite impact

**Still valid after refactor:**
- `app.query_one(VerbosePickerOverlay)` — class name unchanged
- Assertions on `#vpo-list`, `#vpo-header` — same IDs produced by base `compose()` via `_css_prefix = "vpo"`
- Assertions on `#mpo-list`, `#spo-list` — same IDs produced by literal strings in overridden `compose()`
- `overlay.refresh_data(mock_cli)` calls — same signature
- `overlay.action_dismiss()` calls — method still present (inherited from base or overridden)

**Will break and must be updated:**

| Current test pattern | Reason | Fix |
|---|---|---|
| `overlay._apply_and_dismiss("verbose")` | Method removed; logic moves into `on_confirm` | Call `overlay.on_confirm("verbose")` instead |
| `overlay._select_model("claude-opus-4")` | Method removed; logic moves into `on_confirm` | Call `overlay.on_confirm("claude-opus-4")` instead |
| `overlay._confirm_skin("matrix")` | Method removed; logic moves into `on_confirm` | Call `overlay.on_confirm("matrix")` instead |
| Mocking `on_option_list_option_selected` on a concrete subclass | Handler now lives in `PickerOverlay` | Fire `OptionList.OptionSelected` event or mock at `PickerOverlay` level |

The files affected are:
- `tests/tui/test_config_picker_overlays.py` — calls `_apply_and_dismiss`, `_select_model`, `_confirm_skin` directly in several tests
- Any test asserting `on_option_list_option_selected` is defined on a concrete subclass

---

## 5  Tests

### 5.1  Base class tests (`test_picker_overlay_base.py`)

| # | Test | What it checks |
|---|---|---|
| B01 | `test_picker_compose_yields_header_and_list` | `compose()` produces `Static` with class `picker-header` and `OptionList` |
| B02 | `test_picker_render_options_marks_current` | `_render_options()` prefixes active item with `●`, others with `  ` |
| B03 | `test_picker_render_options_sets_highlighted` | `ol.highlighted` == index of `current_value` in choices |
| B04 | `test_picker_on_confirm_called_on_selection` | `on_option_list_option_selected` calls `on_confirm` with correct value |
| B05 | `test_picker_on_highlight_called_on_nav` | `on_option_list_option_highlighted` calls `on_highlight` with correct value |
| B06 | `test_picker_esc_dismisses_and_focuses_input` | `action_dismiss` removes `--visible` class |
| B07 | `test_picker_esc_restores_hermes_input_focus` | `action_dismiss` calls `HermesInput.focus()` |
| B08 | `test_picker_refresh_data_calls_render_options` | `refresh_data` triggers `_render_options` |
| B09 | `test_picker_unknown_option_id_ignored` | `on_option_list_option_selected` with wrong prefix is a no-op |
| B10 | `test_picker_empty_choices_no_crash` | `_render_options` with empty `choices` list |
| B11 | `test_picker_current_value_not_in_choices_no_crash` | `current_value` not in list → no `highlighted` set, no crash |
| B12 | `test_picker_css_prefix_wires_ids` | Widget IDs match `_css_prefix` pattern |
| B13 | `test_picker_on_confirm_raises_if_not_overridden` | Calling `on_confirm` on a bare `PickerOverlay` raises `NotImplementedError` |

### 5.2  `VerbosePickerOverlay` subclass tests (`test_verbose_picker_overlay.py`)

| # | Test | What it checks |
|---|---|---|
| V01 | `test_verbose_refresh_data_reads_config` | `refresh_data` sets `current_value` from `display.tool_progress` |
| V02 | `test_verbose_confirm_writes_config` | `on_confirm("off")` calls `_cfg_set_nested` + `_cfg_save_config` |
| V03 | `test_verbose_confirm_flashes_hint` | `on_confirm` calls `app._flash_hint` |
| V04 | `test_verbose_confirm_dismisses` | `on_confirm` removes `--visible` |
| V05 | `test_verbose_four_choices_present` | `choices` has exactly 4 items: off/new/all/verbose |
| V06 | `test_verbose_default_current_is_all` | config missing → `current_value == "all"` |
| V07 | `test_verbose_query_one_still_works` | `app.query_one(VerbosePickerOverlay)` succeeds |

### 5.3  `SkinPickerOverlay` subclass tests (`test_skin_picker_overlay.py`)

| # | Test | What it checks |
|---|---|---|
| S01 | `test_skin_on_highlight_calls_preview` | arrow nav fires `_apply_skin_preview` |
| S02 | `test_skin_esc_reverts_skin` | `action_dismiss` calls `app.apply_skin(original)` |
| S03 | `test_skin_confirm_writes_config` | `on_confirm("dark")` persists `display.skin` |
| S04 | `test_skin_confirm_dismisses` | `on_confirm` removes `--visible` (via `_confirm_skin` → `_dismiss_overlay_and_focus_input`) |
| S05 | `test_skin_on_highlight_via_base` | `on_option_list_option_highlighted` routes to `on_highlight` |
| S06 | `test_skin_init_sets_original_vars` | `__init__` sets `_original_skin`, `_original_css_vars`, `_original_component_vars` |

### 5.4  Regression tests — existing overlays unchanged (`test_picker_overlay_base.py`)

These regression tests live in the same file as §5.1 base tests (`test_picker_overlay_base.py`).

| # | Test | What it checks |
|---|---|---|
| R01 | `test_yolo_remains_widget_not_picker` | `YoloConfirmOverlay.__bases__` does not include `PickerOverlay` |
| R02 | `test_reasoning_remains_widget_not_picker` | `ReasoningPickerOverlay.__bases__` does not include `PickerOverlay` |
| R03 | `test_all_overlay_classes_importable` | All 5 concrete overlay classes + `PickerOverlay` importable from `hermes_cli.tui.overlays` |
| R04 | `test_vpo_list_id_stable` | `VerbosePickerOverlay` still has `#vpo-list` |
| R05 | `test_mpo_list_id_stable` | `ModelPickerOverlay` still has `#mpo-list` |
| R06 | `test_spo_list_id_stable` | `SkinPickerOverlay` still has `#spo-list` |
| R07 | `test_focus_call_sites_still_valid` | Simulate `_app_commands` focus calls for each overlay |
| R08 | `test_picker_subclasses_use_instance_choices` | After `refresh_data`, `ModelPickerOverlay` instance has `self.choices` set (not class-level list modified) |

### 5.5  `ModelPickerOverlay` subclass tests (`test_model_picker_overlay.py`)

| # | Test | What it checks |
|---|---|---|
| M01 | `test_model_refresh_builds_choices_from_config` | `refresh_data` populates `choices` from `cfg["models"]` |
| M02 | `test_model_current_injected_if_missing` | current model not in `cfg["models"]` → prepended to `choices` |
| M03 | `test_model_confirm_injects_command` | `on_confirm("gpt-4")` submits `/model gpt-4` via `HermesInput` |
| M04 | `test_model_mpo_current_static_updated` | `#mpo-current` Static updated with "Current: …" text |

---

## 6  Implementation Sequence

1. Add `PickerOverlay` abstract base class to `overlays.py`, immediately above
   `VerbosePickerOverlay`.
2. Migrate `VerbosePickerOverlay` → subclass.  Run targeted test file to verify.
3. Migrate `ModelPickerOverlay` → subclass.
4. Migrate `SkinPickerOverlay` → subclass, wiring `__init__`, `compose()` override,
   `on_highlight`, and `action_dismiss` override.
5. Leave `YoloConfirmOverlay` and `ReasoningPickerOverlay` as standalone `Widget` classes.
6. Write test files:
   - `tests/tui/test_picker_overlay_base.py` — §5.1 base class tests + §5.4 regression tests
   - `tests/tui/test_verbose_picker_overlay.py` — §5.2
   - `tests/tui/test_skin_picker_overlay.py` — §5.3
   - `tests/tui/test_model_picker_overlay.py` — §5.5

---

## 7  Out of Scope

- Refactoring `ReasoningPickerOverlay` to use an `OptionList` (UX change, separate
  decision)
- Changing `YoloConfirmOverlay` to a picker (structurally incompatible)
- Moving `PickerOverlay` to a separate file (unnecessary; no circular import risk)
- Any changes to `_app_commands.py`
