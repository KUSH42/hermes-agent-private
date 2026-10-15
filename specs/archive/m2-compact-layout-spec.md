# M2 Compact / Responsive Layout

**Branch:** `feat/compact-layout`
**Status:** SPEC — not started
**Complexity:** 1–2 sessions; high CSS regression risk

---

## Overview

Auto-switch to a compact layout when the terminal is small, and expose a manual `/compact` toggle.  
Compact mode reduces chrome height, hides non-critical widgets, and uses abbreviated labels to maximise the visible content area.

### Goals

- **Auto-trigger** at ≤120 cols **OR** ≤30 rows (debounced on the 60 ms `_resize_timer` already in `app.py`)
- **Manual override** via `/compact` that wins over auto-detection until reset
- **Env var** `HERMES_DENSITY=compact` binds to the new reactive (replaces direct `add_class`)
- **CSS-first** for visual changes; Python-side logic only where CSS cannot do it

---

## Phase A — Foundation

### A1. `compact: reactive[bool]` on HermesApp (net-new)

`compact` does not yet exist. The reactive block is at `app.py:315–400`. Add:

```python
compact: reactive[bool] = reactive(False)
```

Also add at class level (not `__init__` — follow the existing pattern for non-reactive state):

```python
_compact_manual: bool | None = None   # None = auto; True/False = user override
```

### A2. Unified `watch_compact` (in `_app_watchers.py`)

All compact side-effects in a single method body. Add local imports inside the method to avoid circular imports:

```python
def watch_compact(self, value: bool) -> None:
    from hermes_cli.tui.tool_header_bar import ToolHeaderBar
    from hermes_cli.tui.tool_panel import ToolPanel
    from textual.widgets import Static

    if value:
        self.add_class("density-compact")
    else:
        self.remove_class("density-compact")

    # Chevron glyph (1 vs 2 chars)
    try:
        chev = self.query_one("#input-chevron", Static)
        chev.update("❯" if value else "❯ ")
    except NoMatches:
        pass

    # Broadcast --compact class to all mounted ToolHeaderBars
    for thb in self.query(ToolHeaderBar):
        thb.set_class(value, "--compact")

    # Broadcast --compact class to all mounted ToolPanels
    for tp in self.query(ToolPanel):
        tp.set_class(value, "--compact")

    # Conditional widget visibility
    self._sync_compact_visibility()
```

`_sync_compact_visibility` lives in the same file (`_app_watchers.py`), directly below `watch_compact`:

```python
def _sync_compact_visibility(self) -> None:
    from hermes_cli.tui.session_widgets import SessionBar
    compact = self.compact
    try:
        sbar = self.query_one(SessionBar)
        # Hide SessionBar in compact only when there is exactly one session.
        # Session list is stored in _session_records_cache (list of record objects).
        single = len(getattr(self, "_session_records_cache", [])) <= 1
        sbar.display = not (compact and single)
    except NoMatches:
        pass
```

Also call `_sync_compact_visibility()` from `_app_sessions.py` at the two mutation sites for `_session_records_cache`:

1. `_init_sessions` (method at line ~32; cache assignment at line ~50 inside it) — after the `_session_records_cache = ...` assignment: call `self._sync_compact_visibility()`
2. `_poll_session_index` (line ~107) — inside the `if records != self._session_records_cache:` branch, after `self._session_records_cache = records` and before/after `self._refresh_session_bar()`

### A3. Auto-detection — placed in `_flush_resize` (NOT `watch_size`)

`watch_size` fires on every resize event without debouncing. The debounce mechanism is `_resize_timer` in `app.py` (debounce interval: `_RESIZE_DEBOUNCE_S = 0.06`, i.e. 60 ms). The callback is `_flush_resize`. Add compact detection at the end of `_flush_resize`:

```python
def _flush_resize(self) -> None:
    # ... existing MinSizeOverlay logic ...
    if self._compact_manual is None:
        w, h = self.size.width, self.size.height
        should = w <= 120 or h <= 30
        if self.compact != should:
            self.compact = should
```

### A4. `/compact` command — replace `action_toggle_density` body entirely

