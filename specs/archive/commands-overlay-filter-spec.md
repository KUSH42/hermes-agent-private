# CommandsOverlay Search/Filter Upgrade

## Overview

`CommandsOverlay` was originally a static, read-only scrollable text dump of
all TUI commands produced by `tui_help_lines()`. It had no filtering mechanism,
so users had to scroll through every command to find what they were looking for.

This spec describes the upgrade to match `HelpOverlay`'s filter UX: a filter
`Input` widget at the top that narrows displayed commands as the user types,
clears on every open, and dismisses cleanly with Esc returning focus to
`HermesInput`.  **The implementation is complete on the `feat/textual-migration`
branch.**

The goal is full parity with `HelpOverlay`'s filter UX while keeping the same
data source (`tui_help_lines()`), the same overlay scaffold, and the same CSS
patterns used across all info overlays.

---

## Current State

> **Note:** As of the `feat/textual-migration` branch, all items described in
> the "Proposed Changes" section below have already been implemented.  This
> section documents the **pre-upgrade** state for historical context; the
> "Proposed Changes" section serves as the authoritative design record and test
> contract for the implemented code.

### What CommandsOverlay did (before this spec)

- Compose: one `Static` title bar + one `Vertical(id="commands-content")`.
- `on_mount` called `_refresh_content()`.
- `_refresh_content()` called `tui_help_lines()`, which returns
  `list[str]` lines such as `` `/cmd [args]` -- description (alias: `/a`) ``.
  Each line became a `Static` child of `#commands-content`.
- The overlay had no `show_overlay()` method; the `/commands` handler in
  `_app_commands.py` manually called `overlay._refresh_content()` then
  `overlay.add_class("--visible")`.
- There was no filter input, no search state, and no `q` binding (comment said
  focus stays on `HermesInput`).
- CSS capped `max-height: 30` for the overlay and `max-height: 26` for
  `#commands-content`. There was no `max-width` constraint (unlike `HelpOverlay`
  which is `max-width: 80`).

### What CommandsOverlay lacked (before this spec)

1. A filter `Input` widget.
2. Real-time narrowing of displayed commands as the user types.
3. State clearing when the overlay re-opens.
4. A `show_overlay()` method (symmetric with `HelpOverlay`).
5. A `q` binding — because there was no Input to hold focus. After adding the
   filter Input, `q` can be re-added at non-priority so it dismisses only when
   the Input does not intercept it.

### How HelpOverlay works (reference)

`HelpOverlay` maintains `_commands_cache: list[tuple[str, str, str]]` where
each entry is `(category, command, description)` loaded from
`COMMANDS_BY_CATEGORY`. On `Input.Changed`, it filters by substring match
against both `cmd.lower()` and `desc.lower()`, then calls `_populate()` to
rebuild `#help-content`. `show_overlay()` clears the input value, focuses it,
and calls `_populate()` with the full cache. `_populate()` batches all
`Static` widgets in a single `mount(*children)` call to avoid per-item
repaint.

---

## Data Source

`tui_help_lines()` (in `hermes_cli/commands.py`) returns `list[str]`. Each
string has the format:

```
`/cmd-name [args]` -- description text (alias: `/alias`)
```

Unlike `HelpOverlay`'s structured `(cat, cmd, desc)` tuples from
`COMMANDS_BY_CATEGORY`, `tui_help_lines()` returns flat strings with no
category grouping.

**Filter strategy:** substring match on the raw line string (case-insensitive).
This is simpler than the tuple-based approach in `HelpOverlay` and is
appropriate because the data is already flat with no category headers to
preserve.

---

## Proposed Changes

### 1. Internal cache field

Add `_lines_cache: list[str]` populated by `_refresh_content()`. This stores
the full unfiltered output of `tui_help_lines()` and is used by `_populate()`
and `on_input_changed`.

### 2. Add filter Input to compose()

Replace the static title bar with an `Input` widget:

