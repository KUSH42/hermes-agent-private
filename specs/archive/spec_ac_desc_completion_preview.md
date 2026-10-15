# Composer / Completion — Slash & Skill Autocomplete Description Preview Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-09
**Branch base:** `feat/textual-migration`
**Addresses:** SlashDescPanel always shows `—` when navigating slash commands; skill preview omits source/trigger context already gathered by `SkillCandidate.from_skill_info`.
**Test file:** `tests/tui/test_ac_desc_completion_preview.py`
**Estimated tests:** 18

---

## Summary

`SlashDescPanel` (in `hermes_cli/tui/completion_overlay.py:45`) already renders a
title + description + keybind for the highlighted `SlashCandidate`. The data
pipeline is wired (`HermesInput` carries `_slash_descriptions`,
`_slash_args_hints`, `_slash_keybind_hints` populated from `COMMAND_REGISTRY`
in `services/theme.py:234–275`), but the two completion producers throw the
data away:

- `_show_slash_completions` (`input/_autocomplete.py:93`) builds
  `SlashCandidate(display=c, command=c)` with empty description / args_hint /
  keybind_hint, so the preview panel always renders the `_NO_DESCRIPTION_FALLBACK`
  em-dash for built-in slash commands.
- `_show_skill_completions` (`input/_autocomplete.py:135`) passes
  `description` only; the `SkillCandidate.source` (hermes / claude / plugin /
  user) and parsed `trigger_phrases[0]` from `SkillCandidate.from_skill_info`
  (`types/skill_candidate.py:99`) never reach the panel.

This spec routes the existing data through to the existing panel without
changing the layout container, the visibility CSS, or the completion list
rendering. Three issues, one panel-layout extension, no concept-doc edits.

---

## AC-DESC-H1 — Slash candidates carry description / args_hint / keybind_hint

### Problem

`_show_slash_completions` ignores the description dictionaries on `self`:

```python
# hermes_cli/tui/input/_autocomplete.py:93
def _show_slash_completions(self, fragment: str) -> None:
    items = [
        SlashCandidate(display=c, command=c)
        for c in self._slash_commands
        if c.startswith("/" + fragment)
    ]
```

Result: `SlashDescPanel._on_candidate` receives `c.description == ""`, falls
through to `_NO_DESCRIPTION_FALLBACK = "[dim]—[/dim]"` (line 42). The user sees
the same em-dash for every command.

### Fix

Read the three dicts (already attached to `self` by
`set_slash_descriptions / set_slash_args_hints / set_slash_keybind_hints`)
inside `_show_slash_completions` and pass them through to the candidate.

```python
def _show_slash_completions(self, fragment: str) -> None:
    descs    = getattr(self, "_slash_descriptions",  {})
    args_h   = getattr(self, "_slash_args_hints",    {})
    keys_h   = getattr(self, "_slash_keybind_hints", {})
    items = [
        SlashCandidate(
            display=c,
            command=c,
            description=descs.get(c, ""),
            args_hint=args_h.get(c, ""),
            keybind_hint=keys_h.get(c, ""),
        )
        for c in self._slash_commands
        if c.startswith("/" + fragment)
    ]
    ...
    if not ranked:
        ...
        if fragment and len(fragment) >= 2:
            # ADD THIS COMMENT — candidates here are only used to find a
            # command name for the hint message; description fields are unused
            all_slash = [
                SlashCandidate(display=c, command=c)
                for c in self._slash_commands
            ]
```

`getattr(..., {})` keeps `_AutocompleteMixin` safe when used outside a fully
populated `HermesInput` (test fixtures, gateway harness).

### Behavior table

| Highlighted candidate                         | description dict has key | Rendered panel body                  |
|-----------------------------------------------|--------------------------|--------------------------------------|
| `/help`                                       | yes                       | "[bold]/help[/bold]\n\nShow command list" |
| `/queue` (alias `/q`, dict keyed by `/queue`) | dict resolves alias too   | shows queue description                  |
| `/help` (dict empty in fixture)               | no                        | falls back to em-dash (unchanged)        |
| `/help <prompt>` selected                     | args_hint `<prompt>`      | title shows ` [dim]<prompt>[/dim]`       |
| `/keybinds-help` with keybind `Ctrl+?`        | keybind_hint set          | `description  [dim]Ctrl+?[/dim]`         |

