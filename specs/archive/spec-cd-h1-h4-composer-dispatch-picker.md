# Composer — CD-H1 + CD-H4: SLASH_SUBCOMMAND dispatch + PICKER desync fix

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** CD-H1, CD-H4
**Test file:** `tests/tui/test_cd_h1_h4_composer_dispatch_picker.py`
**Estimated tests:** 6

---

## Summary

Two independent one-liner fixes in the composer autocomplete/assist layer.

**CD-H1:** `_update_autocomplete()` has no branch for `SLASH_SUBCOMMAND` — the
trigger falls through to the `else: _resolve_assist(NONE)` path, silently
discarding a fully-implemented completion path. `_show_subcommand_completions()`
exists and works; the dispatcher just never calls it.

**CD-H4:** `_resolve_assist(PICKER)` writes `self.assist = AssistKind.PICKER`
unconditionally even when `_open_skill_picker` silently returns without mounting
a picker (blocked by an active modal). The composer then claims `PICKER` while
no overlay is present: chevron shows `$`, legend shows picker, and `escape`
finds nothing to dismiss.

---

## CD-H1 — `SLASH_SUBCOMMAND` never dispatched from `_update_autocomplete`

### Problem

**Site:** `hermes_cli/tui/input/_autocomplete.py:99–109`

`_update_autocomplete()` has an if/elif chain that covers `SLASH_COMMAND`,
`PATH_REF`/`PLAIN_PATH_REF`/`ABSOLUTE_PATH_REF`, and `SKILL_INVOKE`. The
`SLASH_SUBCOMMAND` case is absent. When `detect_context()` returns
`SLASH_SUBCOMMAND` (e.g. user typed `/reasoning ` or `/effects bin`), control
falls into the final `else` arm which calls `_resolve_assist(NONE)`, hiding any
overlay.

`_show_subcommand_completions(command, fragment)` in `_history.py:336` is fully
implemented, exercised by `test_slash_subcommand_completion.py`, and correctly
builds a `SlashCandidate` list from `_slash_subcommands`. The live dispatcher
just never routes to it.

```python
# _autocomplete.py:99–109 — current (SLASH_SUBCOMMAND absent)
if trigger.context is CompletionContext.SLASH_COMMAND:
    self._show_slash_completions(trigger.fragment)
elif trigger.context in (
    CompletionContext.PATH_REF,
    CompletionContext.PLAIN_PATH_REF,
    CompletionContext.ABSOLUTE_PATH_REF,
):
    self._show_path_completions(trigger.fragment)
else:
    if self._completion_overlay_visible():
        self._resolve_assist(AssistKind.NONE)
```

### Fix

**`hermes_cli/tui/input/_autocomplete.py:99–109`** — insert the missing branch
after `SLASH_COMMAND` and before the path block:

```python
if trigger.context is CompletionContext.SLASH_COMMAND:
    self._show_slash_completions(trigger.fragment)
elif trigger.context is CompletionContext.SLASH_SUBCOMMAND:
    self._show_subcommand_completions(trigger.parent_command, trigger.fragment)  # type: ignore[attr-defined]
elif trigger.context in (
    CompletionContext.PATH_REF,
    CompletionContext.PLAIN_PATH_REF,
    CompletionContext.ABSOLUTE_PATH_REF,
):
    self._show_path_completions(trigger.fragment)  # type: ignore[attr-defined]
else:
    if self._completion_overlay_visible():  # type: ignore[attr-defined]
        self._resolve_assist(AssistKind.NONE)  # type: ignore[attr-defined]
```

No other files need changing. `_show_subcommand_completions` already calls
`_set_overlay_mode(slash_only=True)` and `_push_to_list` before resolving
`OVERLAY`, matching the `_show_slash_completions` pattern.

The new `elif` branch belongs at line 100, after the `SLASH_COMMAND` arm and
before the `PATH_*` block. It is already after the `choice_overlay_active`
guard at lines 40–42 (which returns before `detect_context()` is called) and
after the early `/`-prefix fast path at lines 47–64, so no guard reordering
is needed.

### Behavior table