`action_toggle_density` already exists in `app.py` and uses direct `add_class`/`remove_class`. `/compact` already dispatches to it via `_app_commands.py`. **Replace the entire body** of `action_toggle_density` (do not leave the old `add_class`/`remove_class` calls):

```python
def action_toggle_density(self) -> None:
    if self._compact_manual is None or not self.compact:
        self._compact_manual = True
        self.compact = True
        self._flash_hint("Compact ON  (/compact to toggle)", 1.5)
    else:
        self._compact_manual = None   # restore auto
        w, h = self.size.width, self.size.height
        self.compact = w <= 120 or h <= 30
        self._flash_hint("Compact auto", 1.5)
```

Also add `"/compact"` to both `_KNOWN_SLASH_COMMANDS` frozensets — it is absent from both `app.py:27–31` and `_app_key_handler.py:14–18`. Both sets must be kept in sync manually (existing pattern in codebase):

```python
# In app.py and _app_key_handler.py:
_KNOWN_SLASH_COMMANDS = frozenset({
    ...,
    "/compact",
})
```

### A5. Env-var init (replace direct `add_class`)

In `on_mount`, replace:

```python
# BEFORE:
if _os.environ.get("HERMES_DENSITY", "").lower() == "compact":
    self.add_class("density-compact")
```

with:

```python
# AFTER:
if _os.environ.get("HERMES_DENSITY", "").lower() == "compact":
    self._compact_manual = True
    self.compact = True   # triggers watch_compact → adds "density-compact"
```

---

## Phase B — New CSS Rules

All rules appended to the `/* --- Density: compact mode (§2.9) --- */` block in `hermes.tcss` (currently ends at line 561). The new rules go after the existing 15 rules.

### B1. Hide non-critical chrome

```css
HermesApp.density-compact AssistantNameplate   { display: none; }
HermesApp.density-compact SourcesBar           { display: none; }
HermesApp.density-compact BrowseMinimap        { display: none; }
```

**Source locations** (for implementer reference):
- `AssistantNameplate` — defined at `hermes_cli/tui/widgets/__init__.py:622`
- `SourcesBar` — defined at `hermes_cli/tui/widgets/status_bar.py:744`, re-exported from `widgets/__init__.py:156`
- `BrowseMinimap` — defined at `hermes_cli/tui/browse_minimap.py`

`SessionBar` and `HintBar` are NOT hidden via CSS — see B4 notes below.

### B2. Input area tightening

```css
HermesApp.density-compact HermesInput          { max-height: 2; }
HermesApp.density-compact #input-chevron       { width: 1; }
```

The chevron text change (`"❯"` vs `"❯ "`) is handled in `watch_compact` (A2). CSS `width: 1` alone isn't enough since `Static` renders its text verbatim.

### B3. ToolPanel / header tightening

```css
/* Hide duration and line-count chips */
HermesApp.density-compact .tool-header-bar--duration   { display: none; }
HermesApp.density-compact .tool-header-bar--line-count { display: none; }

/* Hide vertical accent rail */
HermesApp.density-compact ToolAccent                   { display: none; }

/* Hide FooterPane by default in compact; show when ToolPanel has keyboard focus */
HermesApp.density-compact ToolPanel FooterPane         { display: none; }
HermesApp.density-compact ToolPanel:focus FooterPane   { display: block; }
```

**Specificity:** `HermesApp.density-compact ToolPanel:focus FooterPane` = (0,3,1), beats `HermesApp.density-compact ToolPanel FooterPane` = (0,2,1). The `:focus` rule must appear **after** the hide rule in the file.

**Pre-condition:** `ToolPanel.can_focus` must be `True` for `:focus` to fire. Verify in `tool_panel.py` before adding the rule — if it is `False` or absent, add `can_focus = True` to the class declaration.

**Coexistence note:** `ToolPanel` already has an `on_resize` method (at `tool_panel.py:1394`) that updates `_hint_row`. The B3 CSS changes are independent of that handler — do not modify `on_resize`.

