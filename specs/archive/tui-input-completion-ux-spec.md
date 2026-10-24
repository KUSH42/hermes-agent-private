# TUI Input Bar & Completion UX Spec

**Date:** 2026-04-20  
**Branch target:** `feat/tool-panel-v4` (or new branch from `main`)  
**Scope:** `hermes_cli/tui/input_widget.py`, `completion_overlay.py`,
`completion_list.py`, `completion_context.py`, `path_search.py`,
`preview_panel.py` and minimal CSS/config touches.  
**Test target:** ~55 new tests across `tests/tui/test_input_completion_ux.py`
(new file) and additions to existing input/completion test files.

---

## Problem statement

The input bar, tab-completion, and file-preview subsystems have 16 UX
deficiencies spanning discoverability, correctness, and visual polish.  Two
are P0 (completely missing features), seven are P1 (high friction), seven
are P2 (polish/edge-case).

---

## Issues

### A — Input bar

#### A1 · No idle placeholder / affordance  **P1**

`HermesInput.__init__` accepts `placeholder` but only injects it as spinner
text while the agent runs.  Empty input shows a blank cursor.  First-time
users have no indication of available triggers.

**Fix:** Inject a static placeholder string when `placeholder=""` is passed
by the caller:

```
Type a message… · / commands · @file · Shift+Enter for newlines
```

Placeholder is hidden automatically by `TextArea` once the widget contains text.
While the widget is empty and focused the placeholder remains visible — this is
standard affordance behaviour.  Caller (`app.py` compose) passes `placeholder=""`
unchanged — the default fills in.

**Implementation:** Store as `self._idle_placeholder` in `__init__`; set
`self.placeholder = self._idle_placeholder` immediately after `super().__init__()`.
`app.py:1648` currently restores `widget.placeholder = ""` when agent stops —
change that line to `widget.placeholder = getattr(widget, "_idle_placeholder", "")`.
No `on_focus`/`on_blur` override needed; TextArea hides the placeholder while
the widget has text.

#### A2 · Ghost text dead in multiline mode  **P1**

`update_suggestion()` exits early when `"\n" in current` (`input_widget.py:~558`).
Any Shift+Enter to compose a multiline prompt silently disables history
prediction for the rest of that session.

**Fix:** Re-enable ghost text for multiline input when the cursor is on the
**last line** and at its end.  Suggestion matches against `text.rsplit("\n", 1)[-1]`
(last line only) and full history entries that end with that suffix.

Revised guard:
```python
last_line = current.rsplit("\n", 1)[-1]
# No ghost text when last line is empty — would match any multiline entry
if not last_line:
    self.suggestion = ""
    return
row, col = self.cursor_location
total_rows = current.count("\n")
if row != total_rows or col != len(last_line):
    self.suggestion = ""
    return
# search history for entries whose last line starts with last_line
# Note: single-line history entries can match multiline input's last line;
# this is acceptable UX — completing the current line from any history entry.
for entry in reversed(self._history):
    entry_last = entry.rsplit("\n", 1)[-1]
    if entry_last.startswith(last_line) and entry_last != last_line:
        self.suggestion = entry_last[len(last_line):]
        return
self.suggestion = ""
```

Tab still calls `action_cursor_right()` to accept — no change there.

#### A3 · Tab ambiguity: ghost text vs completion overlay  **P1**

When a completion overlay is open AND a ghost text suggestion is visible, both
compete for Tab.  Overlay wins (`_completion_overlay_visible()` check fires
first) but the user has no indication which action Tab will perform.

**Fix — two parts:**

1. **Clear ghost text while overlay is open.**  In `_show_completion_overlay()`,
   set `self.suggestion = ""`.  In `_hide_completion_overlay()`, call
   `self.update_suggestion()` to restore it.

