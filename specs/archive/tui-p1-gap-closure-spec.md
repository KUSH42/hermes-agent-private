# TUI P1 Gap Closure Specification
## Hermes TUI — Completion + Overlay Polish Pass

**Status:** Draft 2026-04-12
**Scope:** All open P1 items from the Completion UI design spec and the Overlay layer design spec.  
No P2 items.  All changes are surgical — no refactors outside the touched functions.

---

## 0. Summary Table

| ID | Area | File(s) | Effort | Tests |
|---|---|---|---|---|
| C-A | Completion perf instrumentation | `input_widget.py`, `completion_list.py` | Tiny | 0 new (log-level only) |
| C-B | Enter: instant overlay dismiss | `input_widget.py` | Tiny | 1 new |
| C-C | `HERMES_COMPLETION_BATCH_SIZE` clamping | `path_search.py` | Small | 2 new |
| C-D | Slash fuzzy on descriptions | `path_search.py`, `input_widget.py`, `app.py` | Medium | 3 new |
| C-E | Scroll position preservation | `completion_list.py` | Small | 2 new |
| O-A | SudoWidget / SecretWidget peek toggle | `widgets.py`, `hermes.tcss` | Medium | 3 new |
| O-B | UndoConfirmOverlay echo truncation | `widgets.py` | Tiny | 1 new |
| O-C | Countdown strip color lerp | `widgets.py` | Small | 2 new |
| O-D | KeymapOverlay single-column ≤80 cols | `widgets.py` | Small | 1 new |
| O-E | `HERMES_ICONS=emoji` env probe | `app.py`, `constants.py` | Medium | 3 new |

**Total new tests target: ~18.** Current baseline: 861.

---

## 1. Completion Items

### C-A: Performance instrumentation

**Spec reference:** Completion spec §8 / P1-A

**Current gap:** `measure("input._update_autocomplete")` exists but the hot path starts one call earlier (at `watch_value`) and `render_line` is uninstrumented.

**Changes:**

`input_widget.py:watch_value`:
```python
def watch_value(self, value: str) -> None:
    with measure("completion.on_keypress", budget_ms=16.0):
        self._update_autocomplete()
```
Wraps the entire trigger-to-show pipeline. The existing `measure("input._update_autocomplete")` inside `_update_autocomplete` becomes the inner span; the outer span covers the `detect_context` call plus any CSS class changes.

`completion_list.py:render_line`:
```python
def render_line(self, y: int) -> Strip:
    with measure("completion.render_line", budget_ms=0.5, silent=True):
        ...  # existing body
```
`silent=True` — only logs when over-budget so normal 60fps repaints don't flood the log.

**No new tests.** Instrumentation is observable only via `TEXTUAL_LOG=1`; not testable in headless Pilot.

---

### C-B: Enter key — instant overlay dismiss before submit

**Spec reference:** Completion spec P1-B

**Current gap:** `action_submit()` calls `_hide_completion_overlay()` which does `overlay.remove_class("--visible")`. The overlay's CSS has `transition: opacity 0.08s` so the fade runs concurrently with submit. The `Input.Submitted` message fires and the next prompt appears while the overlay is still mid-fade.

**Fix:** After `remove_class("--visible")`, set `overlay.display = False` directly to skip the CSS transition.

`input_widget.py:_hide_completion_overlay` — add `instant` parameter:
```python
def _hide_completion_overlay(self, *, instant: bool = False) -> None:
    if self._path_debounce_timer is not None:
        self._path_debounce_timer.stop()
        self._path_debounce_timer = None
    self._set_searching(False)
    try:
        overlay = self.screen.query_one(CompletionOverlay)
    except NoMatches:
        return
    overlay.remove_class("--visible")
    overlay.remove_class("--slash-only")
    if instant:
        overlay.display = False   # skip opacity transition
```

`input_widget.py:action_submit` — pass `instant=True`:
```python
self._hide_completion_overlay(instant=True)
```

**New test (1):** `test_enter_dismisses_overlay_instantly`
```python
# Set up overlay visible, then submit — assert overlay.display is False immediately
# after action_submit() returns (no timer wait needed).
```

---

### C-C: `HERMES_COMPLETION_BATCH_SIZE` clamping

**Spec reference:** Completion spec §8 / P1-C  
**Valid range:** 10–500. Default: 512 is outside this range per spec → clamp default to 200.

**Fix:** Replace the module-level `BATCH = 512` constant in `path_search.py` with a parsed value from the env var.