**Existing COMPONENT_CLASSES note:** `ToolPanel.COMPONENT_CLASSES` (lines 445–450) includes `"tool-panel--focused"`. This is a separate child-slot class (for styling children via `.tool-panel--focused`), unrelated to the `--compact` class broadcast in A2, and unrelated to the `:focus` pseudo-class. No conflict.

### B4. `HintBar` — no `display: none`

`HintBar` docstring (`status_bar.py:150–153`) explicitly prohibits `display:none` to prevent layout reflow jitter. **Do not hide HintBar in compact mode.** Compact mode accepts the 1-row cost of an empty HintBar. Removing this constraint is out of scope.

---

## Phase C — Compact-class broadcast to widgets

### C1. `ToolHeaderBar` — `--compact` class on self

`COMPONENT_CLASSES` exposes CSS slots for children of a widget — not for the widget itself. Do not add `"tool-header-bar--compact"` to `COMPONENT_CLASSES`. The `--compact` class is applied to `ToolHeaderBar` directly via `set_class(value, "--compact")` in the `watch_compact` broadcast (A2).

CSS (append to `hermes.tcss`):

```css
ToolHeaderBar.--compact .tool-header-bar--label        { max-width: 10; }
ToolHeaderBar.--compact .tool-header-bar--arg-summary  { max-width: 20; }
```

**Mount-time sync:** `ToolHeaderBar` has no existing `on_mount`. **Add a new `on_mount`** to sync the `--compact` class for panels mounted after the initial `watch_compact` fire:

```python
def on_mount(self) -> None:
    try:
        if self.app.compact:
            self.add_class("--compact")
    except Exception:
        pass
```

### C2. `StatusBar` compact format — no new reactive

`StatusBar.render()` reads all data from `self.app`. Read `getattr(self.app, "compact", False)` directly inside `render()` where format decisions are made. Do not add a `StatusBar.compact` reactive.

The tokens compact format is already handled by the existing `_format_compact_tokens` helper (imported from `widgets/utils.py` and used at `status_bar.py:409–413`, `429–432`). Do not reimplement.

Abbreviations to add in compact mode inside `render()`:

| Field | Normal | Compact |
|---|---|---|
| Model | `claude-sonnet-4-6` | `model.removeprefix("claude-")` → `sonnet-4-6` |
| Tokens | already uses `_format_compact_tokens` | no change needed |
| Context bar | `[████░░░░] 8%` | `8%` (omit the bar glyph) |
| Session | ` · <label>` | truncate label: `label[:5] + "…"` if `len(label) > 6` |
| Browse badge | `BROWSE ▸3/12 · L2` | `BR 3/12` |

Speed (`tok/s`) is NOT rendered by `StatusBar.render()` — it is rendered in `CopyableRichLog` response headers inside `MessagePanel`. Do not add speed to the compact abbreviation table.

`_render_status()` does not exist — compact format selection goes inside the existing `render()` method body via `compact = getattr(self.app, "compact", False)` guards at the relevant lines.

### C3. `ToolPanel` — `--compact` class on self

Same pattern as C1. No `COMPONENT_CLASSES` entry. The `--compact` class is broadcast by A2. CSS in B3 uses `HermesApp.density-compact ToolPanel FooterPane` (app-level class, not `ToolPanel.--compact`). The `--compact` class on ToolPanel is available for future fine-grained per-panel styling.

---

## Phase D — Extreme-narrow hard floor

Add to `_flush_resize` in `app.py`, **after** the A3 compact logic:

```python
# Hard floor: w < 30 forces compact regardless of _compact_manual.
# A3 already covers w <= 120, but that respects _compact_manual.
# This overrides even manual preferences for truly unusable widths.
if self.size.width < 30 and not self.compact:
    self.compact = True
    # _compact_manual intentionally NOT set — next resize/toggle re-evaluates normally
```

This is distinct from A3: A3 skips the assignment when `_compact_manual is not None`. Phase D has no such guard — it is a hard override for terminals too narrow to be usable otherwise.

---

## Phase E — Tests (`tests/tui/test_compact_layout.py`)

