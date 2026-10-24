# AC — Skill Inline Completion via `$` Trigger

**Status:** IMPLEMENTED
**Date:** 2026-05-03
**Branch base:** `feat/textual-migration`
**Addresses:** `$` input prefix triggers no autocomplete surface
**Test file:** `tests/tui/test_skill_completion.py`
**Estimated tests:** 9

---

## Summary

Typing `$` in the input bar currently routes to `SKILL_INVOKE` in
`_update_autocomplete`, which opens the `SkillPickerOverlay` modal. The user
sees no autocomplete because the modal is heavyweight and subject to modal-arbiter
blocking. The fix routes `SKILL_INVOKE` to the same inline `CompletionOverlay`
surface that slash commands use: filter + fuzzy-rank the skill list, push to
`VirtualCompletionList`, and show the overlay in `--slash-only` mode so
`SlashDescPanel` renders the skill description. No new candidate type is
needed — `SlashCandidate` fields (`display`, `command`, `description`) are a
compatible superset.

---

## AC-1 (H) — `$` trigger shows SkillPickerOverlay instead of inline overlay

### Problem

`_update_autocomplete` at `hermes_cli/tui/input/_autocomplete.py:74–86`
dispatches `SKILL_INVOKE` to `_resolve_assist(AssistKind.PICKER)`, which
calls `app._open_skill_picker()`. The modal can be blocked by the modal
arbiter and provides a completely different UX from slash-command completion.

```python
# current — line 74
if trigger.context is CompletionContext.SKILL_INVOKE:
    try:
        self._resolve_assist(AssistKind.PICKER)
    except Exception:
        _log.exception(...)
    return
```

### Fix

Replace the `SKILL_INVOKE` branch with a call to a new
`_show_skill_completions(fragment)` method, modelled on
`_show_slash_completions`.

**1. Replace lines 74–86 in `_autocomplete.py`:**

```python
if trigger.context is CompletionContext.SKILL_INVOKE:
    self._show_skill_completions(trigger.fragment)
    return
```

**2. Add `_skills: list` to the class-level annotations block in
`_AutocompleteMixin` (lines 23–28), matching how `_slash_commands` is declared:**

```python
_skills: list  # SkillCandidate list; always initialised in HermesInput.__init__
```

**3. Add `_show_skill_completions` immediately after `_show_slash_completions`
(after line 153):**

```python
def _show_skill_completions(self, fragment: str) -> None:
    """Show inline CompletionOverlay with skill candidates matching *fragment*.

    _current_trigger is written by _update_autocomplete before this call;
    re-entry is suppressed by the outer trigger-equality guard.
    """
    items = [
        SlashCandidate(
            display=c.name,
            command="$" + c.name,
            description=c.description,
        )
        for c in self._skills
        if c.enabled and c.name.startswith(fragment)
    ]
    from hermes_cli.tui.perf import measure
    with measure("skill_completions.fuzzy_rank", budget_ms=2.0, silent=True):
        ranked = fuzzy_rank(fragment, items, limit=len(items))
    if not ranked:
        if fragment:
            now = time.monotonic()
            last_frag = getattr(self, "_last_skill_hint_fragment", None)
            last_time = getattr(self, "_last_skill_hint_time", 0.0)
            if not (last_frag == fragment and now - last_time < 2.0):
                self._last_skill_hint_fragment = fragment  # type: ignore[attr-defined]
                self._last_skill_hint_time = now  # type: ignore[attr-defined]
                try:
                    self.app._flash_hint(f"Unknown skill: ${fragment}", 1.5)  # type: ignore[attr-defined]
                except AttributeError as exc:
                    _log.debug("flash_hint unavailable: %s", exc, exc_info=True)
        self._resolve_assist(AssistKind.NONE)  # type: ignore[attr-defined]
        return
    self._set_overlay_mode(slash_only=True)  # type: ignore[attr-defined]
    self._push_to_list(ranked)  # type: ignore[attr-defined]
    self._resolve_assist(AssistKind.OVERLAY)  # type: ignore[attr-defined]
```

Note: `import time` is already present at line 5 of `_autocomplete.py` — no
new top-level import needed. `SlashCandidate` is already imported at line 13.
`measure` is imported inline (deferred), matching the pattern in
`_update_autocomplete` and `_show_slash_completions`.