```python
def compose(self) -> ComposeResult:
    yield Input(placeholder="Filter commands...", id="commands-search")
    yield Vertical(id="commands-content")
```

The `Static` title is removed; the filter input implicitly signals purpose.
`id="commands-search"` distinguishes it from `#help-search` in `HelpOverlay`.

### 3. Add show_overlay() method

```python
def show_overlay(self) -> None:
    """Show overlay and focus the filter input."""
    self.add_class("--visible")
    try:
        inp = self.query_one("#commands-search", Input)
        inp.value = ""
        inp.focus()
    except NoMatches:
        pass
    self._populate(self._lines_cache)
```

This mirrors `HelpOverlay.show_overlay()` exactly: `add_class`, clear the
Input, focus the Input, then call `_populate` explicitly.  Note: setting
`inp.value = ""` programmatically does **not** fire `on_input_changed` in
Textual — that event is only fired by user input, not programmatic assignment.
The explicit `_populate(self._lines_cache)` call is therefore the sole path
that resets the list on open; there is no implicit trigger from the value
assignment.

### 4. Update _refresh_content()

```python
def _refresh_content(self) -> None:
    from hermes_cli.commands import tui_help_lines
    self._lines_cache = tui_help_lines()
    self._populate(self._lines_cache)
```

Cache the lines; populate immediately (used at mount time with no Input yet
focused).

### 5. Add _populate() method

```python
def _populate(self, lines: list[str]) -> None:
    """Rebuild content list with a single batched mount."""
    try:
        container = self.query_one("#commands-content", Vertical)
    except NoMatches:
        return
    container.remove_children()
    children = [Static(line) for line in lines] if lines else [Static("(no commands available)")]
    container.mount(*children)
```

Identical pattern to `HelpOverlay._populate()` except it handles `list[str]`
instead of `list[tuple]` (no category headers).

### 6. Add on_input_changed() handler

```python
def on_input_changed(self, event: Input.Changed) -> None:
    query = event.value.lower().strip()
    if not query:
        self._populate(self._lines_cache)
        return
    filtered = [line for line in self._lines_cache if query in line.lower()]
    self._populate(filtered)
```

### 7. Add q binding

```python
BINDINGS = [
    Binding("escape", "dismiss", priority=True),
    Binding("q", "dismiss", priority=False),
]
```

`priority=False` ensures that when `#commands-search` has focus, `q` inserts
into the Input normally. When the overlay itself (not the Input) has focus, `q`
fires `action_dismiss`. This is identical to `HelpOverlay`'s binding pattern.

### 8. Update /commands handler in _app_commands.py

Replace the manual sequence with a call to `show_overlay()`:

```python
if stripped == "/commands":
    self._dismiss_all_info_overlays()
    try:
        self.query_one(CommandsOverlay).show_overlay()
    except NoMatches:
        pass
    return True
```

This removes the explicit `overlay._refresh_content()` + `add_class` pattern
and matches how `/help` calls `HelpOverlay.show_overlay()`.

### 9. on_mount() update

```python
def on_mount(self) -> None:
    self._lines_cache = []
    self._refresh_content()
```

Initialize `_lines_cache` to an empty list before `_refresh_content()` runs to
avoid `AttributeError` if any path references it before mount completes.

---

## CSS Changes

### Pre-upgrade DEFAULT_CSS (CommandsOverlay, for reference)

Before this spec, the CSS had no `#commands-search` selector, no `max-width`,
and `#commands-content` had `max-height: 26`:

```css
CommandsOverlay {
    layer: overlay;
    dock: top;
    display: none;
    height: auto;
    max-height: 30;
    width: 1fr;
    /* no max-width */
    margin: 1 2;
    padding: 1 2;
    background: $surface;
    border: tall $primary 15%;
}
CommandsOverlay.--visible { display: block; }
CommandsOverlay > #commands-content {
    height: auto;
    max-height: 26;
    overflow-y: auto;
}
```

### Final DEFAULT_CSS (implemented)