| Input | `trigger.context` | Before fix | After fix |
|---|---|---|---|
| `/reasoning ` | `SLASH_SUBCOMMAND` | overlay dismissed (`NONE`) | subcommand overlay shows items |
| `/effects bin` | `SLASH_SUBCOMMAND` | overlay dismissed | filtered subcommand overlay |
| `/reasoning ` with empty `_slash_subcommands` | `SLASH_SUBCOMMAND` | overlay dismissed | `_show_subcommand_completions` → `NONE` (no items) |
| `/clear` | `SLASH_COMMAND` | slash overlay (unchanged) | slash overlay (unchanged) |
| `@foo` | `PATH_REF` | path overlay (unchanged) | path overlay (unchanged) |

### Tests (3)

**`TestCDH1SubcommandDispatch`** in `test_cd_h1_h4_composer_dispatch_picker.py`:

- `test_subcommand_dispatch_routes_to_show_subcommand_completions` —
  construct a minimal `_FakeInput` stub with `_show_subcommand_completions`
  as a `MagicMock`, set `_current_trigger` to a stale `NONE` trigger, and call
  `_update_autocomplete()` with a fake `self.value = "/reasoning "`.
  Assert `_show_subcommand_completions` was called with
  `("reasoning", "")`. (Mocking avoids Textual runtime calls in the real
  implementation path that has candidates.)

- `test_subcommand_dispatch_with_fragment_passes_fragment` — same setup,
  `self.value = "/effects bin"`, cursor at end. Assert called with
  `("effects", "bin")`.

- `test_subcommand_dispatch_empty_subcommands_resolves_none` —
  `_show_subcommand_completions` is the **real** implementation (not a mock),
  `_slash_subcommands = {}`. Assert `assist` ends as `NONE`. This test is safe
  as a pure stub: when `options` is empty the function returns at line 344
  via `_apply_assist(NONE)` before reaching `_set_overlay_mode` or
  `_push_to_list` (both of which require a live screen).

---

## CD-H4 — `_resolve_assist(PICKER)` desync when `_open_skill_picker` is blocked

### Problem

**Sites:**
- `hermes_cli/tui/input/widget.py:344–354` (`_resolve_assist`, PICKER branch)
- `hermes_cli/tui/app.py:2833–2838` (`_open_skill_picker`, modal-block early return)

When a higher-priority modal is active, `_open_skill_picker` logs a debug message
and returns `None` (implicit) without mounting a `SkillPickerOverlay`. Control
returns to `_resolve_assist`, which then executes the final line
`self.assist = AssistKind.PICKER` regardless:

```python
# widget.py:344–354 — current
elif target is AssistKind.PICKER:
    self.suggestion = ""
    try:
        self.app.status_ghost_suggestion = False
    except Exception:
        _log.debug("_resolve_assist: could not propagate ghost state to app")
    self.app._open_skill_picker(           # returns None on block — not checked
        seed_filter=self._current_trigger.fragment,
        trigger_source=SKILL_PICKER_TRIGGER_PREFIX,
    )
# --- Single write site ---
self.assist = target                       # written even when picker was blocked
```

After this, `assist == PICKER` but no `SkillPickerOverlay` is in the DOM.
`watch_assist` fires, flips the chevron to `$` and shows the picker legend.
The user types `escape`; the escape handler in `_dismiss_skill_picker` calls
`query_one(SkillPickerOverlay)`, gets `NoMatches`, and returns silently —
`assist` stays stuck at `PICKER`.

### Fix

**Step 1 — `hermes_cli/tui/app.py:2811`**: change `_open_skill_picker` to
return `bool` instead of `None`. Return `True` when the picker was mounted or
updated; return `False` when the modal block fires.

```python
def _open_skill_picker(
    self,
    seed_filter: str = "",
    trigger_source: str = "prefix",
) -> bool:
    """Mount SkillPickerOverlay or update its filter if already mounted.

    Returns True if the picker was mounted or updated; False if blocked by
    an active modal (caller must not write assist = PICKER in this case).
    """
    from textual.css.query import NoMatches as _NM
    from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
    try:
        existing = self.query_one(SkillPickerOverlay)
        existing.set_filter(seed_filter)
        return True
    except _NM:
        top = self.top_modal()
        if top is not None and not isinstance(top, SkillPickerOverlay):
            logger.debug(
                "_open_skill_picker: blocked by active modal %r", type(top).__name__
            )
            return False
        self.mount(
            SkillPickerOverlay(
                seed_filter=seed_filter,
                trigger_source=trigger_source,
            )
        )
        return True
```