The alias case is already handled in `services/theme.py:259–262` — both `/queue`
and `/q` are inserted into all three dicts pointing at the same value.

### Tests (5)

- `test_slash_candidate_carries_description` — call `_show_slash_completions`
  with `_slash_descriptions={"/help": "Show help"}`, assert the pushed list's
  first item has `description == "Show help"`.
- `test_slash_candidate_carries_args_hint` — same fixture with args_hint dict
  populated; assert `args_hint` survives onto the candidate.
- `test_slash_candidate_carries_keybind_hint` — assert `keybind_hint` survives.
- `test_slash_candidate_alias_inherits_description` — directly set
  `inp._slash_descriptions = {"/queue": "Queue desc", "/q": "Queue desc"}`
  (mirroring what `populate_slash_commands` produces per `commands.py` lines
  96–97); call `_show_slash_completions("")`; assert both `/queue` and `/q`
  candidates have `description == "Queue desc"`.
- `test_slash_candidate_missing_dict_falls_back_empty_string` — drop the three
  attrs (`delattr`); assert no AttributeError and candidate has
  `description == ""` so the em-dash fallback path still works.

---

## AC-DESC-H2 — Skill candidates carry source + first trigger phrase

### Problem

`_show_skill_completions` passes only `description`:

```python
# hermes_cli/tui/input/_autocomplete.py:141
items = [
    SlashCandidate(
        display=c.name,
        command="$" + c.name,
        description=c.description,
    )
    for c in self._skills
    if c.enabled and c.name.startswith(fragment)
]
```

`SkillCandidate.from_skill_info` (`types/skill_candidate.py:99`) already
collects `source` (hermes / claude / plugin / user) and parsed
`trigger_phrases` from `TRIGGER when:` body lines. None of it reaches
`SlashDescPanel` because `SlashCandidate` has no field for it.

### Fix

Two additive optional fields on `SlashCandidate`, populated from the
`SkillCandidate` in `_show_skill_completions`. Slash path leaves them empty
and is unaffected.

```python
# hermes_cli/tui/path_search.py:52
@dataclass(frozen=True, slots=True)
class SlashCandidate(Candidate):
    command: str = ""
    description: str = ""
    args_hint: str = ""
    category: str = ""
    keybind_hint: str = ""
    source: str = ""           # NEW: skill source label ("hermes" / "claude" / "plugin" / "user")
    trigger_hint: str = ""     # NEW: first parsed TRIGGER-when phrase (skill only)
```

```python
# hermes_cli/tui/input/_autocomplete.py:141
items = [
    SlashCandidate(
        display=c.name,
        command="$" + c.name,
        description=c.description,
        source=c.source,
        trigger_hint=(c.trigger_phrases[0] if c.trigger_phrases else ""),
    )
    for c in self._skills
    if c.enabled and c.name.startswith(fragment)
]
```

Both fields default to `""`; `SlashDescPanel` only renders them when truthy
(see AC-DESC-M1).

### Behavior table

| Skill                                  | source   | trigger_phrases     | Panel renders                                    |
|----------------------------------------|----------|---------------------|--------------------------------------------------|
| review (built-in)                      | hermes   | ["use after PR…"]   | `[dim]hermes[/dim]` badge + first trigger line   |
| caveman:caveman (plugin)               | plugin   | []                  | `[dim]plugin[/dim]` badge, no trigger line       |
| user-authored skill                    | user     | []                  | `[dim]user[/dim]` badge only                     |
| disabled skill (`enabled=False`)       | —        | —                   | filtered out at the producer; never highlighted  |

### Tests (5)

- `test_skill_candidate_carries_source` — fixture skill with
  `source="plugin"`; assert pushed SlashCandidate has `source == "plugin"`.
- `test_skill_candidate_carries_first_trigger` — fixture with
  `trigger_phrases=["use when X", "or when Y"]`; assert
  `trigger_hint == "use when X"`.
- `test_skill_candidate_no_trigger_phrases_empty_hint` — fixture with `[]`;
  assert `trigger_hint == ""`.
- `test_skill_candidate_disabled_filtered` — `enabled=False`; assert not in
  pushed list.
- `test_slash_candidate_default_source_and_trigger_empty` — direct slash path;
  assert `source == "" and trigger_hint == ""` (regression guard).

---

## AC-DESC-M1 — SlashDescPanel renders source badge + trigger hint when present

### Problem