2. **Status hint** (see also C1): show key hint in the status bar when the
   overlay is active.  Wired via a new `_completion_hint: reactive[str] =
   reactive("")` declared on `HermesApp` (same pattern as `_browse_hint`).
   In `StatusBar.on_mount`, add `self.watch(app, "_completion_hint", self.refresh)`
   to the same block that watches `_browse_hint` (same pattern).
   In `StatusBar.render()`, in the `else` (idle) branch, check
   `_completion_hint = getattr(app, "_completion_hint", "")` — if non-empty,
   render it as `state_t` instead of the rotating idle tips.
   `HermesInput._show_completion_overlay()` adds before returning:
   ```python
   try:
       self.app._completion_hint = "Tab accept · ↑↓ navigate · Esc dismiss"
   except Exception:
       pass
   ```
   `HermesInput._hide_completion_overlay()` adds before returning:
   ```python
   try:
       self.app._completion_hint = ""
   except Exception:
       pass
   ```

#### A4 · `max-height: 3` no-expand  **P2**

3-row hard limit with no way to expand for long prompts.

**Fix:** Add a keyboard shortcut `ctrl+shift+up` / `ctrl+shift+down` to
increment/decrement `max-height` between 3 and 10.  Store current override as
`_input_height_override: int = 3` on `HermesInput` (initialized to 3, the
default).  Handle in `_on_key` before `await super()._on_key(event)`:

```python
if key == "ctrl+shift+up":
    event.prevent_default()
    self._input_height_override = min(10, self._input_height_override + 1)
    self.styles.max_height = self._input_height_override
    return
if key == "ctrl+shift+down":
    event.prevent_default()
    self._input_height_override = max(3, self._input_height_override - 1)
    self.styles.max_height = self._input_height_override
    return
```

Reset in `action_submit()`: `self._input_height_override = 3; self.styles.max_height = 3`.
No watcher needed — height is updated inline in the key handler.

#### A5 · History navigation resets undo  **P2**

`self.value = self._history[idx]` calls `load_text()`, which resets undo
checkpoints.  Any edit within a history entry is lost when navigating away.

**Fix:** Use `TextArea.replace()` instead of `load_text()` for history recall,
preserving the undo ring.  TextArea `replace` signature:
`replace(text, from_location, to_location)`.  Compute end of document from
`self.document` before replacing.

```python
def _history_load(self, text: str) -> None:
    doc = self.document
    last_row = doc.line_count - 1
    last_col = len(doc.get_line(last_row))
    self.replace(text, (0, 0), (last_row, last_col))
    new_last_row = text.count("\n")
    new_last_col = len(text.rsplit("\n", 1)[-1])
    self.move_cursor((new_last_row, new_last_col))
```

Replace every `self.value = self._history[...]` and
`self.value = self._history_draft` call with `self._history_load(...)`.
There are four call-sites: `~602`, `~616`, `~619` (history_draft), and `~679`
inside `_rev_search_find`.  Remove the subsequent
`self.cursor_position = len(self.value)` lines — `_history_load` positions
the cursor.

---

### B — Slash command completions

#### B1 · No description in overlay  **P0**

When `--slash-only` mode is active, `PreviewPanel` is hidden (`completion_overlay.py:71`).
Slash commands show only names — no description, no usage hint.

**Fix:** Replace hidden PreviewPanel with a `SlashDescPanel` for slash-only
mode.  `SlashDescPanel` is a `RichLog` subclass that displays the description
for the currently highlighted `SlashCandidate`.

1. Add `description: str = ""` field to `SlashCandidate` dataclass.

2. Keep `HermesInput.set_slash_commands(names: list[str])` signature unchanged
   (app.py accesses `inp._slash_commands` directly as a list).  Add
   `self._slash_descriptions: dict[str, str] = {}` to `__init__`.  Add a
   separate method `set_slash_descriptions(descs: dict[str, str])` that stores
   `self._slash_descriptions = descs`.  In `_show_slash_completions`, build:
   `SlashCandidate(display=c, command=c, description=self._slash_descriptions.get(c, ""))`.