**Step 2 — `hermes_cli/tui/input/widget.py:344–354`**: check the return value
and bail before the single write site:

```python
elif target is AssistKind.PICKER:
    self.suggestion = ""
    try:
        self.app.status_ghost_suggestion = False
    except Exception:
        _log.debug("_resolve_assist: could not propagate ghost state to app")
    opened = self.app._open_skill_picker(
        seed_filter=self._current_trigger.fragment,
        trigger_source=SKILL_PICKER_TRIGGER_PREFIX,
    )
    if not opened:
        return  # picker blocked by active modal; keep assist in current state
```

The final `self.assist = target` line is already at the bottom of the method —
it is only reached when the `return` is not taken, so `assist` is written only
when the picker actually opened.

### Behavior table

| Situation | `_open_skill_picker` returns | `assist` after | UI |
|---|---|---|---|
| No blocking modal; picker mounts | `True` | `PICKER` | chevron `$`, picker legend |
| Blocking modal active | `False` | unchanged (previous value) | unchanged |
| Picker already mounted (update path) | `True` | `PICKER` | existing picker updated |

### Tests (3)

**`TestCDH4PickerDesync`** in `test_cd_h1_h4_composer_dispatch_picker.py`:

- `test_picker_assist_not_written_when_open_skill_picker_returns_false` —
  build a `_FakeInput` stub with `assist = AssistKind.NONE`. Mock
  `self.app._open_skill_picker` to return `False`. Call
  `_resolve_assist(AssistKind.PICKER)`. Assert `inp.assist is AssistKind.NONE`.

- `test_picker_assist_written_when_open_skill_picker_returns_true` —
  same setup, mock returns `True`. Assert `inp.assist is AssistKind.PICKER`.

- `test_open_skill_picker_returns_false_on_modal_block` — construct a
  minimal `HermesApp` stub with `top_modal()` returning a dummy non-picker
  widget. Call `app._open_skill_picker(seed_filter="foo")`. Assert return
  value is `False`.

---

## Implementation order

1. **CD-H4 Step 1** (`app.py`) — add `bool` return type to `_open_skill_picker`.
   Existing callers that discard the return value are unaffected.
2. **CD-H4 Step 2** (`widget.py`) — add `if not opened: return` in
   `_resolve_assist`. Now uses the new return value.
3. **CD-H1** (`_autocomplete.py`) — insert the `SLASH_SUBCOMMAND` branch.
   No dependency on the above; can land in any order.

---

## Test file layout

```python
# tests/tui/test_cd_h1_h4_composer_dispatch_picker.py

class TestCDH1SubcommandDispatch:  # 3 tests
    ...

class TestCDH4PickerDesync:  # 3 tests
    ...

# Total: 6 tests
```

All tests are pure Python stubs — no Textual `App` runtime. Use
`types.SimpleNamespace` or a minimal `_FakeInput` class for widget stubs. For
the `_open_skill_picker` return test, stub only the `top_modal()` and
`query_one()` methods on a `SimpleNamespace` app.

---

## Acceptance criteria

- [ ] `_update_autocomplete` routes `SLASH_SUBCOMMAND` trigger to
  `_show_subcommand_completions(trigger.parent_command, trigger.fragment)`
- [ ] `_open_skill_picker` returns `bool` (`True` = mounted/updated,
  `False` = modal block); all existing call sites that discard the return
  are unaffected
- [ ] `_resolve_assist(PICKER)` returns early (no `assist` write) when
  `_open_skill_picker` returns `False`
- [ ] All 6 new tests pass; no Textual `App` runtime required
- [ ] `pytest tests/tui/test_cd_h1_h4_composer_dispatch_picker.py` passes
- [ ] No regressions: `pytest tests/tui/test_slash_subcommand_completion.py` passes
