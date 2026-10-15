# Hermes TUI — Visual Polish Spec

**Status:** IMPLEMENTED

Status: Draft
Priority: P1
Depends on: feat/textual-migration (merged)

## Goal

One targeted pass of design consolidation that makes tool call presentation, overlays, and the status/hint bars feel designed as a system rather than assembled feature-by-feature.

---

## Problem

Five concrete gaps across `tool_blocks/_header.py`, `sub_agent_panel.py`, `widgets/message_panel.py`, `overlays.py`, and `widgets/status_bar.py`:

**1. Three collapsed-line dialects.**
`ToolHeader`, `SubAgentHeader`, and `ReasoningPanel` collapsed stub each render a one-line collapsed summary with incompatible anatomy — different gutter position, separator character, glyph placement. A vertical scroll through OutputPanel reads as three separate UI systems.

**2. Two collapse models.**
`ToolPanel` uses binary `collapsed: bool` (explicitly resolved by the binary-collapse spec). `SubAgentPanel` re-introduced a 3-state `CollapseState` (EXPANDED/COMPACT/COLLAPSED) with three bindings. The interaction model diverges by panel type.

**3. Overlay grammar has no shared contract.**
Six overlays use different title conventions: some use an inner `Static` header, some use no title at all. Separator characters vary (`  `, ` · `, ` / `). Hint verbs vary (`close`/`dismiss`/`exit`). `YoloConfirmOverlay` does not visually signal danger.

**4. Gutter widths drift across the panel tree.**
Top-level ToolHeader: 3 cells. SubAgentPanel root: 4 cells. SubAgentPanel child: 5 cells. ChildPanel inner header: 1 cell. Labels never column-align across a mixed-depth view.

**5. Emoji in three places.**
Active-file breadcrumb `📄`, image attachment `📎`, and YOLO `⚡` use emoji which have ambiguous terminal widths and no Nerd Font skin support. A Nerd Font variant with accessible fallback is the correct mechanism.

---

## Goals

1. All collapsed-block summary rows share one anatomy: gutter + icon + label + stats + state-glyph.
2. Collapse state is binary everywhere. `SubAgentPanel` COMPACT mode removed (or simultaneously promoted to ToolPanel, keeping the models in sync).
3. All overlays use `Widget.border_title` for heading and a shared `hint_fmt()` function for footer hints.
4. Gutter column is 4 cells everywhere in the panel tree. Labels column-align.
5. Emoji replaced with Nerd Font glyphs gated on `_nf_or_text()` helper with accessible text fallback.
6. `ReasoningPanel` collapsed stub uses ToolHeader segment anatomy.
7. Flash color does not collide with completed-state color. Flash uses `$accent`; success state uses `dim green`.
8. `SubAgentHeader` badge format: one grammar, width-adaptive, using `_format_elapsed_compact`.
9. `StatusBar` full-width path: dynamic info (bar, ctx) left-anchored; static identity (model, session) demoted to center.
10. `YoloConfirmOverlay`: danger visually signaled via left accent border. Primary action (Enable/Disable) prominent; Cancel default-variant.

---

## Non-Goals

- No new features. Every change clarifies existing information; nothing is added.
- No rebuild of PickerOverlay, SessionOverlay, or WorkspaceOverlay — CSS-level changes only.
- No changes to streaming mechanics, ResponseFlowEngine, or data flow.
- No ToolPanel keyboard binding changes.
- No changes to drawille/helix animation logic inside ThinkingWidget — only border and handoff timing.
- No change to the 80-col `max-width` cap on overlays.

---

## Design

### D1 — Shared collapsed-line anatomy

Every collapsed block uses this anatomy (identical to what `ToolHeader._render_v4` already produces):

```
[gutter:4]  [icon:1-2]  [label:auto]  ....  [stats:n]  [control:2]  [meta:n]
```

- **gutter**: 4 cells always. See D2 for variants.
- **icon**: tool category icon (`get_tool_icon`), reasoning glyph, or agent glyph.
- **label**: bold, truncates at available cells with `…`
- **stats**: named segments passed to `_trim_tail_segments` (diff counts, linecount, child-call count, error count)
- **control**: chevron (`▸`/`▾`) or spinner when running
- **meta**: duration, flash message, stderr warning