`path_search.py` — add at module level (before `PathSearchProvider`):
```python
import sys

def _parse_batch_size() -> int:
    raw = os.environ.get("HERMES_COMPLETION_BATCH_SIZE", "").strip()
    if not raw:
        return 200   # default; balances first-batch latency vs. fuzzy-rank cost
    try:
        val = int(raw)
    except ValueError:
        print(
            f"[hermes] HERMES_COMPLETION_BATCH_SIZE invalid ({raw!r}): "
            "expected integer 10–500, using 200",
            file=sys.stderr,
        )
        return 200
    clamped = max(10, min(500, val))
    if clamped != val:
        print(
            f"[hermes] HERMES_COMPLETION_BATCH_SIZE {val} out of range [10, 500], "
            f"clamped to {clamped}",
            file=sys.stderr,
        )
    return clamped

_BATCH_SIZE: int = _parse_batch_size()
```

In `_walk`:
```python
# Remove: BATCH = 512
BATCH = _BATCH_SIZE   # replaces hardcoded constant
```

**New tests (2):**

`test_batch_size_clamping_low` — monkeypatch `os.environ["HERMES_COMPLETION_BATCH_SIZE"] = "5"`, reload `_parse_batch_size()`, assert returns 10 and emits stderr warning.

`test_batch_size_invalid` — monkeypatch with `"notanint"`, assert returns 200 and emits warning.

Note: `_BATCH_SIZE` is computed at import time, so tests must call `_parse_batch_size()` directly rather than testing the module-level constant.

---

### C-D: Slash fuzzy match on descriptions

**Spec reference:** Completion spec §2.2 / P1-D

**Current gap:** `SlashCandidate.display` equals the command name only. Typing `"staged"` does not match `/commit` even though its description says "Commit staged changes." `set_slash_commands` accepts `list[str]`; no description data is threaded through.

**Changes in three files:**

**`path_search.py`:** Add `description` and `category` fields to `SlashCandidate`:
```python
@dataclass(frozen=True, slots=True)
class SlashCandidate(Candidate):
    command: str = ""        # canonical name, e.g. "/help"
    description: str = ""   # human-readable, e.g. "Show help and keybindings"
    category: str = ""      # badge text, e.g. "session"; empty → no badge
```
`display` is still the first field (inherited from `Candidate`). It is set to the full formatted row (command + padded description + category) so `fuzzy_rank` scores against everything at once and `match_spans` highlight correctly.

**`input_widget.py`:**

`set_slash_commands` — accept both plain strings (backward compat for tests) and `SlashCandidate` objects:
```python
def set_slash_commands(self, commands: list["SlashCandidate | str"]) -> None:
    """Set slash commands for autocomplete.

    Accepts bare command strings (test convenience) or full SlashCandidate objects.
    Plain strings become candidates with empty description and category.
    """
    from .path_search import SlashCandidate as _SC
    result: list[_SC] = []
    for c in commands:
        if isinstance(c, str):
            name = c if c.startswith("/") else f"/{c}"
            result.append(_SC(display=name, command=name))
        else:
            result.append(c)
    self._slash_command_defs: list[_SC] = result
    self._slash_commands = [c.command for c in result]  # kept for backward compat
```

`_show_slash_completions` — use `_slash_command_defs` and format `display` as a full row:
```python
def _show_slash_completions(self, fragment: str) -> None:
    from .path_search import SlashCandidate as _SC
    defs = getattr(self, "_slash_command_defs", None)
    if not defs:
        self._hide_completion_overlay()
        return

    # Build display-formatted candidates: "/command   description          category"
    # display spans command + description so fuzzy can match either.
    def _fmt(c: _SC) -> _SC:
        cmd_col = f"{c.command:<14}"           # left-pad to 14 chars
        desc_col = c.description[:36] if c.description else ""  # cap for layout
        cat = f"  {c.category}" if c.category else ""
        display = f"{cmd_col}{desc_col}{cat}".rstrip()
        return dataclasses.replace(c, display=display)

    formatted = [_fmt(c) for c in defs]
    with measure("slash_completions.fuzzy_rank", budget_ms=2.0, silent=True):
        ranked = fuzzy_rank(fragment, formatted, limit=50)

    if not ranked:
        # ... existing hint flash logic (unchanged) ...
        self._hide_completion_overlay()
        return
    self._set_overlay_mode(slash_only=True)
    self._push_to_list(ranked)
    self._show_completion_overlay()
```

Add `import dataclasses` to `input_widget.py` imports.

