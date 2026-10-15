# Skill Picker — Empty Description Fallback

**Status:** IMPLEMENTED
**Date:** 2026-04-28
**Branch base:** `feat/textual-migration`
**Addresses:** SP-1, SP-2
**Test file:** `tests/tui/test_skill_picker_descriptions.py`
**Estimated tests:** 6

---

## Summary

When a skill has no `description:` key in its SKILL.md frontmatter, the picker shows trailing whitespace in the list row and a silent gap in the detail pane. Both surfaces should show an explicit fallback glyph/label so users know the field is intentionally absent, not a rendering bug.

---

## SP-1 — List row: empty description leaves trailing spaces

### Problem

`hermes_cli/tui/overlays/skill_picker.py:181`

```python
Option(
    f"${candidate.name}{disabled_badge}  {candidate.description[:40]}",
    id=candidate.name,
)
```

When `candidate.description` is `""`, the row renders as `$skillname  ` — two trailing spaces, no hint that description is missing. Visually indistinguishable from a skill whose description is simply short.

### Fix

Extract description text before building the Option label:

```python
_desc = candidate.description[:40] if candidate.description else "—"
Option(
    f"${candidate.name}{disabled_badge}  [dim]{_desc}[/dim]",
    id=candidate.name,
)
```

The `—` glyph (em-dash) is a standard "not set" signal for the narrow list row (40-char limit). The detail pane uses the more descriptive `(no description)` text because it has space. Wrapping in `[dim]` applies to both the real description and the fallback, keeping the style consistent.

### Behavior table

| `candidate.description` | Rendered row fragment |
|------------------------|----------------------|
| `"Scrape URLs"` | `$skillname  [dim]Scrape URLs[/dim]` |
| `""` | `$skillname  [dim]—[/dim]` |
| `None` (shouldn't happen, but `or ""` in from_skill_info) | `$skillname  [dim]—[/dim]` |
| Long (>40 chars) | `$skillname  [dim]{first 40 chars}[/dim]` |

### Tests (3)

- `test_list_row_with_description` — Option label contains `[dim]Scrape URLs[/dim]` for a skill with description
- `test_list_row_empty_description` — Option label contains `[dim]—[/dim]` for a skill with `description=""`
- `test_list_row_long_description_truncated` — description truncated at 40 chars in label

---

## SP-2 — Detail pane: description silently omitted

### Problem

`hermes_cli/tui/overlays/skill_picker.py:198`

```python
if selected.description:
    widgets.append(Static(selected.description))
```

When `selected.description` is falsy, no description widget is appended. The detail pane jumps straight from the bold skill name to the "TRIGGER when:" section (or nothing), leaving a confusing gap for users wondering if the picker loaded the skill correctly.

### Fix

Replace the conditional with an unconditional render that uses a dim fallback:

```python
desc_text = selected.description or "[dim](no description)[/dim]"
widgets.append(Static(desc_text, markup=True))
```

`markup=True` is passed explicitly for clarity — it is already the default in Textual 8.x and does not change behavior for real descriptions. The unconditional render path, not the `markup=True` argument, is the actual fix.

### Behavior table

| `selected.description` | Widget rendered |
|------------------------|----------------|
| `"Scrape URLs and return markdown"` | `Static("Scrape URLs and return markdown", markup=True)` |
| `""` | `Static("[dim](no description)[/dim]", markup=True)` |

### Tests (3)

- `test_detail_pane_description_shown` — detail pane has a Static whose `.content` contains the description text
- `test_detail_pane_empty_description_fallback` — detail pane has a Static whose `.content` contains `(no description)`; no implicit empty gap between name and TRIGGER section
- `test_detail_pane_disabled_skill_still_shows_fallback` — for a disabled skill with `description=""`, assert: (1) a Static with `.content` containing `(no description)` is present, AND (2) a Static with `.content` containing `Skill is disabled` is present; both must appear, not just the disabled notice

---

## Implementation order

1. SP-1 first — list row change is isolated to one f-string; no test setup needed beyond a mock SkillCandidate
2. SP-2 second — detail pane needs a mounted DOM or direct `_refresh_detail` call; SP-1 tests de-risk the candidate mock pattern

---

## Test file layout

```python
# tests/tui/test_skill_picker_descriptions.py

import pytest
from textual.app import App, ComposeResult
from textual.widgets import OptionList
from textual.containers import ScrollableContainer
from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
from hermes_cli.tui.types.skill_candidate import SkillCandidate

def _make_candidate(name="my-skill", description="", enabled=True):
    return SkillCandidate(
        name=name,
        description=description,
        trigger_phrases=[],
        do_not_trigger=[],
        source="user",
        enabled=enabled,
    )

class _PickerApp(App):
    """Minimal App host for SkillPickerOverlay; avoids HermesApp VarSpec crash."""
    def __init__(self, picker: SkillPickerOverlay):
        super().__init__()
        self._picker = picker
    def compose(self) -> ComposeResult:
        yield self._picker

class TestListRowDescriptions:   # 3 tests
    @pytest.mark.asyncio
    async def test_list_row_with_description(self): ...
    @pytest.mark.asyncio
    async def test_list_row_empty_description(self): ...
    @pytest.mark.asyncio
    async def test_list_row_long_description_truncated(self): ...

class TestDetailPaneDescriptions:  # 3 tests
    @pytest.mark.asyncio
    async def test_detail_pane_description_shown(self): ...
    @pytest.mark.asyncio
    async def test_detail_pane_empty_description_fallback(self): ...
    @pytest.mark.asyncio
    async def test_detail_pane_disabled_skill_still_shows_fallback(self): ...

# Total: 6 tests
```

All tests mount a `SkillPickerOverlay` inside `_PickerApp` (a minimal `App` subclass — never `HermesApp`, which crashes with a VarSpec error on `run_test()`).

**Test setup pattern:**

```python
async with _PickerApp(SkillPickerOverlay()).run_test() as pilot:
    picker = pilot.app.query_one(SkillPickerOverlay)
    # Set _candidates INSIDE the async with block — on_mount wipes any pre-mount value
    picker._candidates = [_make_candidate(name="my-skill", description="Scrape URLs")]
    picker._rebuild_list()
    await pilot.pause()
    option_list = picker.query_one("#picker-list", OptionList)
    # Use get_option(id) to skip source-group header at index 0
    label = option_list.get_option("my-skill").prompt
    assert "[dim]Scrape URLs[/dim]" in label
```

**SP-2 detail pane setup:** `_selected_candidate()` reads `option_list.highlighted`, which is `None` after `clear_options()` resets it. Preferred pattern: mock `picker._selected_candidate = lambda: candidate` before calling `_refresh_detail()`. This is simpler and avoids dependency on OptionList internal state. The `highlighted`-index approach (set `option_list.highlighted = 1`) also works but requires knowing that index 0 is the source-group header.

**`await pilot.pause()` required** after every `_rebuild_list()` / `_refresh_detail()` call — `remove_children()` and `mount()` schedule DOM updates that must be flushed before assertions.

**`test_list_row_long_description_truncated`:** use a description of 50+ chars; assert the first 40 chars are present in the label AND the 41st char is absent.

Access Static text via `static_widget.content` (not `.renderable` — that attribute does not exist in Textual 8.x).