`ReasoningPanel` and `SubAgentHeader` produce named segment lists and render through the same `_trim_tail_segments` path.

### D2 — Gutter unification

| Context | Current width | Current text | Target text |
|---|---|---|---|
| top-level ToolHeader unfocused | 3 | `"  ┊"` | `"  ┊ "` (4) |
| top-level ToolHeader focused | 3 | `"  ┃"` | `"  ┃ "` (4) |
| SubAgentHeader depth-0 root | 4 | `"  ┃ "` | no change |
| SubAgentHeader child non-last | 5 | `"  ├─ "` | `" ├─ "` (4) |
| SubAgentHeader child last | 5 | `"  └─ "` | `" └─ "` (4) |
| ChildPanel inner ToolHeader (`_is_child=True`) | 1 | `" "` | `"    "` (4) |

`FIXED_PREFIX_W` in `ToolHeader._render_v4` increments from 3 to 4 for top-level (the trailing space). All tail budget calculations adjust: `tail_budget = max(0, term_w - FIXED_PREFIX_W - MIN_LABEL_CELLS - 2)`.

The 1-cell shift to top-level label start is visible but acceptable for column coherence.

### D3 — SubAgentPanel binary collapse

Replace:
```python
class CollapseState(IntEnum):
    EXPANDED  = 0
    COMPACT   = 1
    COLLAPSED = 2

collapse_state: reactive[CollapseState] = reactive(CollapseState.EXPANDED)
```

With:
```python
collapsed: reactive[bool] = reactive(False)
```

Binding changes:
- `space` → `action_toggle_collapse` sets `collapsed = not collapsed` (already exists at line 200 of sub_agent_panel.py)
- `ctrl+x` → `action_collapse_subtree` sets `collapsed = True` (already exists at line 224)
- `ctrl+e` → `action_expand_all` — unchanged
- `ctrl+shift+k` → `action_compact_all` — unchanged

Remove entirely:
- `Binding("c", "toggle_compact", ...)` from `BINDINGS` list
- `action_toggle_compact` method (was the COMPACT mid-state toggle)

`watch_collapsed(v: bool)`: sets `_body.display = not v`, removes `--collapsed` class, does NOT iterate children's compact state (that is now only driven by `action_expand_all` / `action_compact_all`).

Default for depth >= 1: `self.collapsed = True` set in `on_mount` (was `_initial_collapse = COMPACT`).

### D4 — Overlay: border-title + unified hint

**Border-title**: all overlays set `self.border_title` in `show_overlay()` (or `on_mount` for static-title overlays like `ToolPanelHelpOverlay`). `border_subtitle` (right-aligned) is also a writable property in Textual 8.2.3 (paired with `border_title`).

Add to each overlay's `DEFAULT_CSS` block:
```css
OverlayName {
    border-title-align: left;
    border-title-color: $accent;
    border-subtitle-align: right;
    border-subtitle-color: $text-muted;
}
```

Overlays in `overlays.py` to update (12 total):
- `HelpOverlay`, `UsageOverlay`, `CommandsOverlay`, `WorkspaceOverlay`, `SessionOverlay`, `ToolPanelHelpOverlay`
- `PickerOverlay` (base class — propagates to `VerbosePickerOverlay`, `ModelPickerOverlay`, `SkinPickerOverlay`)
- `YoloConfirmOverlay`, `ReasoningPickerOverlay`

Note: `VerbosePickerOverlay`, `ModelPickerOverlay`, `SkinPickerOverlay` inherit from `PickerOverlay` — updating `PickerOverlay.DEFAULT_CSS` covers them. Confirm no override CSS in subclasses blocks the property.