The implemented CSS adds `max-width: 80`, the `#commands-search` selector, and
reduces `#commands-content` `max-height` by 2 rows to account for the Input
widget plus its bottom margin:

```css
CommandsOverlay {
    layer: overlay;
    dock: top;
    display: none;
    height: auto;
    max-height: 30;
    width: 1fr;
    max-width: 80;
    margin: 1 2;
    padding: 1 2;
    background: $surface;
    border: tall $primary 15%;
}
CommandsOverlay.--visible { display: block; }
CommandsOverlay > #commands-search {
    height: 1;
    margin-bottom: 1;
}
CommandsOverlay > #commands-content {
    height: auto;
    max-height: 24;
    overflow-y: auto;
}
```

**No changes to `.tcss` files are needed** — all styles live in `DEFAULT_CSS`
on the widget class.

---

## Keyboard Flow

| Key | Context | Effect |
|-----|---------|--------|
| `Esc` | Any focus inside overlay | `action_dismiss()` — hides overlay, focuses `HermesInput` |
| `q` | Overlay itself has focus | `action_dismiss()` |
| `q` | `#commands-search` Input has focus | Inserts `q` into filter text |
| `Tab` | `#commands-search` focused | Textual default: moves focus to next focusable widget in the app (not `#commands-content`, which is a plain `Vertical` and is not focusable) |
| Any printable char | `#commands-search` focused | Updates filter, `on_input_changed` fires, list narrows |
| `Backspace` | `#commands-search` focused | Deletes last char; if input becomes empty, full list restored |

**Focus on open:** `show_overlay()` calls `inp.focus()` after clearing the
value. Focus goes to `#commands-search` immediately.

**Focus on dismiss:** `action_dismiss()` calls
`self.app.query_one(HermesInput).focus()` — identical to `HelpOverlay` and
`UsageOverlay`.

---

## Implementation Notes

### Consistency with HelpOverlay

| Aspect | HelpOverlay | CommandsOverlay (after) |
|--------|-------------|------------------------|
| Input id | `#help-search` | `#commands-search` |
| Content id | `#help-content` | `#commands-content` |
| Cache type | `list[tuple[str,str,str]]` | `list[str]` |
| Filter match | `query in cmd.lower() or query in desc.lower()` | `query in line.lower()` |
| show_overlay() | clears input, focuses, populates | same |
| _populate() | batched mount, category headers | batched mount, no headers |
| Esc binding | `priority=True` | `priority=True` |
| q binding | `priority=False` | `priority=False` |
| max-width | 80 | 80 (added) |

### No changes to these items

- `tui_help_lines()` data source — unchanged.
- `CommandsOverlay` overlay scaffold (layer, dock, --visible class pattern) — unchanged.
- `action_dismiss()` implementation — unchanged.
- `_dismiss_all_info_overlays()` in `HermesApp` — `CommandsOverlay` is already
  included; no change needed.
- The `CommandsOverlay` class name and location in `overlays.py` — unchanged.
- `COMMANDS_BY_CATEGORY` and `HelpOverlay` — not touched by this spec.

### Empty state

When the filter matches no commands, `on_input_changed` calls `_populate([])`,
which renders `Static("(no commands available)")`.  The empty-list guard lives
in `_populate()` itself (not in `_refresh_content()`), so it applies both to
filtered results and to a degenerate case where `tui_help_lines()` returns an
empty list.

### Re-open clears state

`show_overlay()` always sets `inp.value = ""` before populating, so a
previously typed query is never visible when the overlay re-opens.

---

## Tests

All tests go in `tests/tui/test_slash_command_overlays.py`, appended as new
test functions. The existing tests for `CommandsOverlay` (tests 12–13, 26) must
continue to pass without modification.

**Required import addition** — the test file currently imports only
`from textual.widgets import Input, Static`. The new tests also use `Vertical`
and construct `Input.Changed` events directly, so the import line must be
updated:

```python
from textual.containers import Vertical
from textual.widgets import Input, Static
```

