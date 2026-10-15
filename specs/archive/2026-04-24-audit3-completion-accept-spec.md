# Audit 3 Input — Completion Accept Overhaul Spec

**Status:** IMPLEMENTED

**Date:** 2026-04-24  
**Branch base:** `feat/textual-migration`  
**Addresses:** I4 (mid-string Tab), I10 (Enter overrides highlighted slash candidate)  
**Estimated effort:** 1–2 days  
**Test file:** `tests/tui/test_audit3_completion_accept.py`  
**Estimated tests:** 10  

---

## I4 — Mid-string Tab: flash hint instead of silent dismiss

### Problem

`action_accept_autocomplete` at `input/_autocomplete.py:159-161`:
```python
if self.cursor_position < len(self.value):
    self._hide_completion_overlay()
    return
```
When the user's cursor is not at the end of the input (e.g. `@foo<cursor>bar`), Tab silently closes the overlay with no insertion, no feedback. The overlay was visible and a candidate was highlighted.

### Why not option (a) — trigger-span accept mid-string?

The PathCandidate branch already uses `trig.start` and `self.cursor_position` for before/after computation, making mid-string path accept theoretically correct. However, the SlashCandidate branch computes `new_value = c.command + " "` without reference to cursor position — making mid-string slash accept produce broken text (e.g. `@foo/help bar` instead of `/help bar`).

Implementing full trigger-span accept for both candidate types adds ~40 LOC and requires careful handling of cursor-relative replacements for each of the 5 path completion contexts. The payoff is low — mid-string completion is rare. The correct fix is the flash hint (option b): never silently fail.

### Fix

**`hermes_cli/tui/input/_autocomplete.py` — `action_accept_autocomplete`** (lines 159-161):
```python
# Replace:
if self.cursor_position < len(self.value):
    self._hide_completion_overlay()
    return

# With:
if self.cursor_position < len(self.value):
    self._hide_completion_overlay()
    try:
        self.app._flash_hint("Tab: move cursor to end to accept", 2.0)  # type: ignore[attr-defined]
    except Exception:
        pass
    return
```

The overlay still closes (accepting in a mid-string position would corrupt the text for the SlashCandidate branch). The flash tells the user what to do.

### Tests (4)
- `test_tab_mid_string_closes_overlay` — cursor at position 3 of 6-char value, Tab pressed, assert overlay hidden
- `test_tab_mid_string_flashes_hint` — cursor at position 3, Tab pressed, assert `_flash_hint` called with "move cursor to end"
- `test_tab_at_end_accepts_without_flash` — cursor at end, Tab pressed, assert `_flash_hint` NOT called, candidate accepted
- `test_tab_mid_string_no_insertion` — cursor at position 3, Tab pressed, assert `self.value` unchanged

---

## I10 — Enter respects highlighted candidate for exact-slash bypass

### Problem

In `_on_key` Enter branch (widget.py:336-337):
```python
exact_slash = raw.startswith("/") and raw in getattr(self, "_slash_commands", [])
if clist.highlighted >= 0 and not exact_slash:
    self.action_accept_autocomplete()
    return
```

Scenario: user typed `/help` (exact match in slash commands). User pressed ↓ in the overlay to highlight `/help-me`. Pressing Enter submits `/help` (the typed text), ignoring the highlighted candidate. The completion overlay was showing a selection the user made — it is silently overridden.

### Fix

Tighten the bypass condition: only skip accept-highlighted when the highlighted item matches the typed text.

**`hermes_cli/tui/input/widget.py` — `_on_key` Enter branch** (lines 336-341):
```python
# Replace:
exact_slash = raw.startswith("/") and raw in getattr(self, "_slash_commands", [])
if clist.highlighted >= 0 and not exact_slash:
    self.action_accept_autocomplete()
    return

# With:
is_exact_slash = raw.startswith("/") and raw in getattr(self, "_slash_commands", [])
highlighted_is_typed = False
if is_exact_slash and 0 <= clist.highlighted < len(clist.items):
    item = clist.items[clist.highlighted]
    if hasattr(item, "command"):
        # SlashCandidate.command may have trailing space; strip both sides
        highlighted_is_typed = item.command.strip() == raw.strip()
if clist.highlighted >= 0 and not highlighted_is_typed:
    self.action_accept_autocomplete()
    return
```

### Behavior table