Remove internal `Static("  title")` / `Static("  header")` widgets in the bodies of: `HelpOverlay` (no title currently — add one), `UsageOverlay` (no title — add one), `WorkspaceOverlay` (no explicit title — add one), `YoloConfirmOverlay` (`#yco-header`), `ReasoningPickerOverlay` (`#rpo-header`), and the `PickerOverlay` base header (`picker-header` class). Keep the existing `#mpo-current` / `#spo-current` Statics in `ModelPickerOverlay` / `SkinPickerOverlay` — these show current value, not titles.

Add to module-level imports in `overlays.py`:
```python
from hermes_cli.tui._hint_fmt import hint_fmt
```

All overlay footer hint `Static` text changes from inline strings to `hint_fmt([("key", "verb"), ...])` calls. `_hint_fmt.py` is created in Step 3 before Step 4 consumes it.

Textual 8.x: both `Widget.border_title` and `Widget.border_subtitle` are stable writable string properties since ~Textual 0.40.

**Unified hint footer**: extract `_fmt` function and `_SEP = "  [dim]·[/dim]  "` constant from `status_bar.py` into new module `hermes_cli/tui/_hint_fmt.py`. `_build_hints` stays in `status_bar.py` (only consumed there). The new module exports a single function:

```python
def hint_fmt(pairs: list[tuple[str, str]], key_color: str = "") -> str:
    """Format key/verb pairs as a dim hint line with standard separator."""
```

`key_color` defaults to empty string — caller passes `app.get_css_variables().get("primary", "#5f87d7")` when the color is known; overlays that don't have app access at hint-build time pass `""` and get plain bold. All overlay footer `Static` values change from inline Rich strings to `hint_fmt([("key", "verb"), ...])` calls.

Standard separator: `"  ·  "`. Standard verbs: `navigate`, `confirm`, `close` (never `dismiss`, `exit`).

**YOLO overlay redesign**:

```
┌── YOLO mode ───────────────────────────── ACTIVE ─┐   <- border-title + border-subtitle
│                                                    │
│  All tool approval prompts will be skipped.        │
│  Tools run without confirmation.                   │
│                                                    │
│   [ Disable ]   [ Cancel ]                         │
│                                                    │
│  Space · Esc close                                 │
└────────────────────────────────────────────────────┘
```

- State (`ACTIVE` / `inactive`) lives in `border_subtitle` (right-aligned). Set in `refresh_data`.
- Left accent border: CSS `border-left: outer $warning 30%` on `YoloConfirmOverlay` when `--yolo-active` class present. This provides the danger signal without a custom `render_line` override.
- Button row: mutually exclusive — show only `Enable` (when inactive) or `Disable` (when active), plus `Cancel`. Current code already toggles display; keep that logic.
- `Enable` variant: `"warning"`. `Disable` variant: `"success"`. `Cancel` variant: `"default"`.

### D5 — Nerd Font glyph helper

New function in `hermes_cli/tui/utils.py`:

```python
def _nf_or_text(glyph: str, fallback: str, app: "object | None" = None) -> str:
    """Return NF glyph if terminal supports it, else fallback text."""
    import os
    if os.environ.get("HERMES_ACCESSIBLE") or os.environ.get("HERMES_NO_UNICODE"):
        return fallback
    if app is not None:
        try:
            cs = app.console.color_system  # type: ignore[attr-defined]
            if cs is None or cs == "standard":
                return fallback
        except Exception:
            pass
    return glyph
```

Usage sites and glyphs:

| Site | Current | NF glyph | Codepoint | Fallback |
|---|---|---|---|---|
| `StatusBar` active-file (editing) | `📄` | `` | U+F040 nf-fa-pencil | `editing` (verb) |
| `StatusBar` active-file (reading) | `📄` | `` | U+F02D nf-fa-book | `reading` |
| `StatusBar` active-file (running) | `📄` | `` | U+F120 nf-fa-terminal | `running` |
| `StatusBar` active-file (searching) | `📄` | `` | U+F002 nf-fa-search | `searching` |
| `UserMessagePanel` images | `📎` | `` | U+F0C6 nf-fa-paperclip | `[attach]` |
| `YoloConfirmOverlay` + flash hint | `⚡` | `` | U+F0E7 nf-fa-bolt | `[!]` |
| `ReasoningPanel` collapsed icon | (none) | `` | U+F5DC nf-fa-brain | `[R]` |

