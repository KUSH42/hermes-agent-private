# TUI Visual Redesign Spec

**Date:** 2026-04-22
**Branch base:** `main` (new branch `feat/tui-visual-redesign` off main)
**Status:** IMPLEMENTED

## Goal

Tighten visible composition of the TUI top-to-bottom. No new features, no layout engine rewrite. Fix concrete visual issues visible at boot + first turn.

Screenshots this spec derives from:
- `/home/xush/Screenshot from 2026-04-22 05-16-26.png` (idle, HintBar visible)
- `/home/xush/Screenshot from 2026-04-22 05-16-56.png` (thinking active)

## Observed Issues

### P0 — structural / visual bugs

**V1. Splash panel wastes horizontal space.**
Currently renders as a bordered box pinned top-left, ~30 cols wide, while the terminal is 180+ cols. Right ~75% is empty. Asymmetric and obviously broken at wide widths. The fixed width is caused by `build_welcome_banner()` in `banner.py` creating a `Table.grid` whose left column is pinned to `width=_hero_width` (~30 cols from the caduceus art) and the right column is `justify="left"` with no explicit width — Rich doesn't auto-expand it. The outer Panel therefore wraps tight around content width instead of spanning the full terminal.

**V2. Stacked nameplate and thinking widget when thinking.**
The layout from top-to-bottom when ThinkingWidget is active:
1. `ThinkingWidget` (inside OutputPanel) — shows `Thinking…` animation
2. `AssistantNameplate` (always-mounted, 1-row widget between OutputPanel and HintBar) — shows `● thinking` in active state

Both rows communicate "active/thinking" and create visual redundancy. `AssistantNameplate` was designed as a persistent nameplate below the output area; during active thinking it duplicates the signal from ThinkingWidget just above it.

**V3. "Welcome to Hermes Agent!" orphaned.**
The orphaned text is rendered inside the `StartupBannerWidget` as the final Rich text frame after the TTE animation completes. It is positioned as a standalone line between the splash block and the first user turn with no container, no gutter alignment, and no association to the splash Panel above it.

**V4. Turn gutter inconsistent.**
User turn marker `❯` is mounted in `#input-row` as `#input-chevron` (width: 2, col 0). Assistant reasoning/body block has a left indent via `MessagePanel` padding and `border-left`. Visually off-axis.

**Decision: use 2-col gutter for both user and assistant.** Rationale: browse pips (gutter markers) already live at col 0; a 2-col indent reserves col 0 for the pip without overlap.

### P1 — polish

**V5. HintBar separator density.**
`F1 help  ·  ^F search  ·  / cmd  ·  @ path` uses `_SEP = "  [dim]·[/dim]  "` (2 spaces each side) in `hermes_cli/tui/widgets/status_bar.py:39`. Reads as four separate floats rather than one bar.

**V6. Attribution meta faintness.**
`… tok/s · 11s · 05:16` meta text in StatusBar and ToolHeaderBar uses `$text-muted` (the dimmest text token). Barely legible against dark background — below accessibility floor.

**V7. Input affordance missing.**
Input row is `❯` + placeholder `Type a message  @file  /  commands`. No border, no focus indicator, no left accent — looks inert. Note: existing `hermes.tcss` intentionally sets `HermesInput { border: none; }` — V7 deliberately reverses this for UX reasons.

**V8. Palette monotone.**
Accent orange used for: brand, splash border, user turn `❯`, HintBar keycaps, warning banner, turn header, `running` pill. Everything interactive and everything passive share the same hue. No hierarchy.

### P2 — larger

**V9. Splash layout redesign.**
Even stretched full-width, current splash is a vertical list of category → comma-separated skills. Cramped, hard to scan. Replace with a two-column grid: brand/ASCII on left, status table on right (skill count, tool count, update flag, session ID, CWD). **Deferred to Phase 3 — separate spec.**

## Proposed Fixes

### V1 — Full-width splash

Target: `hermes_cli/banner.py` — `build_welcome_banner()`, line ~687.

- Add `expand=True` to the `Panel(layout_table, ...)` constructor so Rich stretches it to console width. Do **not** remove `width=_hero_width` from the left `Table.grid` column — that pins the caduceus art width and should be preserved.
- Keep left column content left-aligned; right column remains `justify="left"`.
- The `StartupBannerWidget` in `hermes_cli/tui/widgets/__init__.py` requires no change — it inherits terminal width from Textual's layout.

No TCSS change needed; the width bug is in the Rich content, not the Textual widget.

### V2 — Hide AssistantNameplate while ThinkingWidget is active

Target: `hermes_cli/tui/app.py` (toggle CSS class) + `hermes_cli/tui/hermes.tcss` (hide rule).