**`app.py::_populate_slash_commands`** — build `SlashCandidate` objects from `COMMAND_REGISTRY`:
```python
from hermes_cli.tui.path_search import SlashCandidate as _SC

def _populate_slash_commands(self) -> None:
    try:
        from hermes_cli.commands import COMMAND_REGISTRY
        from hermes_cli.tui.path_search import SlashCandidate as _SC_
        candidates: list[_SC_] = []
        for cmd in COMMAND_REGISTRY:
            cat = getattr(cmd, "category", "")
            desc = getattr(cmd, "description", "")
            candidates.append(_SC_(
                display=f"/{cmd.name}",   # _fmt() in _show_slash_completions sets real display
                command=f"/{cmd.name}",
                description=desc,
                category=cat,
            ))
            for alias in getattr(cmd, "aliases", []):
                candidates.append(_SC_(
                    display=f"/{alias}",
                    command=f"/{alias}",
                    description=f"{desc} (alias for /{cmd.name})",
                    category=cat,
                ))
        inp = self.query_one(HermesInput)
        inp.set_slash_commands(candidates)
    except (NoMatches, Exception):
        pass
```

**New tests (3):**

`test_slash_matches_command_name` — `/help` in list, fragment `"hel"` → matches.  
`test_slash_matches_description` — candidate has description `"Show help and keybindings"`, fragment `"keybind"` → matches.  
`test_slash_backward_compat_plain_strings` — `set_slash_commands(["/help"])` (plain string) → `/help` appears in list without error.

---

### C-E: Scroll position preservation on batch replace

**Spec reference:** Completion spec §2.3 / P1-E

**Current gap:** `watch_items` always sets `self.highlighted = 0 if new else -1`. When a new fuzzy batch arrives with the same previously-selected file, selection jumps to the top.

**Fix in `completion_list.py:watch_items`:**
```python
def watch_items(
    self,
    old: "tuple[Candidate, ...]",
    new: "tuple[Candidate, ...]",
) -> None:
    if new and not old:
        self._refresh_fuzzy_color()

    # Preserve selection if previously-highlighted item still present.
    # Match by display label (no unique ID on Candidate).
    new_highlighted = 0 if new else -1
    if new and 0 <= self.highlighted < len(old):
        prev_display = old[self.highlighted].display
        for i, c in enumerate(new):
            if c.display == prev_display:
                new_highlighted = i
                break

    width = max((len(c.display) for c in new), default=0) + 2
    self.virtual_size = Size(width, len(new))
    self.highlighted = new_highlighted
    self.refresh()
    self._update_overflow_badge()
    if new:
        self._cancel_auto_close()
    elif not self.searching:
        self._maybe_schedule_auto_close()
```

**New tests (2):**

`test_scroll_preservation_item_still_present` — push items A/B/C with B highlighted; push new items D/B/E; assert `highlighted == 1` (B at new index 1).

`test_scroll_preservation_item_gone` — push items A/B/C with B highlighted; push new items A/C/D (B absent); assert `highlighted == 0` (fallback to 0).

---

## 2. Overlay Items

### O-A: SudoWidget / SecretWidget peek toggle

**Spec reference:** Overlay spec P1-A

**Design:** `Alt+P` reveals the masked password in plain text for visual verification. Keypress or blur immediately re-masks. This is a quality-of-life feature for long passwords where users want to confirm what they typed.

**Changes in `widgets.py`:**

Both `SudoWidget` and `SecretWidget` contain a `password=True` `Input` for the masked field. Add:

1. A `BINDINGS` entry `Binding("alt+p", "toggle_peek", "Peek", show=False, priority=True)` on each widget.

2. `action_toggle_peek(self)`:
```python
def action_toggle_peek(self) -> None:
    """Alt+P — toggle password visibility."""
    try:
        inp = self.query_one(".secret-input", Input)
    except NoMatches:
        return
    currently_masked = inp.password
    inp.password = not currently_masked
    if not currently_masked:
        # Was shown; now hidden — nothing more to do.
        return
    # Now shown — re-mask on next keypress or blur.
    self.add_class("--peeking")
```

3. `on_key` handler re-masks on any keypress while peeking:
```python
def on_key(self, event: events.Key) -> None:
    if self.has_class("--peeking") and event.character:
        self._remask()

def on_blur(self) -> None:
    if self.has_class("--peeking"):
        self._remask()

def _remask(self) -> None:
    self.remove_class("--peeking")
    try:
        inp = self.query_one(".secret-input", Input)
        inp.password = True
    except NoMatches:
        pass
```

4. Add CSS class `.secret-input` to the masked Input in both widgets' `compose()`.

`hermes.tcss` — add hint text for peek affordance:
```tcss
SudoWidget.--peeking .secret-input,
SecretWidget.--peeking .secret-input {
    color: $warning;   /* subtle tint while exposed */
}
```