**Why `display=c.name` (no `$` prefix):** `fuzzy_rank` scores on `c.display`.
Setting `display=c.name` ensures the prefilter (`c.name.startswith(fragment)`)
and the ranker operate on the same string. The `$` prefix lives only in
`c.command`, which is used for acceptance (`c.command + " "` → `"$name "`).

**Why `command="$" + c.name`:** `action_accept_autocomplete` already handles
`SlashCandidate` with `new_value = c.command + " "`. With `command="$review-pr"`,
the accepted text becomes `"$review-pr "` with a trailing space, placing the
cursor ready for arguments — no change to the accept path needed.

**Why `c.enabled` filter:** `SkillCandidate.enabled` is set by
`SkillsConfig.is_enabled(name)` and reflects the user's per-skill enable/disable
preference. Disabled skills must not appear in completions.

**Why `SlashCandidate`:** `SlashDescPanel._on_candidate` checks
`isinstance(c, SlashCandidate)` and renders `c.command` as the title and
`c.description` as the body. `SlashDescPanel._on_candidate` (completion_overlay.py:70)
already applies `_NO_DESCRIPTION_FALLBACK = '[dim]—[/dim]'` for empty `description`
strings — no special handling needed for skills with no description.

**Why `slash_only=True`:** The CSS rule
`CompletionOverlay.--slash-only SlashDescPanel { display: block; width: 60%; }`
makes the description panel visible. Without it, `SlashDescPanel` stays hidden
and the user sees no description. Note: in `--narrow` mode
(`CompletionOverlay.--narrow.--slash-only SlashDescPanel { display: none; }`)
the description pane is re-hidden — this is existing behavior shared with
slash-command completion and requires no special handling here.

### Behavior table

| Input | `_skills` | Expected |
|-------|-----------|---------|
| `$` | `[review-pr, commit-msg]` (both enabled) | Overlay shows both candidates |
| `$re` | `[review-pr, commit-msg]` | Overlay shows `$review-pr` only |
| `$xyz` | `[review-pr, commit-msg]` | Overlay dismissed; flash "Unknown skill: $xyz" |
| `$` | `[]` | Overlay dismissed; no flash (empty fragment) |
| `$re` | `[review-pr(disabled), readme-gen(enabled)]` | Only `readme-gen` shown |
| Tab on `$review-pr` | — | Input becomes `"$review-pr "` |

### Tests (8)

- `test_dollar_shows_overlay` — `_show_skill_completions("")` with `_skills=[SkillCandidate(name="review-pr", description="", trigger_phrases=[], do_not_trigger=[], enabled=True), SkillCandidate(name="commit-msg", description="", trigger_phrases=[], do_not_trigger=[], enabled=True)]` → `_resolve_assist` called with `OVERLAY`; `_push_to_list` called with 2 `SlashCandidate` items
- `test_dollar_fragment_filters` — `_show_skill_completions("re")` with `_skills=[SkillCandidate(name="review-pr", description="", trigger_phrases=[], do_not_trigger=[], enabled=True), SkillCandidate(name="commit-msg", description="", trigger_phrases=[], do_not_trigger=[], enabled=True)]` → only candidate with `command="$review-pr"` in pushed items; `display="review-pr"` (no `$` prefix)
- `test_dollar_no_match_resolves_none` — `_show_skill_completions("xyz")` with 2 enabled skills → `_resolve_assist(NONE)`; flash called with `"Unknown skill: $xyz"`
- `test_dollar_empty_no_flash` — `_show_skill_completions("")` with `_skills=[]` → `_resolve_assist(NONE)` without flash
- `test_dollar_disabled_skill_excluded` — `_show_skill_completions("re")` with `_skills=[SkillCandidate(name="review-pr", description="", trigger_phrases=[], do_not_trigger=[], enabled=False), SkillCandidate(name="readme-gen", description="", trigger_phrases=[], do_not_trigger=[], enabled=True)]` → only `readme-gen` in pushed items
- `test_dollar_accept_inserts_dollar_prefix` — Use a `_FakeInput` subclass (pattern from `feedback_textual_widget_test_stubs.md`) with `_clist.highlighted = 0` and `_clist.items = [SlashCandidate(display="review-pr", command="$review-pr")]`; mock `screen.query_one` to return the fake list; call `action_accept_autocomplete`; assert `self.value == "$review-pr "` and `self.cursor_position == len("$review-pr ")`
- `test_dollar_sets_slash_only_mode` — `_show_skill_completions("")` with `_skills=[SkillCandidate(name="review-pr", description="", trigger_phrases=[], do_not_trigger=[], enabled=True)]` → `_set_overlay_mode(slash_only=True)` called before `_push_to_list`
- `test_dollar_no_match_hint_dedup` — call `_show_skill_completions("xyz")` twice within 2 seconds with the same fragment on the same instance; assert `_flash_hint` is called exactly once (dedup guard fires on second call; `_last_skill_hint_fragment`/`_last_skill_hint_time` persist as instance attributes between calls)