3. `SlashDescPanel(RichLog)` defined in `completion_overlay.py`:
   - Add `from .path_search import SlashCandidate` at module level in
     `completion_overlay.py` — no import cycle exists (`path_search.py`
     does not import from `completion_overlay.py`).
   - `__init__`: `super().__init__(markup=True, wrap=True, auto_scroll=False)`
   - `on_mount`: `self.watch(self.app, "highlighted_candidate", self._on_candidate)`
   - `_on_candidate(c)`: if `isinstance(c, SlashCandidate)`,
     `self.clear(); self.write(f"[bold]{c.command}[/bold]\n\n{c.description or '(no description)'}");`
     else `self.clear()`.
   - No `candidate` reactive needed — watches app reactive directly.

4. `CompletionOverlay` compose: mount `PreviewPanel`, then `SlashDescPanel`
   in `_ContentRow`.  Add CSS rules to `CompletionOverlay.DEFAULT_CSS`:
   ```css
   CompletionOverlay:not(.--slash-only) SlashDescPanel { display: none; }
   CompletionOverlay.--slash-only PreviewPanel { display: none; }
   CompletionOverlay.--slash-only SlashDescPanel { display: block; width: 60%; }
   CompletionOverlay.--narrow.--slash-only SlashDescPanel { display: none; }
   ```
   The last rule hides the description panel on narrow terminals in slash mode
   (same treatment as PreviewPanel in path mode).

5. `HermesApp._populate_slash_commands()`: after `inp.set_slash_commands(names)`,
   also call:
   ```python
   descs: dict[str, str] = {}
   for cmd in COMMAND_REGISTRY:
       descs[f"/{cmd.name}"] = cmd.description
       for alias in getattr(cmd, "aliases", []):
           descs[f"/{alias}"] = cmd.description
   inp.set_slash_descriptions(descs)
   ```
   Covers all commands including `gateway_only` (same set as the names list
   passed to `set_slash_commands`).  No filter needed — descriptions are only
   shown for entries already in the completion list.
   No change needed to `watch_highlighted_candidate` — `SlashDescPanel`
   subscribes to the reactive directly via `on_mount`.

#### B2 · "Did you mean" flash fires on every keystroke  **P1**

`_show_slash_completions()` calls `app._flash_hint()` for unknown slash
fragments on every `_update_autocomplete()` call, which fires on every
keypress (`input_widget.py:~781`).  Typing `/foo` fires three flashes.

**Fix:** Debounce the flash.  Track `_last_slash_hint_fragment: str = ""`
on `HermesInput`.  Only call `_flash_hint()` when the fragment changes:

```python
if hint and fragment != self._last_slash_hint_fragment:
    self._last_slash_hint_fragment = fragment
    try:
        self.app._flash_hint(hint, duration)
    except Exception:
        pass
```

Reset `_last_slash_hint_fragment = ""` in `action_submit()` and
`_hide_completion_overlay()`.

---

### C — Path completion

#### C1 · Trigger undiscoverable  **P1**

Users have no way to know that `@`, `./`, `../`, `~/`, or `/path` trigger path
completion.  No hint, no affordance, no docs visible at the input.

**Fix:** Two surfaces:

1. **Idle placeholder** (A1 above) includes `@file` trigger hint.

2. **Status bar hint** while completion overlay is visible.  When path
   completion is active, `StatusBar` shows:
   ```
   Tab accept · ↑↓ navigate · Esc dismiss
   ```
   via the `_completion_hint` reactive introduced in A3.

#### C2 · Auto-dismiss threshold 4 chars  **P1**

`_maybe_schedule_auto_close()` guard: `if len(self.current_query) >= 4`
(`completion_list.py:230`).  Queries of 1–3 chars with no results leave the
overlay open indefinitely.

**Fix:** Remove the length guard entirely.  Auto-close fires for any empty
result after search completes, after 1.5 s:

```python
def _maybe_schedule_auto_close(self) -> None:
    """Schedule auto-dismiss if walk done and no items."""
    self._cancel_auto_close()
    if self.items or self.searching:
        return
    # no threshold — any empty result schedules close
    self._auto_close_timer = self.set_timer(1.5, self._fire_auto_dismiss)
```

Update the docstring — the current one says `query ≥ 4 chars` which is stale
after this fix.

#### C3 · Highlight wraps around on bounds  **P2**