**API notes:**
- Use `pilot.resize_terminal(width, height)` to simulate resize — `app.size` is read-only
- Use `widget.display` property (not raw CSS) to assert visibility
- The resize debounce is 60 ms; `await pilot.pause(delay=0.15)` is sufficient (2.5× margin)
- `Static.content` (not `.renderable`) is the correct attribute to read Static text

### E1. Auto-detection tests

```python
async def test_auto_compact_narrow_width():
    async with app.run_test(size=(130, 40)) as pilot:
        await pilot.resize_terminal(100, 40)
        await pilot.pause(delay=0.15)  # wait for 60 ms debounce
        assert app.compact is True
        assert app.has_class("density-compact")

async def test_auto_compact_short_height():
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.resize_terminal(140, 28)
        await pilot.pause(delay=0.15)
        assert app.compact is True

async def test_no_compact_large_terminal():
    async with app.run_test(size=(130, 40)) as pilot:
        await pilot.resize_terminal(140, 40)
        await pilot.pause(delay=0.15)
        assert app.compact is False

async def test_manual_toggle_overrides_auto():
    async with app.run_test(size=(140, 40)) as pilot:
        app.action_toggle_density()
        await pilot.pause()
        assert app.compact is True
        assert app._compact_manual is True
        # Resize to large — manual should NOT be cancelled
        await pilot.resize_terminal(160, 50)
        await pilot.pause(delay=0.15)
        assert app.compact is True  # manual override held

async def test_manual_toggle_restores_auto():
    async with app.run_test(size=(140, 40)) as pilot:
        app.action_toggle_density()  # → manual ON
        await pilot.pause()
        app.action_toggle_density()  # → auto restored
        await pilot.pause()
        assert app._compact_manual is None

async def test_env_var_compact():
    import os
    os.environ["HERMES_DENSITY"] = "compact"
    try:
        async with app.run_test(size=(140, 40)) as pilot:
            await pilot.pause()
            assert app.compact is True
            assert app._compact_manual is True
    finally:
        del os.environ["HERMES_DENSITY"]

async def test_compact_class_added_and_removed():
    async with app.run_test(size=(140, 40)) as pilot:
        app.compact = True
        await pilot.pause()
        assert app.has_class("density-compact")
        app.compact = False
        await pilot.pause()
        assert not app.has_class("density-compact")

async def test_resize_debounce_single_toggle():
    # Two rapid resizes in the same debounce window → one compact change
    async with app.run_test(size=(140, 40)) as pilot:
        assert app.compact is False
        await pilot.resize_terminal(100, 40)
        await pilot.resize_terminal(99, 40)
        await pilot.pause(delay=0.15)
        # Side-effect: class was added exactly once — verify via current state
        assert app.compact is True
        assert app.has_class("density-compact")
```

### E2. Widget visibility tests

```python
# AssistantNameplate is at hermes_cli/tui/widgets/__init__.py:622
async def test_compact_hides_nameplate():
    async with app.run_test(size=(140, 40)) as pilot:
        app.compact = True
        await pilot.pause()
        nameplate = app.query_one(AssistantNameplate)
        assert nameplate.display is False

async def test_compact_hides_sources_bar():
    async with app.run_test(size=(140, 40)) as pilot:
        app.compact = True
        await pilot.pause()
        bar = app.query_one(SourcesBar)
        assert bar.display is False

# Static.content is the correct attribute (not .renderable)
async def test_compact_chevron_text():
    async with app.run_test(size=(140, 40)) as pilot:
        app.compact = True
        await pilot.pause()
        chev = app.query_one("#input-chevron", Static)
        assert chev.content == "❯"

async def test_normal_chevron_text():
    async with app.run_test(size=(140, 40)) as pilot:
        app.compact = False
        await pilot.pause()
        chev = app.query_one("#input-chevron", Static)
        assert chev.content == "❯ "

async def test_compact_hides_session_bar_single_session():
    async with app.run_test(size=(140, 40)) as pilot:
        # _session_records_cache is the real attribute (list of session record objects)
        app._session_records_cache = [MagicMock()]  # one session
        app.compact = True
        await pilot.pause()
        from hermes_cli.tui.session_widgets import SessionBar
        assert app.query_one(SessionBar).display is False

async def test_compact_shows_session_bar_multi_session():
    async with app.run_test(size=(140, 40)) as pilot:
        app._session_records_cache = [MagicMock(), MagicMock()]  # two sessions
        app.compact = True
        await pilot.pause()
        from hermes_cli.tui.session_widgets import SessionBar
        assert app.query_one(SessionBar).display is True
```