`SlashDescPanel._on_candidate` (`completion_overlay.py:64`) builds a single
two-line block:

```python
title = f"[bold]{c.command}[/bold]{args}"
desc = c.description or _NO_DESCRIPTION_FALLBACK
keybind = f"  [dim]{c.keybind_hint}[/dim]" if c.keybind_hint else ""
self.write(f"{title}\n\n{desc}{keybind}")
```

This has no slot for the new `source` / `trigger_hint` fields. We extend the
existing render to add an optional source-badge prefix on the title row and an
optional trailing trigger line — both gated on truthy fields, so slash-command
rendering is byte-identical when those fields are empty.

### Fix

```python
# hermes_cli/tui/completion_overlay.py:64
def _on_candidate(self, c: object) -> None:
    if not isinstance(c, SlashCandidate):
        self.clear()
        return
    self.clear()
    badge = f"[dim]{c.source}[/dim]  " if c.source else ""
    args  = f" [dim]{c.args_hint}[/dim]" if c.args_hint else ""
    title = f"{badge}[bold]{c.command}[/bold]{args}"
    desc  = c.description or _NO_DESCRIPTION_FALLBACK
    keybind = f"  [dim]{c.keybind_hint}[/dim]" if c.keybind_hint else ""
    body = f"{title}\n\n{desc}{keybind}"
    if c.trigger_hint:
        body += f"\n\n[dim italic]{c.trigger_hint}[/dim italic]"
    self.write(body)
```

### Behavior table

| Field set                         | Output (line 1)                          | Output (line 3)         | Output (line 5)        |
|-----------------------------------|------------------------------------------|-------------------------|------------------------|
| description only                  | `[bold]/cmd[/bold]`                      | description             | (omitted)              |
| description + args_hint           | `[bold]/cmd[/bold] [dim]<arg>[/dim]`     | description             | (omitted)              |
| description + keybind             | `[bold]/cmd[/bold]`                      | `description  [dim]K[/dim]` | (omitted)            |
| skill: desc + source + trigger    | `[dim]plugin[/dim]  [bold]$skill[/bold]` | description             | `[dim italic]use when X[/dim italic]` |
| empty description (em-dash)       | `[bold]/cmd[/bold]`                      | `[dim]—[/dim]`          | (omitted)              |

### Tests (5)

- `test_panel_renders_description_only` — only description set; assert no
  badge, no trigger line, em-dash fallback absent.
- `test_panel_renders_args_hint_in_title` — args_hint present; assert
  `[dim]<arg>[/dim]` on title row.
- `test_panel_renders_source_badge_when_set` — source `"plugin"`; assert
  `[dim]plugin[/dim]  ` prefix on title row.
- `test_panel_renders_trigger_line_when_set` — trigger_hint `"use when X"`;
  assert `[dim italic]use when X[/dim italic]` appears as last line.
- `test_panel_falls_back_to_emdash_when_description_empty` — regression guard;
  assert the existing em-dash path still fires.

---

## AC-DESC-M2 — Em-dash fallback localised + tested

### Problem

`_NO_DESCRIPTION_FALLBACK = "[dim]—[/dim]"` is module-level (line 42) and
silently masks completion-population bugs. Once H1 is in, any em-dash means
either a genuinely undocumented command or a regression in
`populate_slash_commands`. We want a debug log so the regression is greppable.

### Fix

```python
# hermes_cli/tui/completion_overlay.py
# `logging` and `logger = logging.getLogger(__name__)` are already at lines
# 26 and 30 — do not re-add them.
_NO_DESCRIPTION_FALLBACK = "[dim]no description[/dim]"

# inside _on_candidate — replace the `desc = ...` assignment:
if c.description:
    desc = c.description
else:
    logger.debug("SlashDescPanel: no description for %s", c.command)
    desc = _NO_DESCRIPTION_FALLBACK
```

The user-facing string changes from the cryptic em-dash to "no description"
(still `[dim]`) — same vertical space, clearer signal.

### Tests (3 new + 3 existing updated)

New tests:
- `test_no_description_logs_debug` — caplog at `DEBUG`; assert message
  contains the command name.
- `test_no_description_renders_friendly_text` — assert rendered body contains
  `"no description"`.