`(clist.highlighted + delta) % len(clist.items)` wraps silently
(`input_widget.py:~932`).  Down at last item → item 0.  Causes accidental
accept of wrong item.

**Fix:** Clamp at bounds:

```python
def _move_highlight(self, delta: int) -> None:
    try:
        clist = self.screen.query_one(VirtualCompletionList)
    except NoMatches:
        return
    if not clist.items:
        return
    clist.highlighted = max(0, min(len(clist.items) - 1, clist.highlighted + delta))
```

#### C4 · Hardcoded ignore set in path walker  **P2**

`IGNORE = {".git", "node_modules", ...}` is baked into `PathSearchProvider._walk`
(`path_search.py:121`).  No config hook.  `vendor/`, `target/`, `out/`, `.tox/`
all scanned.

**Fix:**

1. Add `"path_search_ignore": [".git", "node_modules", "__pycache__", ".venv", "dist", "build"]`
   to `DEFAULT_CONFIG["terminal"]` in `config.py`.

2. `PathSearchProvider.search()` gains an optional `ignore: frozenset[str] | None = None`
   parameter passed down to `_walk()`.  Inside `_walk`, replace the hardcoded
   `IGNORE` constant with an explicit None check:
   ```python
   _ignore = ignore if ignore is not None else frozenset({
       ".git", "node_modules", "__pycache__", ".venv", "dist", "build"
   })
   ```
   Use `_ignore` (not the parameter directly) for the rest of `_walk`.
   Do **not** use `ignore or {hardcoded}` — an empty `frozenset()` is falsy
   and would incorrectly fall through to the hardcoded set.

3. `HermesApp.__init__`: set default `self._path_search_ignore: frozenset[str] | None = None`.
   **Do not use `frozenset()` as default** — it is falsy, so `ignore or {hardcoded}`
   in `_walk` would treat an explicit empty config list `[]` (meaning "ignore nothing")
   identically to the unset case.  `None` is the correct sentinel for "not yet configured".
   In `cli.py`, alongside the existing `_scroll_lines` wiring:
   ```python
   _raw_ignore = CLI_CONFIG.get("terminal", {}).get(
       "path_search_ignore",
       [".git", "node_modules", "__pycache__", ".venv", "dist", "build"],
   )
   _tui_app._path_search_ignore = frozenset(_raw_ignore)
   ```
   Config values are wired from `cli.py` into HermesApp as plain attrs — same
   pattern as `_scroll_lines`.  `HermesApp.__init__` only sets the default.

4. `HermesInput._fire_path_search()` reads `getattr(self.app, "_path_search_ignore", None)`
   and passes it through to `provider.search(..., ignore=...)`.

#### C5 · `insert_text` ≠ `display` no indicator  **P2**

`PathCandidate` has `display` and `insert_text` which can differ (e.g.
display = `src/main.py`, insert = `@src/main.py`).  List shows only `display`.
User doesn't know what will be inserted.

**Fix:** In `_styled_candidate()`, when `c.insert_text and c.insert_text != c.display`,
append a dim suffix showing the insert string:

```python
if (
    not selected
    and isinstance(c, PathCandidate)
    and c.insert_text
    and c.insert_text != c.display
):
    t.append(f"  →  {c.insert_text}", style=Style(dim=True, color="#888888"))
```

Guard `not selected` — the selected row reverses style so the suffix would
be illegible; hiding it on selection is also cleaner.

---

### D — File preview

#### D1 · Blank preview for directories  **P0**

`PreviewPanel._load_preview()` calls `path.stat().st_size` on a dir, reads 0
bytes, gets empty string → blank `RichLog` (`preview_panel.py:140`).

**Fix:** Before the size check, test `path.is_dir()`.  Call `list(path.iterdir())`
once to avoid triple-iteration:

```python
path = Path(abs_path)
if path.is_dir():
    try:
        all_entries = sorted(path.iterdir(), key=lambda e: (not e.is_dir(), e.name))
        lines = []
        for entry in all_entries[:40]:
            prefix = "d " if entry.is_dir() else "  "
            lines.append(f"{prefix}{entry.name}")
        if len(all_entries) > 40:
            lines.append(f"  … ({len(all_entries)} total)")
        text = "\n".join(lines) if lines else "(empty directory)"
    except OSError as e:
        text = f"(cannot read directory: {e})"
    if not worker.is_cancelled:
        self.post_message(self.PlainReady(abs_path, text))
    return
```