| Typed | Highlighted | `is_exact_slash` | `highlighted_is_typed` | Action |
|-------|------------|-----------------|----------------------|--------|
| `/help` | `/help ` (idx 0) | True | True | Submit `/help` ✓ |
| `/help` | `/help-me ` (idx 1) | True | False | Accept `/help-me ` ✓ |
| `/foo` | `/foobar ` | False | — | Accept `/foobar ` ✓ |
| `plain text` | any candidate | False | — | Accept highlighted ✓ |

### Tests (6)
- `test_enter_accepts_highlighted_different_slash` — typed `/help`, highlighted `/help-me`, Enter → accept `/help-me`
- `test_enter_submits_when_highlighted_is_typed_slash` — typed `/help`, highlighted `/help` (index 0), Enter → submit
- `test_enter_accepts_when_no_exact_slash` — typed `/foo`, highlighted `/foobar`, Enter → accept
- `test_enter_submits_when_no_highlight` — overlay open, `highlighted == -1`, Enter → submit
- `test_enter_submits_plain_text` — plain text (no slash), overlay not visible, Enter → submit (no completion intercept)
- `test_enter_with_moved_highlight_honors_user_selection` — typed `/run`, arrowed down to `/run-all`, Enter → accepts `/run-all`

---

## PathCandidate mid-string accept (I4 option-a follow-on, deferred)

The SlashCandidate branch needs refactoring to use cursor-relative before/after before option (a) can be enabled. Track as a separate follow-on task. The flash-hint fix above is sufficient for the audit.

If the follow-on is implemented later:
1. SlashCandidate branch: `before = self.value[:trig.start]; after = self.value[self.cursor_position:]; new_value = f"{before}{c.command} {after}"; new_cursor = len(before) + len(c.command) + 1`
2. Remove the `cursor_position < len(self.value)` guard entirely
3. Remove the flash hint added in I4 fix above

---

## Implementation order

1. I10 first (small targeted change in widget.py Enter branch)
2. I4 second (small targeted change in _autocomplete.py)

---

## Test file layout

```python
# tests/tui/test_audit3_completion_accept.py

class TestI4MidStringTab: ...        # 4 tests
class TestI10EnterHighlightRespect:  # 6 tests
# Total: 10 tests
```

All tests use `types.SimpleNamespace` with a mock `clist` (VirtualCompletionList-like with `.highlighted` and `.items`). Mock `screen.query_one` to return the fake list. No need for a full running app.

**I4 tests** (testing `action_accept_autocomplete`) — synchronous: bind the unbound mixin method directly onto the namespace and call it.

**I10 tests** (testing the Enter branch in `_on_key`) — `_on_key` is `async def`. Use `@pytest.mark.asyncio` and invoke as:
```python
from hermes_cli.tui.input.widget import HermesInput
await HermesInput._on_key(inp, event)
```
The namespace `inp` must expose every attribute `_on_key` reads before the Enter branch: `disabled`, `text`, `_completion_overlay_visible`, `screen`, `action_accept_autocomplete`, `action_submit`. Set `event.key = "enter"`, `event.prevent_default = MagicMock()`, `event.is_printable = False`.

### `_FakeInput` pattern for these tests

```python
import types
from hermes_cli.tui.input._autocomplete import _AutocompleteMixin
from hermes_cli.tui.path_search import SlashCandidate

def _make_input(value: str, cursor_pos: int, highlighted_cmd: str | None = None):
    inp = types.SimpleNamespace()
    inp.value = value
    inp.text = value
    inp.cursor_position = cursor_pos
    inp.app = types.SimpleNamespace()
    inp.app._flash_hint = MagicMock()
    inp._completion_overlay_visible = lambda: True
    inp._hide_completion_overlay = MagicMock()
    inp._slash_commands = ["/help", "/help-me", "/run", "/run-all"]
    from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger
    inp._current_trigger = CompletionTrigger(CompletionContext.SLASH_COMMAND, "help", 1)

    mock_clist = MagicMock()
    if highlighted_cmd is not None:
        mock_clist.highlighted = 0
        mock_clist.items = [SlashCandidate(display=highlighted_cmd, command=highlighted_cmd + " ")]
    else:
        mock_clist.highlighted = -1
        mock_clist.items = []
    inp.screen = types.SimpleNamespace()
    inp.screen.query_one = lambda cls: mock_clist

    inp.action_accept_autocomplete = _AutocompleteMixin.action_accept_autocomplete.__get__(inp)
    return inp, mock_clist
```