- Add TCSS rule: `HermesApp.thinking-active AssistantNameplate { display: none; }` — app-level classes follow the `density-compact` naming convention (single-hyphen, no double-dash prefix).
- In `thinking.py`: after `activate()` mounts `_AnimSurface` and `_LabelLine` children, call `self.app.add_class("thinking-active")`. `activate()` is called from `_consume_output` (async coroutine worker on the Textual event loop — see `_app_io.py:33`) so `app.add_class()` is safe to call directly with no `call_from_thread` wrapper.
- In `thinking.py`: in `_do_hide()` (the two-phase deactivate's second phase), call `self.app.remove_class("thinking-active")`.
- Edge case — ThinkingWidget mounted but never activated: class is never added → AssistantNameplate remains visible. Correct.
- Edge case — ThinkingWidget deactivated before completing animation: `_do_hide()` still fires (timer or immediate), removing the class. Correct.
- Edge case — ThinkingWidget not mounted at all (thinking mode OFF): AssistantNameplate always visible. Correct.
- Edge case — multiple rapid activate/deactivate calls: `add_class`/`remove_class` are idempotent in Textual, so no double-add risk.

### V3 — Remove orphaned welcome line

Target: `hermes_cli/cli.py` — around line 9330.

**Decision: delete (option B).** The splash Panel already contains `/help for commands`. The standalone "Welcome to Hermes Agent!" line is redundant.

Implementation: remove the two welcome-text blocks:
- `cli.py:3933–3944` — try/except setup + `self.console.print(...)` call (TUI startup path)
- `cli.py:9322–9330` — try/except setup + `self.console.print(...)` call (legacy REPL path)

Do not remove the skin `welcome` branding field itself — it may be used in other contexts.

### V4 — Unified 2-col turn gutter

Target: `hermes_cli/tui/hermes.tcss` + `hermes_cli/tui/widgets/message_panel.py`.

- User turn: `UserMessagePanel` currently uses `padding: 0 1` (1 col left). Adjust to `padding: 0 2` (2 col left) so the `❯` prefix aligns with the assistant body indent.
- `#input-chevron` (in `#input-row`): `width: 2` already positions it at col 0–1; input textarea starts at col 2. No change needed to input layout.
- Verify: assistant body text starts at col 2 (left indent from `MessagePanel` padding). If not, align to match.

### V5 — HintBar separator density

Target: `hermes_cli/tui/widgets/status_bar.py:39`.

Change:
```python
_SEP = "  [dim]·[/dim]  "
```
to:
```python
_SEP = " [dim]·[/dim] "
```

One space each side (was two). No other changes.

### V6 — Meta contrast bump

The "attribution meta" (`… tok/s · 11s · 05:16`) is rendered in `StreamingBodyRenderer._render_normal()` in `hermes_cli/tui/widgets/renderers.py`.

Exact callsites to fix:
- `renderers.py:715` — `t.append(f" {metrics_text}", style="dim")` → change `style` to use foreground color
- `renderers.py:717` — `t.append(f" · {ts_text}", style="dim")` → same change

Fix — two-part change to `_render_normal()` in `renderers.py`:

**Part 1** — make `v` safe before the existing try block (~line 659):
```python
v = {}  # initialize before try so it's always defined
try:
    v = self.app.get_css_variables()
    # ... rest of try block unchanged
except Exception:
    # ... except block unchanged
```

**Part 2** — read meta color after the try/except block, then use it at lines 715 and 717:
```python
meta_color = v.get("foreground", "#aaaaaa")
# ... (existing code unchanged up to line 714)
if metrics_text:
    t.append(f" {metrics_text}", style=meta_color)   # was: style="dim"
if ts_text:
    t.append(f" · {ts_text}", style=meta_color)      # was: style="dim"
```

`foreground` is a Textual built-in CSS variable (no declaration needed in hermes.tcss). Fallback `"#aaaaaa"` is lighter than the current `dim` rendering.

No TCSS changes needed for V6. This is a Python-only change.

### V7 — Input focus affordance

Target: `hermes_cli/tui/hermes.tcss`.

This reverses the existing intentional `border: none` on `HermesInput` for UX reasons.

- `HermesInput:focus { border: tall $primary 30%; }` — dim primary-colored border on focus (1-row tall-border style).
- No left accent stripe in Phase 1 (complexity vs. payoff). Deferred to Phase 2 if needed.
- No change to placeholder text.

### V8 — Second accent color

Target: `hermes_cli/tui/theme_manager.py` (`COMPONENT_VAR_DEFAULTS`) + `hermes_cli/tui/hermes.tcss` (declare variable) + `skins/*.yaml` (add token to each skin).

- Introduce `accent-interactive` token with default `#00bcd4` (cyan/teal — matches existing `tool-vision-accent` hex, visually distinct from orange brand).
- Fallback **must** be in Python, not CSS. In `COMPONENT_VAR_DEFAULTS` (or skin loader), set `"accent-interactive": "#00bcd4"` so all existing skins without the key get the default automatically. Do **not** rely on CSS `var()` fallback syntax — Textual's TCSS parser does not support it.
- Declare `$accent-interactive: #00bcd4;` in `hermes.tcss` alongside existing variable declarations so TCSS references to `$accent-interactive` parse without error.
- Remap: HintBar keycap `bold {k}` color → `$accent-interactive`; `❯` prompt color → `$accent-interactive`; input caret → `$accent-interactive`.
- Keep orange (`$primary` / brand accent) for: `Hermes` name, splash, turn header, warnings.
- Each `skins/*.yaml` gets `accent-interactive: "#00bcd4"` (or skin-appropriate color) added **under the `component_vars:` key** — same hyphenated format as other component vars. Four skins: `catppuccin.yaml`, `matrix.yaml`, `solarized-dark.yaml`, `tokyo-night.yaml`.

### V9 — Splash redesign (deferred)

Out of scope for this spec. File separate spec after V1–V8 land.

## Implementation Plan

### Phase 1 — all visual / structural fixes (one PR)

Order within PR matters for review clarity:

1. V5 (1 line) → `status_bar.py:39`
2. V3 (delete welcome line) → `banner.py`
3. V1 (Rich table expand) → `banner.py`
4. V4 (gutter CSS) → `hermes.tcss` + `message_panel.py`
5. V6 (contrast bump) → inline color swap at callsites
6. V2 (nameplate suppress) → `thinking.py` activate/deactivate + `hermes.tcss` hide rule

### Phase 2 — new features (one PR, after Phase 1 merged)

1. V7 (input focus border) → `hermes.tcss`
2. V8 (second accent color) → `theme_manager.py` + `hermes.tcss` + `skins/*.yaml`

### Phase 3 — Splash redesign (deferred)

Separate spec.

## Files Likely Touched

**Phase 1:**
- `hermes_cli/banner.py` — Rich Panel `expand=True` (V1)
- `hermes_cli/cli.py` — welcome line removal (V3)
- `hermes_cli/tui/widgets/status_bar.py` — `_SEP` constant (V5)
- `hermes_cli/tui/hermes.tcss` — gutter padding (V4), nameplate hide rule (V2)
- `hermes_cli/tui/widgets/renderers.py` — meta text contrast (V6, lines 715, 717)
- `hermes_cli/tui/widgets/message_panel.py` — `UserMessagePanel` padding (V4)
- `hermes_cli/tui/widgets/thinking.py` — add/remove `thinking-active` class (V2)

**Phase 2:**
- `hermes_cli/tui/hermes.tcss` — focus border (V7), `$accent-interactive` declaration (V8)
- `hermes_cli/tui/theme_manager.py` — `COMPONENT_VAR_DEFAULTS` entry (V8)
- `skins/catppuccin.yaml`, `skins/matrix.yaml`, `skins/solarized-dark.yaml`, `skins/tokyo-night.yaml` — `accent-interactive` key under `component_vars:` (V8)

## Tests

**Phase 1:**
- `tests/tui/test_banner.py` (new) — splash Panel has `expand=True`; no "Welcome to Hermes Agent" string in `cli.py` output path (V1, V3)
- `tests/tui/test_status_widgets.py` (existing) — add: `_SEP` constant equals `" [dim]·[/dim] "`; rendered hint width at "medium" size is ≤ previous (V5)
- `tests/tui/test_thinking_widget_v2.py` (existing) — add: after `activate()`, app has CSS class `thinking-active`; after deactivate completes, class removed (V2)
- `tests/tui/test_thinking_widget_v2.py` (existing) — add: `AssistantNameplate` is hidden when app has `thinking-active`; visible otherwise (V2)
- New test for V4 gutter: add to `tests/tui/test_banner.py` or inline in `test_thinking_widget_v2.py` — `UserMessagePanel` default left padding is `0 2`

**Phase 2:**
- `tests/tui/test_theme_manager.py` (existing) — add: `COMPONENT_VAR_DEFAULTS["accent-interactive"]` equals `"#00bcd4"`; skin without `accent-interactive` under `component_vars` falls back to default (V8)
- `tests/tui/test_hermes_input.py` (existing, if present) — `HermesInput:focus` CSS selector has a border rule (V7)

Target: ~9 new tests, no regressions in existing 1700+ TUI suite.

## Non-Goals

- New widgets
- New animations
- New skin variants beyond `accent-interactive` token
- Layout engine changes
- Any prose/markdown renderer work (user has open bug elsewhere)
- Splash redesign (V9 — separate spec)

## Open Questions

1. V1: should splash stretch edge-to-edge or cap at `max-width: 120` with center-align? Recommend edge-to-edge (matches OutputPanel width). Confirm with visual review during implementation.
2. V8: verify `#00bcd4` (cyan) is visually distinct from orange brand at 180-col terminal. If not, adjust hex before landing.
