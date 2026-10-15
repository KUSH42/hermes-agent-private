# Startup — Banner Geometry & Skills Panel Discoverability Spec

**Status:** IMPLEMENTED
**Date:** 2026-05-10
**Branch base:** `feat/textual-migration`
**Addresses:** Screenshot audit 2026-05-10 MED-2, MED-3, MED-4
**Test file:** `tests/tui/test_startup_panel_layout.py`
**Estimated tests:** 11

---

## Summary

The startup panel as captured in the 2026-05-10 audit shows three independent issues: (1) the ASCII banner is clipped on its left edge when the panel is narrower than the banner's design width; (2) the Available Skills list collapses into a cascade of `…+N more` truncations (worst case `…+28 more` for mlops), making most skills undiscoverable from the cold-start surface; (3) the version-check banner carried a stale `u dismiss` keybind glyph — the rendering at `hermes_cli/banner.py:1081` was already fixed by commit `9fc043696`, but a stale code comment at line 744 still references the old keybind. SBP-3 cleans up that comment and adds regression tests. Estimated tests drop by 1 vs. original draft (SBP-2c deferred — see Non-Goals).

---

## SBP-1 — Banner clips silhouette when panel narrower than design width

### Problem

`build_welcome_banner()` (`hermes_cli/banner.py:815`) fixes the left column width at the hero-art width returned by `get_cached_hero_width()` (line 888), regardless of `console.width`. When the terminal is narrower than the hero art, Rich wraps or clips the left column, producing an asymmetric silhouette where wide rows lose their leading character while narrow rows keep their indentation:

```
   /####/         \####\          ← narrow rows: indent OK
   /####/_________\####\
  /############################\  ← wide rows: leading char dropped
```

### Fix

**SBP-1a — Tier-based art selection.** Add a helper in `hermes_cli/banner.py` that selects the widest banner variant that fits the available console width. Two variants already exist:

- `HERMES_CADUCEUS` — hero art (resolves to ~60 cols via `get_cached_hero_width()`)
- `COMPACT_BANNER` — reduced art (already defined at line 105)

Two new constants to define in `hermes_cli/banner.py`:

- `BANNER_MINI` — single-row glyph (target ≥24 cols; author the art as part of this spec)
- `BANNER_TEXT_FALLBACK` — plain text `"Hermes"` wordmark, one row, any width

**SBP-1b — Selection helper.**

```python
_MIN_RIGHT_COL_WIDTH = 32  # minimum chars needed by the right info column

def _select_banner_hero(console_width: int) -> tuple[str, int]:
    """Return (hero_markup, measured_width) for the widest variant that fits."""
    _, hero_w = get_cached_hero_width()
    if hero_w <= console_width - _MIN_RIGHT_COL_WIDTH:
        return resolve_banner_hero_assets()[0], hero_w
    for art, w in [
        (COMPACT_BANNER, _measure_plain_width(COMPACT_BANNER)),
        (BANNER_MINI,    _measure_plain_width(BANNER_MINI)),
    ]:
        if w <= console_width - _MIN_RIGHT_COL_WIDTH:
            return art, w
    return BANNER_TEXT_FALLBACK, _measure_plain_width(BANNER_TEXT_FALLBACK)

def _measure_plain_width(markup: str) -> int:
    """Max plain-text line length after stripping Rich markup."""
    plain = Text.from_markup(markup).plain
    return max((len(ln) for ln in plain.splitlines()), default=0)
```

**SBP-1c — Wire into `build_welcome_banner()`.** Replace the existing lines 888–891:

```python
# OLD
try:
    _, _hero_width = get_cached_hero_width()
except Exception:
    _hero_width = 30
layout_table.add_column("left", justify="left", width=_hero_width, no_wrap=True)

# NEW
try:
    _hero_markup, _hero_width = _select_banner_hero(console.width)
except Exception:
    _hero_markup, _hero_width = HERMES_CADUCEUS, 30
layout_table.add_column("left", justify="left", width=_hero_width, no_wrap=True)
```

Only the column-width line and the `elif print_hero:` branch (lines 906-914) change. The `hero_renderable` and `hero_text` branches are caller-controlled (TTE animation frames) and must remain untouched:

```python
# lines 906-914 — elif print_hero: branch only
elif print_hero:
    left_top.extend([Text(""), render_banner_hero_text(_hero_markup), Text("")])
```

Drop the existing skin-override look-up inside this branch (lines 908-913) because `_select_banner_hero()` already calls `resolve_banner_hero_assets()` which applies the skin override.

### Tests (5)

- `test_banner_hero_renders_at_wide_console` — `console.width=120` selects `HERMES_CADUCEUS`; measured left-col width ≤ 120.
- `test_banner_drops_to_compact_at_medium_console` — `console.width=55` selects `COMPACT_BANNER`.
- `test_banner_drops_to_mini_at_narrow_console` — `console.width=35` selects `BANNER_MINI`.
- `test_banner_text_fallback_at_very_narrow_console` — `console.width=20` selects `BANNER_TEXT_FALLBACK`.
- `test_banner_never_clips_left_edge` — for widths 20..120 in steps of 5, the selected art's measured width ≤ `console_width - _MIN_RIGHT_COL_WIDTH`.

After landing: `rm -rf ~/.cache/hermes/banner_geo ~/.cache/hermes/banner_data` per memory rule `feedback_delete_startup_cache.md`.

---

## SBP-2 — Skills panel surfaces only "+N more" without discoverable expansion