---

## AC-2 (L) — Dead auto-dismiss guard for `$`-triggered SkillPickerOverlay

### Problem

Lines 88–97 of `_autocomplete.py` are unreachable after AC-1: for any
`$`-prefixed value, `detect_context` returns `SKILL_INVOKE`, which is consumed
by the new branch at line 74 with an early `return` before the guard at line 88
executes. The `except Exception` block at lines 95–97 carries a compliant comment
(`# NoMatches or SkillPickerOverlay not yet imported — fine`) so it is not a
CLAUDE.md violation in isolation, but the entire block must be deleted as dead
code regardless.

```python
# lines 88-97 — dead after AC-1
if not _bash_mode and not _SKILL_RE.match(self.value):
    try:
        from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
        picker = self.app.query_one(SkillPickerOverlay)
        if getattr(picker, "_trigger", None) == SKILL_PICKER_TRIGGER_PREFIX:
            picker.dismiss()
    except Exception:
        # NoMatches or SkillPickerOverlay not yet imported — fine
        pass
```

### Fix

Delete lines 88–97 from `_autocomplete.py`. The `SkillPickerOverlay` can still
be opened by explicit app-level actions (keybindings, menu items); this guard
only targeted pickers opened by the `$` prefix, which AC-1 eliminates.

**Import cleanup in `_autocomplete.py`:**

1. Remove `SKILL_PICKER_TRIGGER_PREFIX` from the import at line 15:
   ```python
   # before
   from ._assist import AssistKind, SKILL_PICKER_TRIGGER_PREFIX
   # after
   from ._assist import AssistKind
   ```
   Verify with `grep "SKILL_PICKER_TRIGGER_PREFIX" _autocomplete.py` first.
   **Note:** `SKILL_PICKER_TRIGGER_PREFIX` remains live in `widget.py:33,353`
   (passed to `app._open_skill_picker()` from `_resolve_assist`) — do not
   touch `widget.py`.

2. Remove `_SKILL_RE` from the import at line 10. Confirm usage only **after**
   AC-1 is applied — line 89 (the deleted guard block) is the sole remaining
   reference once the `SKILL_INVOKE` branch replacement from AC-1 is in place.
   Verify with `grep "_SKILL_RE" _autocomplete.py` after AC-1, before this step.
   ```python
   # before
   from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger, detect_context, _SKILL_RE
   # after
   from hermes_cli.tui.completion_context import CompletionContext, CompletionTrigger, detect_context
   ```

### Tests (1)

- `test_dollar_no_picker_query` — Construct a `_FakeInput` subclass with
  `_skills=[]` and `_current_trigger` set to a non-matching sentinel. Set
  `self.value="$xyz"` and `self.cursor_position=4` (i.e., `len("$xyz")`) so
  `detect_context` places the cursor after the fragment and returns a
  `SKILL_INVOKE` trigger. Patch `self.app.query_one` with a `MagicMock`. Call
  `_update_autocomplete()`. Assert `query_one` was never called with
  `SkillPickerOverlay` as argument. Also assert `_resolve_assist` was called
  with `AssistKind.NONE` (not `AssistKind.PICKER`), confirming the routing
  change from AC-1.

---

## Implementation order

1. **AC-1 first** — add `_skills` annotation, add `_show_skill_completions`,
   change the `SKILL_INVOKE` branch. Verify with an import check and targeted tests.
2. **AC-2** — delete the dead guard block and clean up both dead imports. One-line
   test confirms the picker is not touched in the `$` flow.