No emoji prefixes — emoji cell-width varies across terminals; ASCII `d ` /
`  ` is reliable.

Use `PlainReady` (plain text, no syntax highlight) for directory listings.

#### D2 · 40/60 split cramped on narrow terminals  **P1**

`_ContentRow` CSS: list 40%, preview 60% — hardcoded, no responsive breakpoint
(`completion_overlay.py:44-47`).  On 80-col terminal: list ~30 chars (truncates
most paths).

**Fix:** Add a `--narrow` CSS class that `CompletionOverlay` applies/removes
via `on_resize`.  Add `from textual import events` to `completion_overlay.py`
imports:

```python
def on_resize(self, event: events.Resize) -> None:
    self.set_class(event.size.width < 100, "--narrow")
```

CSS (added to `CompletionOverlay.DEFAULT_CSS`, combined with B1 additions):
```css
CompletionOverlay.--narrow _ContentRow > PreviewPanel { display: none; }
CompletionOverlay.--narrow _ContentRow > VirtualCompletionList { width: 100%; }
```

Preview is hidden below 100 cols; list takes full width.  SlashDescPanel is
handled by the `--narrow.--slash-only` rule documented in B1.

#### D3 · Preview syntax theme ignores light skins  **P2**

`theme = "monokai"` and `background = "#1e1e1e"` as hardcoded fallbacks
(`preview_panel.py:105-106`).  Light-skin users get dark preview.

**Fix:** Add a light/dark detection in the fallback path.  If no
`preview-syntax-theme` CSS var is set, detect by checking luminance of
`app-bg`.  Inline a minimal hex parser — do **not** import `_parse_rgb` from
`animation.py` (it is a private helper):

```python
def _hex_luminance(hex_color: str) -> float:
    """WCAG relative luminance from a #rrggbb string.  Returns 0–255 scale."""
    h = hex_color.lstrip("#")
    if len(h) == 6:
        try:
            r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        except ValueError:
            pass
    return 0.0  # fallback → treat as dark
```

Add `_hex_luminance` at module level in `preview_panel.py`.  Then:

```python
try:
    css = self.app.get_css_variables()
    theme = css.get("preview-syntax-theme", "")
    background = css.get("app-bg", "#1e1e1e")
    if not theme:
        theme = "monokai" if _hex_luminance(background) < 128 else "default"
except Exception:
    theme = "monokai"
    background = "#1e1e1e"
```

#### D4 · Overflow badge viewport-unaware  **P2**

`n - 13 more matches` hardcodes 13 as the visible row count (`completion_list.py:253`).
Terminal resize doesn't update it.

**Fix:** Replace the hardcoded `13` with the actual virtual list height.
Guard against `size.height == 0` (fires before first layout):

```python
def _update_overflow_badge(self) -> None:
    from textual.css.query import NoMatches
    from textual.widgets import Static
    try:
        badge = self.app.query_one("#overflow-badge", Static)
    except NoMatches:
        return
    n = len(self.items)
    visible = self.size.height if self.size.height > 0 else 13
    if n > visible:
        badge.update(f"[dim]  ↓ {n - visible} more matches[/dim]")
        badge.display = True
    else:
        badge.display = False

def on_resize(self, _event: object) -> None:
    self._update_overflow_badge()
```

---

## Implementation plan

### Phase 1 — P0 fixes (2 issues, ~8 tests)

1. **B1** — `SlashDescPanel` + `description` on `SlashCandidate` + overlay CSS
2. **D1** — Directory listing in `PreviewPanel._load_preview`

### Phase 2 — P1 fixes (7 issues, ~32 tests)