**New tests (3):**

`test_sudo_peek_toggle` — Alt+P shows plain text; assert `inp.password == False`; Alt+P again; assert `inp.password == True`.  
`test_secret_peek_remask_on_key` — peek open; simulate any character key; assert `inp.password == True`.  
`test_secret_peek_remask_on_blur` — peek open; blur widget; assert `inp.password == True`.

---

### O-B: UndoConfirmOverlay echo text — 80-char truncation

**Spec reference:** Overlay spec P1-B

**Current gap:** The echo text (the user's last message, displayed as context for what the undo will delete) may be rendered at arbitrary length. The spec says truncate at 80 chars.

**Check and fix in `widgets.py:UndoConfirmOverlay`** — wherever the echo text is set, apply:
```python
MAX_ECHO = 80
echo = state.echo_text[:MAX_ECHO] + "…" if len(state.echo_text) > MAX_ECHO else state.echo_text
```

Also verify: the timeout response on auto-cancel must be `"cancel"` (a string), not `None`. The overlay spec says `_timeout_response = "cancel"` — confirm `UndoConfirmOverlay._timeout_response` is set to the string `"cancel"`.

**New test (1):**

`test_undo_echo_truncated_at_80_chars` — create `UndoState` with echo text of 100 chars; assert the displayed echo ends with `…` and is ≤ 81 chars (80 + ellipsis).

---

### O-C: Countdown strip color lerp — `$primary → $warning → $error`

**Spec reference:** Overlay spec §8.3 / P1-C

**Current gap:** The spec says the strip color transitions from `$primary` (calm) to `$warning` (urgent) to `$error` (critical) over the final 4 seconds. Verify current implementation matches; implement if missing.

**Correct color logic** (in `CountdownMixin._build_countdown_strip` or equivalent):
```python
def _countdown_bar_color(self, remaining: float) -> str:
    """Return hex color for the filled (▓▒) portion of the countdown bar."""
    css = self.app.get_css_variables()
    primary = css.get("primary", "#5f87d7")
    warning = css.get("warning", "#FFA726")
    error   = css.get("error",   "#ef5350")
    if remaining > 5.0:
        return primary
    if remaining <= 1.0:
        return error
    # Lerp: 5s→1s is the 4-second transition window
    t = (remaining - 1.0) / 4.0   # 1.0 at 5s, 0.0 at 1s
    return lerp_color(warning, primary, t)  # note: t=1 → primary, t=0 → warning
```

Verify `lerp_color` is imported. Verify this function (or its equivalent) is used in the `▓▒░` strip render path.

**New tests (2):**

`test_countdown_color_above_5s` — remaining=10, assert color == `$primary`.  
`test_countdown_color_in_lerp_zone` — remaining=3.0, assert color is strictly between `$primary` and `$warning` (not equal to either).

---

### O-D: KeymapOverlay — single-column layout for ≤ 80-column terminals

**Spec reference:** Overlay spec P1-D

**Current gap:** `KeymapOverlay` always renders two columns of keybindings side by side. In narrow terminals (< 80 cols), the columns overflow or wrap, causing garbled display.

**Fix in `widgets.py:KeymapOverlay`:**

The overlay uses a `DataTable` or `RichLog` or manual `Static` rendering. The fix depends on the current rendering approach. The spec is:
- Width ≥ 80: two-column layout (current behavior)
- Width < 80: single-column layout (all bindings in one column, full width)

In `render()` or `on_resize()`:
```python
def _render_keybindings(self) -> Text:
    w = self.content_size.width
    entries = self._CONTENT   # list of (key, description) pairs
    if w < 80:
        return self._render_single_column(entries, w)
    return self._render_two_column(entries, w)
```

Both render paths produce `Text` (not ANSI strings). Single column: `"{key:<20}{description}"` per row. Two column: split entries into two halves, side by side with `|` or 4-space separator.

**New test (1):**

`test_keymap_overlay_narrow_single_column` — `pilot.resize_terminal(60, 24)` → open overlay → assert rendered content has no two-column gutter (check that no entry has a `|` separator character or that line width ≤ 60).

---

### O-E: `HERMES_ICONS=emoji` env probe

**Spec reference:** Overlay spec P1-E

**Problem statement:** Overlay widgets and `HintBar` use conservative ASCII-safe icons (`?`, `!`, `*`, `#`) because some terminals render emoji as double-width and misalign text. `HERMES_ICONS=emoji` is the opt-in gate; users who know their terminal handles emoji can enable it.

**Design:**

`constants.py` — define icon sets:
```python
import os as _os

_ICONS_MODE: str = _os.environ.get("HERMES_ICONS", "ascii").lower().strip()

# ASCII set (default)
_ASCII_ICONS = {
    "question":    "?",
    "warning":     "!",
    "secret":      "#",
    "success":     "*",
    "interrupted": "~",
    "clipboard":   "[C]",
    "voice":       ">",
}

# Emoji set (opt-in via HERMES_ICONS=emoji)
_EMOJI_ICONS = {
    "question":    "❓",
    "warning":     "⚠️",
    "secret":      "🔑",
    "success":     "✅",
    "interrupted": "⚡",
    "clipboard":   "⎘",     # already used; known-safe
    "voice":       "🎤",
}

def get_icon(name: str) -> str:
    """Return the terminal-appropriate icon for *name*.

    Falls back to ASCII if HERMES_ICONS=emoji is not set or if the emoji
    set does not contain *name*.
    """
    if _ICONS_MODE == "emoji":
        return _EMOJI_ICONS.get(name, _ASCII_ICONS.get(name, "?"))
    return _ASCII_ICONS.get(name, "?")
```

Note: `ICON_COPY = "⎘"` in `constants.py` is kept as-is (it is a known single-width character with broad terminal support; no change needed).

**Capability check (optional, deferred):** A true terminal probe (write emoji, read back cursor position to check column advance) is fragile in the TUI context (Textual owns the terminal). Instead, provide the `HERMES_ICONS=emoji` env var as a simple user-controlled opt-in. Document in `--help` that misconfigured terminals may show misaligned output. Do not implement the automated probe in V1.

**Widget updates:** In `ClarifyWidget`, `ApprovalWidget`, `SudoWidget`, `SecretWidget`, and `UndoConfirmOverlay`, replace any hardcoded ASCII icon chars with `get_icon(name)` calls. Examples:
- `"? "` in ClarifyWidget → `get_icon("question") + " "`
- `"! "` in ApprovalWidget → `get_icon("warning") + " "`
- `"# "` in SudoWidget → `get_icon("secret") + " "`

**New tests (3):**

`test_get_icon_default_ascii` — env unset → `get_icon("question") == "?"`.  
`test_get_icon_emoji_mode` — monkeypatch `HERMES_ICONS=emoji` → `get_icon("warning") == "⚠️"`.  
`test_get_icon_unknown_key_fallback` — `get_icon("nonexistent") == "?"` in both modes.

---

## 3. P2 Deferred — No Implementation Here

These are listed for completeness. None are specified in detail; they require their own future specs when the time comes.

| Item | Complexity | Notes |
|---|---|---|
| Nested delegation streaming | High | tool-output step 26; sub-agent output in nested StreamingToolBlock |
| ContextMenu sub-menus | High | ▶ indicator, nested ContextMenu; must solve z-index/focus issues first |
| ClarifyWidget multi-select | High | `[x]` / `[ ]` checkboxes; state management for multiple checked choices |
| UndoConfirmOverlay entrance slide | Medium | 180ms slide-down; Textual animation gotcha: `display:none` suppresses transitions |
| ToolHeader mouse hover | Medium | Hit-testing inside ScrollableContainer — non-trivial in Textual 8.x |
| Directory expansion on Tab | Medium | Tab on `/foo/` → new walk rooted at `/foo/`; cancel current walk first |
| Light theme guard (completion) | Medium | Detect `app-bg` luminance > 0.5; invert brightness hierarchy |
| CRT scan-line effect | Low | Phase 4 of animation spec; purely visual |

---

## 4. Test File

Add a new test file: `tests/tui/test_p1_gaps.py`

All tests are `@pytest.mark.asyncio` + `app.run_test(size=(80, 24))`. Overlay tests also set `app._animations_enabled = False` to avoid transition-timing variance.

Test count breakdown:
- C-B: 1
- C-C: 2
- C-D: 3
- C-E: 2
- O-A: 3
- O-B: 1
- O-C: 2
- O-D: 1
- O-E: 3
- **Total: 18**

Target total after implementation: **879 TUI tests passing**.

---

## 5. Implementation Order

Implement in this order to minimize merge conflicts:

1. **C-A, C-B, C-C** — independent, no data model changes
2. **C-D** — requires `SlashCandidate` change; touches three files
3. **C-E** — independent change to `completion_list.py`
4. **O-B, O-C** — self-contained widget fixes
5. **O-E** — `constants.py` first, then widget updates
6. **O-A** — SudoWidget/SecretWidget peek; touches widgets.py + tcss
7. **O-D** — KeymapOverlay layout; depends on understanding current render path

Run tests after each item: `pytest -o "addopts=" tests/tui/ -v`