Active-file verb selection: map `ToolCategory` enum to verb string (new small dict in `status_bar.py`). Use verb as fallback text; glyph replaces `📄` in NF mode.

### D6 — StatusBar layout order

Full-width path (width >= 60) only. Reorder left section:

Before: `model · session · bar% · ctx`
After: `bar% · ctx · model · session`

No change to narrow (< 60) or minimal (< 40) paths — they already omit model/session.

Implementation: build `left` `Text` in new order. `pad` calculation unchanged (right-anchor `state_t` already handled separately).

### D7 — Flash color

In `ToolHeader._render_v4`, the flash style dict:

```python
_flash_style = {
    "success": "dim green",
    "warning": "dim yellow",
    "error": "dim red",
    "accent": "dim cyan",
    "neutral": "dim",
}.get(self._flash_tone, "dim green")
```

Replace with:
```python
_flash_style = "dim red" if self._flash_tone == "error" else f"dim {accent_color}"
```

where `accent_color = getattr(self, "_focused_gutter_color", "#5f87d7")`. Flash events are transient UI notifications; they should not share color with semantic success/error state on the icon.

### D8 — ReasoningPanel collapsed stub

Replace `_update_collapsed_stub` body:

```python
# current
t.append("▸ ", style=f"bold {k}")
t.append(f"Reasoning collapsed · {n}L", style="dim")

# proposed
# Gutter matches surrounding ToolHeader (unfocused, non-child)
gutter = Text("  ┊ ", style="dim")
icon_glyph = _nf_or_text("", "[R]", app=self.app)
icon = Text(f" {icon_glyph}", style="dim")
label = Text(" Reasoning", style="bold")
segments = [
    ("linecount", Text(f"  {n}L", style="dim")),
    ("chevron",   Text("  ▸", style="dim")),
]
# width from self.size.width (available after mount)
w = self.size.width or 80
budget = max(0, w - 4 - 2 - len(" Reasoning") - 2)
trimmed = _trim_tail_segments(segments, budget)
tail = Text()
for _, seg in trimmed:
    tail.append_text(seg)
t = Text()
t.append_text(gutter)
t.append_text(icon)
t.append_text(label)
t.append_text(tail)
self._collapsed_stub.update(t)
```

Import `_trim_tail_segments` from `hermes_cli.tui.tool_blocks._header`.

### D9 — SubAgentHeader badge format

Replace three-branch `update()` implementation. New approach: compute segments, measure against available width.

Module-level imports to add at top of `sub_agent_panel.py`:
```python
from hermes_cli.tui.widgets.utils import _format_elapsed_compact
from hermes_cli.tui.tool_blocks._header import _trim_tail_segments
```

```python
def update(self, child_count: int, error_count: int, elapsed_ms: int, done: bool) -> None:
    # _format_elapsed_compact and _trim_tail_segments imported at module level
    elapsed_s = elapsed_ms / 1000.0
    elapsed_str = _format_elapsed_compact(elapsed_s)

    # _accessibility_mode() is the function at line 28 of sub_agent_panel.py (not _accessible_mode from _header.py)
    if _accessibility_mode():
        badge = f"calls:{child_count} err:{error_count} dur:{elapsed_str}"
        self._badges.update(badge)
    else:
        segments = [("calls", Text(f"  {child_count} calls", style="dim"))]
        if error_count > 0:
            err_word = "error" if error_count == 1 else "errors"
            # read warning color from app CSS vars if possible
            try:
                warn_color = self.app.get_css_variables().get("status-warn-color", "#FFA726")
            except Exception:
                warn_color = "#FFA726"
            segments.append(("errors", Text(f"  {error_count} {err_word}", style=f"bold {warn_color}")))
        segments.append(("duration", Text(f"  {elapsed_str}", style="dim")))
        # Guard: width may be 0 before mount; use 80 fallback
        try:
            w = self.app.size.width if self.app else 80
        except Exception:
            w = 80
        budget = max(0, w - 20)  # rough estimate; gutter+label budget unknown here
        trimmed = _trim_tail_segments(segments, budget)
        tail = Text()
        for _, seg in trimmed:
            tail.append_text(seg)
        self._badges.update(tail)

    # state classes
    if error_count > 0:
        self._badges.add_class("--has-errors")
        self._badges.remove_class("--done")
    elif done:
        self._badges.remove_class("--has-errors")
        self._badges.add_class("--done")
    else:
        self._badges.remove_class("--has-errors")
        self._badges.remove_class("--done")
```