3. **A1** — Default idle placeholder
4. **A2** — Multiline ghost text
5. **A3** — Ghost text cleared while overlay open; `_completion_hint` reactive + StatusBar
6. **B2** — Debounce slash "did you mean" flash
7. **C1** — Status bar hint wired from A3
8. **C2** — Remove auto-dismiss threshold
9. **D2** — Narrow-terminal responsive breakpoint

### Phase 3 — P2 polish (7 issues, ~15 tests)

10. **A4** — `ctrl+shift+up/down` input expand
11. **A5** — History recall via `replace()` not `load_text()`
12. **C3** — Clamp highlight instead of wrap
13. **C4** — Configurable ignore set
14. **C5** — Insert text indicator suffix
15. **D3** — Light/dark theme detection
16. **D4** — Viewport-aware overflow badge

---

## File ownership

| File | Changes |
|------|---------|
| `hermes_cli/tui/input_widget.py` | A1–A5, B2, C1–C5 |
| `hermes_cli/tui/completion_overlay.py` | B1 (SlashDescPanel), D2 |
| `hermes_cli/tui/completion_list.py` | C2, D4 |
| `hermes_cli/tui/completion_context.py` | No change |
| `hermes_cli/tui/path_search.py` | C4 (ignore param), SlashCandidate.description |
| `hermes_cli/tui/preview_panel.py` | D1, D3 |
| `hermes_cli/tui/app.py` | A1 (placeholder restore), A3 (_completion_hint reactive), B1 (set_slash_descriptions call), C4 (_path_search_ignore) |
| `hermes_cli/tui/widgets.py` | A3 (StatusBar.render _completion_hint) |
| `hermes_cli/config.py` | C4 (path_search_ignore default) |
| `cli.py` | C4 (_path_search_ignore wiring) |
| `tests/tui/test_input_completion_ux.py` | new, ~55 tests |

---

## Test plan

### Phase 1 (~8 tests)

- `TestSlashDescPanel`: description shown on hover, "no description" fallback,
  panel hidden in path mode, panel visible in slash mode, narrow+slash hides panel
- `TestDirectoryPreview`: dir shows listing, sorted dirs-first, empty dir,
  scandir error → fallback text, 40-entry cap

### Phase 2 (~32 tests)

- `TestIdlePlaceholder`: placeholder visible on empty input; hidden once text
  is non-empty; restored after submit; agent-stop restores idle placeholder
  (not blank string)
- `TestNarrowTerminalResponsive`: resize to <100 cols hides preview,
  resize back shows it
- `TestMultilineGhostText`: ghost text matches last line of multiline input,
  cursor not at end = no ghost, empty last line = no ghost, partial match = correct suffix,
  single-line history entry matches multiline input's last line correctly
- `TestTabAmbiguity`: ghost text cleared when overlay shown, restored on hide,
  `_completion_hint` updated on show/hide
- `TestSlashFlashDebounce`: flash fires once per fragment, not per keystroke;
  reset on submit
- `TestStatusHint`: status bar shows correct hint string when overlay visible vs
  ghost text only vs neither
- `TestAutoDismissNoThreshold`: 2-char query with no results auto-closes after
  1.5 s; 1-char too; still-searching = no close

### Phase 3 (~15 tests)

- `TestInputExpand`: ctrl+shift+up increments height, ctrl+shift+down decrements,
  clamped [3,10], resets on submit
- `TestHistoryUndoPreserved`: replace() used, undo after history recall works
- `TestHighlightClamp`: Down at last item stays at last item; Up at first stays at 0
- `TestPathSearchIgnoreConfig`: custom ignore frozenset passed to walker,
  default config value round-trips
- `TestInsertTextIndicator`: suffix shown when insert_text ≠ display,
  absent when equal
- `TestLightThemePreview`: luminance-based theme selection returns "default" for
  light bg, "monokai" for dark
- `TestOverflowBadgeViewport`: badge shows n - size.height, updates on resize

---

## Non-goals

- Ctrl+Space explicit completion trigger (deferred — requires broader input event rework)
- History search in completion overlay (separate spec: history-session-ux)
- Input bar resize via drag (UI complexity, deferred)
- Preview pane for images/PDF (out of scope — kitty graphics spec covers inline)