- `test_description_present_does_not_log_fallback` — assert no debug log when
  description is non-empty (regression guard so we don't spam the log).

Existing tests that assert the em-dash literal must be updated concurrently
with the string change — failure to update them will break CI:

- `TestSS1CompletionFallback.test_completion_overlay_uses_em_dash_for_missing_description`
  (`test_screenshot_audit.py`) — change assertion from `"—"` to `"no description"`;
  rename the method to `test_completion_overlay_uses_fallback_for_missing_description`
  so the name remains accurate after the em-dash is removed.
- `test_completion_overlay_empty_string_treated_as_missing`
  (`test_screenshot_audit.py`) — this test has two assertions: (1)
  `assert "—" in result` → change to `assert "no description" in result`; (2)
  `assert "(no description)" not in result` → remains unchanged and continues to
  pass (the new fallback contains `"no description"` without parentheses, so
  the no-parens guard is still meaningful).
- `skill_picker._rebuild_list` (`overlays/skill_picker.py:210`) uses a
  conditional expression `_desc = candidate.description[:40] if candidate.description else "—"`,
  **independent of the constant**. The format string at line 213 wraps `_desc`
  in `[dim]...[/dim]` already (`f"...  [dim]{_desc}[/dim]"`), so the
  replacement must be the **plain string** `"no description"`, not
  `_NO_DESCRIPTION_FALLBACK` (which is already markup-wrapped and would produce
  double-nested `[dim][dim]no description[/dim][/dim]`). As part of M2,
  replace the `"—"` in the ternary else-clause with `"no description"`:
  `_desc = candidate.description[:40] if candidate.description else "no description"`.
  After that change, update the following existing tests concurrently:
  - `test_list_row_empty_description` (`test_skill_picker_descriptions.py:49`) —
    change assertion from `"[dim]—[/dim]"` to `"[dim]no description[/dim]"`.
  - `test_detail_pane_empty_description_fallback` (`test_skill_picker_descriptions.py:100`)
    and `test_detail_pane_disabled_skill_still_shows_fallback` (`:113`) — both
    assert `any("(no description)" in c ...)` against `_refresh_detail` output.
    These assertions are **currently failing** against the existing
    `"[dim]—[/dim]"` fallback (the parenthesised form never appears in the
    rendered Static content). M2 does not make them green — it only changes the
    rendered text. Update both assertions to
    `assert any("no description" in c for c in contents)` (no parentheses;
    `str(s.content)` on a markup-mode Static returns the raw markup string, so
    `"no description"` will be found within `"[dim]no description[/dim]"`).

---

## Implementation order

1. **AC-DESC-H1** first — pure data plumbing on the slash side; unblocks the
   majority of the user-visible win without touching the panel renderer.
2. **AC-DESC-H2** second — additive `SlashCandidate` fields; depends on no
   prior step but should land before M1 so the panel has data to render.
3. **AC-DESC-M1** third — panel layout extension; depends on H2 fields
   existing.
4. **AC-DESC-M2** last — fallback hygiene; trivially independent but easier to
   verify after H1 lands (so test fixtures show the new strings only when
   genuinely missing).

---

## Test file layout

```python
# tests/tui/test_ac_desc_completion_preview.py

class TestACDescH1SlashDataPlumbing: ...    # 5 tests
class TestACDescH2SkillDataPlumbing: ...    # 5 tests
class TestACDescM1PanelRender: ...          # 5 tests
class TestACDescM2EmdashFallback: ...       # 3 tests
# Total: 18 new tests (+ 3 existing tests updated in-place; see M2)
```

All tests use `_FakeInput` / `types.SimpleNamespace` for the `_slash_*` dicts
and direct construction of `SlashCandidate` / `SkillCandidate` for the panel
tests. No full app runs required; `SlashDescPanel` tests can mount the widget
in isolation via `App.run_test` if `RichLog.write` markup parsing must hit the
real Textual path — otherwise capture writes via a `_FakeRichLog` shim.

---

## Out of scope (do not bundle)

- `PreviewPanel` (path-completion preview) layout changes — separate widget,
  separate `--slash-only` CSS branch.
- Subcommand completion preview (`SLASH_SUBCOMMAND` context) — would require
  per-subcommand description in `SUBCOMMANDS`, which the registry does not
  currently carry.
- New `concept.md` clauses or composer-concept ASSIST-frame edits — the
  changes are purely inside the existing `--slash-only` ASSIST mode and add no
  new state.
- Localisation / i18n of the fallback string.