### E3. ToolHeaderBar tests

```python
async def test_compact_broadcasts_to_tool_header_bars():
    async with app.run_test(size=(140, 40)) as pilot:
        # Assumes at least one ToolHeaderBar is mounted (requires prior tool call setup)
        app.compact = True
        await pilot.pause()
        from hermes_cli.tui.tool_header_bar import ToolHeaderBar
        for thb in app.query(ToolHeaderBar):
            assert thb.has_class("--compact")

async def test_tool_header_bar_on_mount_syncs_compact():
    # Terminal starts small → compact=True; newly mounted ToolHeaderBar must get --compact
    async with app.run_test(size=(80, 25)) as pilot:
        await pilot.pause(delay=0.15)  # let debounce fire
        from hermes_cli.tui.tool_header_bar import ToolHeaderBar
        for thb in app.query(ToolHeaderBar):
            assert thb.has_class("--compact")
```

### E4. StatusBar abbreviation tests

```python
async def test_status_bar_compact_model_abbreviation():
    async with app.run_test(size=(140, 40)) as pilot:
        app.status_model = "claude-sonnet-4-6"
        app.compact = True
        await pilot.pause()
        sbar = app.query_one(StatusBar)
        rendered = str(sbar.render())
        assert "sonnet-4-6" in rendered
        assert "claude-" not in rendered

async def test_status_bar_normal_mode_unaffected():
    async with app.run_test(size=(140, 40)) as pilot:
        app.status_model = "claude-sonnet-4-6"
        app.compact = False
        await pilot.pause()
        sbar = app.query_one(StatusBar)
        assert "claude-sonnet-4-6" in str(sbar.render())

async def test_status_bar_compact_session_truncation():
    async with app.run_test(size=(140, 40)) as pilot:
        app.session_label = "my-long-session-name"
        app.compact = True
        await pilot.pause()
        rendered = str(app.query_one(StatusBar).render())
        # Truncated to 5 chars + ellipsis
        assert "my-lo…" in rendered
```

### E5. Regression smoke tests

```python
async def test_compact_off_restores_all_widgets():
    async with app.run_test(size=(140, 40)) as pilot:
        app.compact = True
        await pilot.pause()
        app.compact = False
        await pilot.pause()
        assert app.query_one(AssistantNameplate).display is True
        assert app.query_one(SourcesBar).display is True
        chev = app.query_one("#input-chevron", Static)
        assert chev.content == "❯ "
```

**Total: ~25 tests across 5 groups**

---

## CSS regression risk mitigation

1. After adding Phase B rules, run:
   ```
   python -m pytest tests/tui/test_tool_blocks.py tests/tui/test_tool_panel.py tests/tui/test_status_bar.py -x -q --override-ini="addopts="
   ```
2. Verify `ToolPanel:focus FooterPane` rule appears after `ToolPanel FooterPane { display: none }` in `hermes.tcss`.
3. Verify `ToolPanel.can_focus` is `True` before adding the `:focus` CSS rule.
4. Append new rules after line 561 in the existing compact block — do not interleave with the existing 15 rules.
5. Pre-existing: `_RESIZE_DEBOUNCE_S` is defined twice in `app.py` (lines 715 and 717). Remove one duplicate while touching that area.

---

## Not in scope

- `/compact` persistence across sessions (env var handles session-level preference)
- Compact mode for overlays (ModelPicker, SessionOverlay) — already height-capped
- `HintBar` row-elimination in compact — violates existing `status_bar.py:150–153` docstring constraint
- Speed (`tok/s`) in StatusBar compact format — not currently rendered by StatusBar
- Compact mode badge in StatusBar (`[C]`) — add as enhancement after tests pass