Note: `budget = w - 20` is a rough estimate because SubAgentHeader does not have access to exact gutter+icon+label widths at update-call time. A future refactor can pass exact widths; for now the estimate drops segments gracefully before text overflows.

### D10 — ThinkingWidget → ReasoningPanel visual handoff

**ThinkingWidget CSS addition:**
```css
ThinkingWidget.--active {
    height: 3;
    display: block;
    border-left: vkey $primary 15%;   /* same as ReasoningPanel */
}
```

**ReasoningPanel.open_box() addition:**
```python
# After clearing live_buf and resetting state:
try:
    from hermes_cli.tui.widgets.message_panel import ThinkingWidget
    for tw in self.app.query(ThinkingWidget):
        if tw.has_class("--active"):
            tw.deactivate()
            break
except Exception:
    pass
```

Note: Textual 8.x does not expose `styles.opacity` as a settable property from Python (only via CSS animation). The handoff is instant rather than cross-faded. Acceptable: the left gutter border provides spatial continuity without requiring an opacity transition.

### D11 — _EchoBullet color fallback

In `_EchoBullet.on_mount()`:

```python
# current fallback: rule-accent-color → #FFBF00 (amber, same as status-running-color default)
# Problem: user-echo-bullet and running-indicator share same hue; same PulseMixin cadence;
# two simultaneous amber pulses with different meanings
self._bullet_peak = (
    v.get("user-echo-bullet-color") or v.get("rule-accent-color", "#FFBF00")
)

# proposed fallback: user-echo-bullet-color → primary (identity color, not state color)
# user chevron = "you" (identity); running indicator = "in progress" (state) → different hue
self._bullet_peak = (
    v.get("user-echo-bullet-color") or v.get("primary", "#5f87d7")
)
```

Skin authors who want the old amber can set `user-echo-bullet-color: #FFBF00` explicitly.

### D12 — Stderr warning priority in `_DROP_ORDER`

`_DROP_ORDER` controls the **order in which segments are dropped** when the terminal is too narrow to show all of them — it is NOT the visual render order. Segments are appended in the code in the order they should appear visually; `_DROP_ORDER` only governs which ones get culled first.

```python
# current (stderrwarn drops second — too early)
_DROP_ORDER = ["flash", "stderrwarn", "linecount", "chevron", "diff", "chip", "hero"]

# proposed (stderrwarn drops late — near chevron; linecount/hero/chip drop first)
_DROP_ORDER = ["flash", "linecount", "chip", "hero", "diff", "stderrwarn", "chevron"]
```

`stderrwarn` style: `"bold {warn_color}"` where `warn_color = self.app.get_css_variables().get("status-warn-color", "#FFA726")` — not `"dim red"`. Non-dim because it requires user action (press `e` to view stderr).

### D13 — Tail segment zone ordering