### Problem

`_format_skill_list()` (`hermes_cli/banner.py:753`) caps each category at `width=47` chars, hiding the majority of skills behind `…+N more`. With 28 hidden mlops skills and 10 hidden creative/software-development skills, the cold-start surface offers no path to see or invoke them. There is no affordance telling the user how to reach the full skill list.

### Fix

**SBP-2a — Add a discoverable `?` affordance row at the end of the skills section.**

After the skills loop at `hermes_cli/banner.py:1048-1054` (the block ending with `right_lines.append(f"[dim {dim}]No skills installed[/]")`), add a conditional footer:

```python
# after the for/else block at lines 1048-1054
_any_overflow = skills_by_category and any(
    "…+" in _format_skill_list(sorted(skills_by_category[cat]))
    for cat in skills_by_category
)
if _any_overflow:
    right_lines.append(f"[dim {dim}]  ↳ press ? for full skill index[/]")
```

This line renders only when at least one category has hidden items (i.e., any `…+N more` was produced). When all skills fit within their width budget, suppress the footer.

**SBP-2b — Wire `?` to `SkillPickerOverlay` in `StartupBannerWidget`.**

Add a key binding in `hermes_cli/tui/widgets/startup_banner.py` (`StartupBannerWidget`):

```python
BINDINGS = [
    ...existing...,
    Binding("question_mark", "open_skill_picker", "Skill index", show=False),
]

def action_open_skill_picker(self) -> None:
    from hermes_cli.tui.overlays.skill_picker import SkillPickerOverlay
    self.app.push_screen(SkillPickerOverlay())
```

The `SkillPickerOverlay` already exists at `hermes_cli/tui/overlays/skill_picker.py:38`.

### Behavior table

| Panel state | Display |
|---|---|
| Any category has hidden skills | `…+N more` row + `↳ press ?` footer |
| All categories fit within width budget | no `…+N more`, no footer |
| `?` keypress on startup | `SkillPickerOverlay` opens |

### Tests (4)

- `test_skill_panel_affordance_row_present` — when `_format_skill_list` overflows, the right-column output includes `↳ press ?`.
- `test_skill_panel_no_affordance_when_nothing_hidden` — when all skills fit, the `↳ press ?` row is absent.
- `test_skill_picker_binding_registered` — `StartupBannerWidget` has a binding for `question_mark` → `open_skill_picker`.
- `test_skill_panel_overflow_text_present` — `…+N more` appears in rendered output when skill count exceeds width budget.

---

## SBP-3 — Version-check banner stale comment (rendering fix already landed)

### Problem

Commit `9fc043696` updated the rendered dismiss hint at `hermes_cli/banner.py:1081` to `/dismiss to hide`. The rendering is correct. However, the module-level comment at line 744 still reads:

```python
# Tracks the current session's behind value for the 'u' dismiss action.
_session_update_behind: int = 0
```

The `'u' dismiss action` reference is stale and misleading since the keybind was removed.

### Fix

Update the comment at `hermes_cli/banner.py:744`:

```python
# OLD
# Tracks the current session's behind value for the 'u' dismiss action.

# NEW
# Tracks the current session's behind value for the /dismiss slash command.
```

### Tests (2)

- `test_version_banner_shows_slash_dismiss` — rendered version-check banner contains `/dismiss`, does not contain the literal strings `"u dismiss"` or `" u "`.
- `test_dismiss_slash_command_is_registered` — the `/dismiss` handler is reachable in `hermes_cli/tui/services/commands.py` (import + call path exists, no `AttributeError`).

---

## Non-Goals

- **Recency-based skill sort (originally SBP-2a):** `SkillCandidate` has no `last_invoked_at` field and no `state.db` tracking exists. Adding recency infrastructure is out of scope; alphabetical ordering (current behavior) is retained.
- **Clickable `…+N more` text (originally SBP-2c):** `_format_skill_list()` returns a plain Rich markup string rendered to console output. Inline click targets on arbitrary markup spans are not supported in this rendering model. Deferred.
- New banner art design decisions (only sizing/fallback logic; `BANNER_MINI` art to be authored at implementation time within the ≥24-col constraint).
- Slash-command registry refactor.
- Skill-overlay redesign beyond opening `SkillPickerOverlay`.

---

## Implementation order

1. **SBP-3 first** — one-line comment fix, no risk.
2. **SBP-1 second** — banner geometry, isolated to `hermes_cli/banner.py`; requires authoring `BANNER_MINI` art.
3. **SBP-2 third** — skills affordance row + `StartupBannerWidget` binding; touches `banner.py` and `startup_banner.py`.

---

## Test file layout

```python
# tests/tui/test_startup_panel_layout.py

class TestBannerGeometry:        # 5 tests (SBP-1)
class TestSkillPanelDisplay:     # 4 tests (SBP-2)
class TestVersionCheckBanner:    # 2 tests (SBP-3)
# Total: 11 tests
```

Use `_FakeBannerConsole` (wraps Rich `Console` with controllable `.width`), `_FakeSkillRegistry` (list of skill names by category). Banner tests inject `console.width` via `_select_banner_hero(width)` directly — no full app run needed. `test_skill_picker_binding_registered` imports `StartupBannerWidget` and checks its `BINDINGS` list directly.

---

## Cache invalidation

After landing SBP-1:

```bash
rm -rf ~/.cache/hermes/banner_geo ~/.cache/hermes/banner_data
```

(Per memory rule `feedback_delete_startup_cache.md`.)