`Input.Changed` is accessed as an attribute of `Input` (already imported), so
no additional import is needed for it.

### T1 — filter Input present after mount

```python
@pytest.mark.asyncio
async def test_commands_overlay_has_filter_input():
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        inp = ov.query_one("#commands-search", Input)
        assert inp is not None
```

### T2 — filter Input focused on show_overlay()

```python
@pytest.mark.asyncio
async def test_commands_overlay_focuses_input_on_open():
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        ov.show_overlay()
        await pilot.pause()
        inp = ov.query_one("#commands-search", Input)
        assert app.focused is inp
```

### T3 — empty filter shows all commands

```python
@pytest.mark.asyncio
async def test_commands_overlay_empty_filter_shows_all():
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        ov.show_overlay()
        await pilot.pause()
        content = ov.query_one("#commands-content", Vertical)
        all_count = len(list(content.query(Static)))
        assert all_count > 0
```

### T4 — typing filter narrows results

> **Implementation note:** Setting `inp.value` programmatically does not fire
> `on_input_changed`.  Tests that need to trigger filtering must call
> `ov.on_input_changed(Input.Changed(inp, value))` directly, or set
> `inp.value` then manually call `ov._populate(...)`.  The pattern below
> uses the direct handler call to keep tests deterministic.

```python
@pytest.mark.asyncio
async def test_commands_overlay_filter_narrows_results():
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        ov.show_overlay()
        await pilot.pause()
        content = ov.query_one("#commands-content", Vertical)
        all_count = len(list(content.query(Static)))
        # Trigger filtering by calling the handler directly (programmatic
        # inp.value assignment does NOT fire on_input_changed in Textual)
        inp = ov.query_one("#commands-search", Input)
        ov.on_input_changed(Input.Changed(inp, "help"))
        await pilot.pause()
        filtered_count = len(list(content.query(Static)))
        assert 0 < filtered_count <= all_count
```

### T5 — filter with no matches shows empty-state Static

> **Implementation note:** `Static.render()` returns a Rich renderable object,
> not a plain string.  Use `str(children[0].renderable)` to get the text
> content.  Also: use `ov.on_input_changed(Input.Changed(inp, value))` to
> trigger filtering — programmatic `.value` assignment is not sufficient.

```python
@pytest.mark.asyncio
async def test_commands_overlay_filter_no_results_empty_state():
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        ov.show_overlay()
        await pilot.pause()
        inp = ov.query_one("#commands-search", Input)
        ov.on_input_changed(Input.Changed(inp, "xyzzy_no_match_12345"))
        await pilot.pause()
        content = ov.query_one("#commands-content", Vertical)
        children = list(content.query(Static))
        assert len(children) == 1
        assert "no commands available" in str(children[0].renderable).lower()
```

### T6 — clearing filter restores full list

```python
@pytest.mark.asyncio
async def test_commands_overlay_clear_filter_restores_full_list():
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        ov.show_overlay()
        await pilot.pause()
        content = ov.query_one("#commands-content", Vertical)
        all_count = len(list(content.query(Static)))
        inp = ov.query_one("#commands-search", Input)
        # Trigger filtering then clear — use handler directly (programmatic
        # inp.value assignment does NOT fire on_input_changed in Textual)
        ov.on_input_changed(Input.Changed(inp, "help"))
        await pilot.pause()
        ov.on_input_changed(Input.Changed(inp, ""))
        await pilot.pause()
        restored_count = len(list(content.query(Static)))
        assert restored_count == all_count
```

### T7 — Esc dismisses overlay

```python
@pytest.mark.asyncio
async def test_commands_overlay_esc_dismisses():
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        ov.show_overlay()
        await pilot.pause()
        assert ov.has_class("--visible")
        await pilot.press("escape")
        await pilot.pause()
        assert not ov.has_class("--visible")
```

### T8 — dismiss returns focus to HermesInput