Three zones control the **visual append order** of tail segments (distinct from D12's drop priority):

```
STATS  -->  CONTROL  -->  META
```

- **STATS**: `diff`, `linecount`, `hero` — data about the result
- **CONTROL**: `chevron` (or `spinner` when running) — interactive affordance
- **META**: `duration`, `flash`, `stderrwarn` — ephemeral/contextual

Current ordering has `stderrwarn` before `duration` (lines 307–311 in `_render_v4`). Correct META order: `duration` first (stable, always present), then `flash` (transient), then `stderrwarn` (action-required). Resequence the `tail_segments.append` calls accordingly.

To implement: move the `stderrwarn` append block (currently lines 302–309 in `_render_v4`) to after the `duration` append (line 311).

---

## Files Changed

**Modified:**
- `hermes_cli/tui/tool_blocks/_header.py` — D1, D2, D7, D12, D13
- `hermes_cli/tui/sub_agent_panel.py` — D1, D3, D9
- `hermes_cli/tui/widgets/message_panel.py` — D8, D10, D11
- `hermes_cli/tui/overlays.py` — D4 (border-title, hint unification, YOLO styling)
- `hermes_cli/tui/widgets/status_bar.py` — D5 (NF helper calls), D6 (layout order)
- `hermes_cli/tui/utils.py` — D5 (`_nf_or_text` new function)

**New:**
- `hermes_cli/tui/_hint_fmt.py` — D4 `hint_fmt()` helper + `_SEP` constant

---

## Implementation Plan

**Step 1 — Gutter unification (D2)**
Edit `_header.py`: `_is_child` branch → `"    "` (4 spaces). Top-level gutter strings → `"  ┊ "` / `"  ┃ "`. Update `gutter_w = 4` (was 3) in `FIXED_PREFIX_W`. Edit `sub_agent_panel.py` `_set_gutter` to 4-cell forms.

**Step 2 — `_nf_or_text` helper (D5)**
Add function to `utils.py`. Wire into `status_bar.py` active-file section, `overlays.py` YOLO hint string, `widgets/message_panel.py` `_format_images`.

**Step 3 — Hint formatter (D4 partial)**
Create `_hint_fmt.py`. Extract `_fmt`, `_SEP`, `_build_hints` from `status_bar.py`. Re-import in `status_bar.py`. Update all overlay footer `Static` text to call `hint_fmt`.

**Step 4 — Overlay border-title + YOLO redesign (D4)**
Add `border-title-align/color` CSS to all 12 overlay classes (update `PickerOverlay` base to cover 3 subclasses). Remove internal title `Static` widgets. Wire `self.border_title` in `show_overlay()` / `on_mount`. Redesign `YoloConfirmOverlay`: add CSS `YoloConfirmOverlay.--yolo-active { border-left: outer $warning 30%; }`, set `self.border_subtitle` to `"ACTIVE"` or `"inactive"` in `refresh_data`, fix button visibility to show Enable OR Disable (not both).

**Step 5 — StatusBar layout (D6)**
Reorder full-width left section: bar+pct first, then ctx, then model, then session. No change to narrow paths.

**Step 6 — Flash color (D7)**
Simplify `_flash_style` in `_render_v4`. Two branches: `error` → `"dim red"`, all others → `f"dim {accent_color}"`.

**Step 7 — Tail zone ordering + stderr priority (D12, D13)**
Update `_DROP_ORDER`. Resequence `tail_segments.append` calls: STATS zone, then CONTROL, then META in order `[duration, flash, stderrwarn]`. Change `stderrwarn` style string to `bold {warn_color}`.

**Step 8 — ReasoningPanel collapsed stub (D8)**
Replace `_update_collapsed_stub` body with segment-list implementation per D8 design. Import `_trim_tail_segments` and `_nf_or_text`.

**Step 9 — SubAgentHeader badge (D9)**
Replace `SubAgentHeader.update()` with single-grammar implementation per D9 design.

**Step 10 — SubAgentPanel binary collapse (D3)**
Replace `CollapseState` enum with `collapsed: bool` reactive. Touch points:
- `BINDINGS`: remove `Binding("c", "toggle_compact", ...)`
- `action_toggle_compact`: delete method
- `watch_collapse_state` → rename to `watch_collapsed(self, v: bool)`, update body
- `on_mount` (line 122): replace `self.collapse_state = self._initial_collapse` with `self.collapsed = True` for depth>=1
- `_initial_collapse` field: delete
- `watch_collapse_state` body (line 141–152): update CollapseState.COLLAPSED checks to `if v:` / `else:`
- `action_toggle_compact` (line 206): delete
- `action_toggle_collapse` (line 200): update body to `self.collapsed = not self.collapsed`

Update all 50 existing SubAgentPanel tests — search `tests/tui/test_sub_agent_panel.py` for `CollapseState`, `COMPACT`, `collapse_state` and replace with boolean equivalents.

**Step 11 — ThinkingWidget border + handoff (D10)**
Add `border-left: vkey $primary 15%` to `ThinkingWidget.--active` CSS. Add `deactivate()` call in `ReasoningPanel.open_box()`.

**Step 12 — _EchoBullet color (D11)**
Update fallback chain in `on_mount` to use `$primary` instead of `rule-accent-color`.

---

## Test Plan

| Step | Tests | Focus |
|---|---|---|
| 1 (gutter) | 12 | Width=4 for all 4 position variants; label column alignment across mixed-depth mock tree |
| 2 (NF helper) | 6 | NF returned for truecolor/256; fallback for standard/None color_system; env var override |
| 3 (hint fmt) | 8 | `hint_fmt` output per phase; separator `  ·  `; zero-pair guard; import works from status_bar |
| 4 (overlays) | 16 | border_title set on show for each overlay; YOLO button single-action visibility; border-left class; hint footer text |
| 5 (statusbar) | 8 | Bar+pct leads at >=60 cols; model/session position; narrow paths unchanged |
| 6 (flash) | 4 | Non-error tone = accent color; error tone = dim red |
| 7 (tail zones) | 10 | Zone ordering: diff before chevron before duration; stderrwarn after duration; DROP_ORDER sequences |
| 8 (reasoning stub) | 6 | Stub uses gutter `"  ┊ "` (4 cells); linecount segment present; chevron last; NF brain glyph path |
| 9 (badge) | 8 | Single grammar at wide/narrow/accessible; elapsed via `_format_elapsed_compact`; error plural |
| 10 (collapse) | 16 | Binary toggle; ctrl+e expands children; ctrl+shift+k compacts children; depth>=1 defaults collapsed; existing 50 tests updated |
| 11 (handoff) | 4 | ThinkingWidget has border-left in `--active` state; `open_box` deactivates active ThinkingWidget |
| 12 (bullet) | 3 | Fallback to `$primary` not `rule-accent-color`; peak color differs from `status-running-color` default |
| **Total** | **101** | |

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Gutter 1-cell shift is user-visible (all top-level labels move 1 cell right) | Certain | Low | Intentional tradeoff for column coherence; document in commit message |
| Gutter shift breaks existing test expected renders | Medium | Low | Update expected render strings in test fixtures as part of Step 1 |
| `border-left` on YoloConfirmOverlay not rendering in Textual 8.2.3 `outer` border | Low | Low | Verify in local run; fallback to `border-left: inner` or `border-left: vkey` |
| SubAgentPanel collapse removal breaks ChildPanel `set_compact` callers | Medium | Medium | Audit all callers before Step 10; 2 known sites in `child_panel.py` |
| `_trim_tail_segments` called from `SubAgentHeader.update()` before widget is mounted/sized | Medium | Low | Width fallback to 80 when `app.size.width == 0`; segments degrade gracefully |
| NF glyphs misaligned on non-NF terminals despite fallback | Low (gated) | Low | `_nf_or_text` already the mitigation; acceptance-test on standard terminal |
| `border_title` property behaves differently across Textual 8.x point releases | Low | Medium | Use `self.border_title = value` (property), not CSS directly; property is stable API |

---

## What NOT to Change

- `_trim_tail_segments` + `_DROP_ORDER` logic — correct mechanism, keep
- ToolPanel binary collapse — already resolved
- Per-tool icon + hero summary pattern — effective, keep
- PulseMixin icon-pulse to settle transition
- Shimmer-on-streaming in HintBar and shimmer-once in ImageBar
- StatusBar width tiering (40/60/118 breakpoints)
- PickerOverlay ABC + OptionList navigation
- All keyboard binding contracts (Esc dismiss, q dismiss where applicable)
- `_format_elapsed_compact` function in `utils.py` — already correct; reuse, don't replace
- Diff word-diff rendering in `ToolBlock._render_body`
- SubAgentHeader tree gutter flip logic (`_set_gutter` on last-child insert) — correct; only widths change