```python
@pytest.mark.asyncio
async def test_commands_overlay_dismiss_restores_hermes_input_focus():
    from hermes_cli.tui.input_widget import HermesInput
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        ov.show_overlay()
        await pilot.pause()
        ov.action_dismiss()
        await pilot.pause()
        assert isinstance(app.focused, HermesInput)
```

### T9 — reopening clears previous query

```python
@pytest.mark.asyncio
async def test_commands_overlay_reopen_clears_previous_query():
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        ov.show_overlay()
        await pilot.pause()
        inp = ov.query_one("#commands-search", Input)
        # Set value directly (simulates a previous typed query without
        # needing to trigger on_input_changed)
        inp.value = "help"
        await pilot.pause()
        ov.action_dismiss()
        await pilot.pause()
        ov.show_overlay()
        await pilot.pause()
        inp2 = ov.query_one("#commands-search", Input)
        assert inp2.value == ""
```

### T10 — full list shown after reopen (not filtered remnant)

```python
@pytest.mark.asyncio
async def test_commands_overlay_reopen_shows_full_list():
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        ov.show_overlay()
        await pilot.pause()
        content = ov.query_one("#commands-content", Vertical)
        all_count = len(list(content.query(Static)))
        # Trigger filter, then dismiss, then reopen — verify full list restored
        inp = ov.query_one("#commands-search", Input)
        ov.on_input_changed(Input.Changed(inp, "help"))
        await pilot.pause()
        ov.action_dismiss()
        await pilot.pause()
        ov.show_overlay()
        await pilot.pause()
        restored_count = len(list(content.query(Static)))
        assert restored_count == all_count
```

### T11 — /commands slash command calls show_overlay()

> **Dependency:** This test uses `_submit(pilot, app, text)`, a helper already
> defined in `test_slash_command_overlays.py`.  New tests appended to that
> file can use it without redefinition.

```python
@pytest.mark.asyncio
async def test_commands_slash_command_calls_show_overlay():
    from unittest.mock import patch
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        with patch.object(ov, "show_overlay", wraps=ov.show_overlay) as mock_show:
            await _submit(pilot, app, "/commands")
            await pilot.pause()
            mock_show.assert_called_once()
```

### T12 — filter is case-insensitive

```python
@pytest.mark.asyncio
async def test_commands_overlay_filter_case_insensitive():
    app = _make_app()
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        ov = app.query_one(CommandsOverlay)
        ov.show_overlay()
        await pilot.pause()
        inp = ov.query_one("#commands-search", Input)
        content = ov.query_one("#commands-content", Vertical)
        # Use handler directly — programmatic inp.value does not fire on_input_changed
        ov.on_input_changed(Input.Changed(inp, "HELP"))
        await pilot.pause()
        count_upper = len(list(content.query(Static)))
        ov.on_input_changed(Input.Changed(inp, "help"))
        await pilot.pause()
        count_lower = len(list(content.query(Static)))
        assert count_upper == count_lower
        assert count_upper > 0
```

### T13 — q binding present and non-priority

```python
def test_commands_overlay_q_binding_present():
    bindings = {b.key: b for b in CommandsOverlay.BINDINGS}
    assert "q" in bindings
    assert bindings["q"].priority is False
```

---

## What NOT to Change

- `tui_help_lines()` in `hermes_cli/commands.py` — data source unchanged.
- `COMMANDS_BY_CATEGORY` — used only by `HelpOverlay`, unrelated.
- `HelpOverlay` — untouched by this spec.
- `_dismiss_all_info_overlays()` in `HermesApp` — `CommandsOverlay` is already
  registered there; no changes needed.
- The `--visible` class toggle pattern used across all info overlays — kept as-is.
- `action_dismiss()` body — unchanged.
- Test IDs 12, 13, 26 in `test_slash_command_overlays.py` — must continue to
  pass. (Test 13 currently checks `has_class("--visible")` after `/commands`;
  that still works because `show_overlay()` calls `add_class("--visible")`.)
