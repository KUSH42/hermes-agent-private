# Browse Mode Visual Markers — Spec

**Status:** APPROVED v3
**Priority:** P1
**Depends on:** browse-mode-nav-markers (implemented 2026-04-19)
**Goal:** Add persistent visual chrome so users can *see* where browse-mode anchors are (turn starts, code blocks, diff blocks) instead of only feeling them when jumping.

---

## 1. Problem

Anchor navigation works (`[`/`]`, `{`/`}`, `Alt+↑/↓`), but only the **currently focused** anchor is visible (`--browse-focused` border highlight in `hermes.tcss`). All other anchors are invisible. User has no way to:

- See how many code blocks are above/below the current viewport
- Distinguish a diff block from a regular tool block at a glance
- Spot turn boundaries while scrolling
- Know an anchor exists outside the viewport
- Tell which content type the next `[`/`]` jump will land on

Concrete failures:
- F1: User enters browse mode, hits `{`, gets jumped to a code block they didn't know was there. No preview.
- F2: Diff blocks (`--diff-header` class on existing `ToolHeader`) are visually identical to regular tool blocks until you read the label.
- F3: `UserMessagePanel` has no turn-boundary marker. Long responses make turn boundaries hard to spot.
- F4: Streaming code blocks (`_state == "STREAMING"`) are excluded from anchors — no cue when they become navigable.

---

## 2. Goals

1. **Persistent gutter pip** for every anchor (visible whenever `browse_mode = True`).
2. **Type-distinct glyph + color** per `BrowseAnchorType` (`TURN_START` / `CODE_BLOCK` / `TOOL_BLOCK` / `MEDIA` / `SUBAGENT_ROOT`) plus a sub-variant for diff blocks.
3. **Turn-boundary rule** rendered above each `UserMessagePanel` regardless of browse mode (always visible, subtle).
4. **Code-block badge** (top-right corner of `StreamingCodeBlock`) showing language + sequence number (e.g. `python · 2/5`) when browse mode active.
5. **Diff-block badge** distinguishing diff from regular tool blocks (e.g. `± diff` corner badge).
6. **Streaming → ready transition cue**: brief CSS class flash on a code block when it transitions out of `STREAMING` state and becomes anchorable.
7. **Minimap column** (optional, off by default) — rightmost 1-cell column showing pips for all anchors mapped to scroll position. Toggle: `\` (backslash) while browse mode active.

---

## 3. Non-Goals

- No new anchor types. The five existing types (`TURN_START`, `CODE_BLOCK`, `TOOL_BLOCK`, `MEDIA`, `SUBAGENT_ROOT`) are sufficient. `SUBAGENT_ROOT` is a pre-existing type (added in `browse-mode-nav-markers`) used for `SubAgentPanel` depth-0 nodes — this spec adds its visual chrome.
- No change to `_jump_anchor` / `_focus_anchor` / `_rebuild_browse_anchors` logic.
- No change to *existing* keybindings (`[`/`]`, `{`/`}`, `Alt+↑/↓`, `m`/`M` MEDIA, Tab/Shift+Tab). `\` is a new binding, not a change to an existing one.
- No change to selection / clipboard / copy behavior.
- Minimap is opt-in, not always-on (perf + clutter).

---

## 4. Design

### 4.1 Anchor gutter pip

Each anchored widget gets a 1-char left gutter strip rendered via Textual `border-left` style. CSS pseudo-elements (`::before`) are NOT used (unsupported in Textual).

- Add CSS class `--anchor-pip-{type}` AND shared class `--has-pip` to the widget when `browse_mode` becomes True (set by `_apply_browse_pips`, called from `watch_browse_mode` and `_rebuild_browse_anchors`).
- Class drives `border-left: outer <color>` + `padding-left: 1`. The 1-cell border IS the pip.
- **Clear uses `app.query(".--has-pip")` to find all pip'd widgets**, then removes ALL pip-related classes (both the shared class and all type-specific classes — the CSS border-left rule is on the type-specific class, not `--has-pip`). See §8 step 2.

Color/glyph mapping (defined as TCSS variables in `hermes.tcss`):

| Type | Class | Border color (var) | Status-bar glyph |
|---|---|---|---|
| `TURN_START` | `--anchor-pip-turn` | `$browse-turn` (warn-ish, yellow-orange) | `❯` (GLYPH_CHEVRON, 1-cell) |
| `CODE_BLOCK` | `--anchor-pip-code` | `$browse-code` (success, green) | `‹` (narrow; wide dict uses `‹›`) |
| `TOOL_BLOCK` | `--anchor-pip-tool` | `$browse-tool` (accent, blue) | `▣` |
| `TOOL_BLOCK + diff` | `--anchor-pip-diff` | `$browse-diff` (magenta) | `±` |
| `MEDIA` | `--anchor-pip-media` | `$browse-media` (cyan) | `▶` (U+25B6, single-width) |
| `SUBAGENT_ROOT` | `--anchor-pip-subagent` | `$browse-subagent` (purple/violet) | `◆` (U+25C6, single-width) |

Note: Glyphs in the table are **narrow/single-width variants** from `_BROWSE_TYPE_GLYPH_NARROW` in `browse_types.py` — the wide emoji equivalents (`🤖` for SUBAGENT_ROOT, `🖼` for MEDIA) are 2-cell-wide and break status bar layout. Fallback `[M]` for MEDIA when `HERMES_NO_UNICODE` env is set (existing convention); `◆` for SUBAGENT has no env-based fallback (it IS the narrow fallback, in basic Unicode coverage). The `update_browse_status` function must use `_BROWSE_TYPE_GLYPH_NARROW` (not `_BROWSE_TYPE_GLYPH_WIDE`) when building the hint string. Minimap `render_line` also uses narrow glyphs (column is 1-cell wide).

Glyphs go in the **status bar hint** (`_browse_hint` reactive), not in the gutter (gutter is color-coded only — Textual border can't render glyphs).

### 4.2 Turn-boundary rule

Always-visible (not gated on browse mode):
- `UserMessagePanel` gets `border-top: hkey $accent 60%` (one horizontal line above each user message; `$accent` at 60% opacity reads as subtle).
- Subtle by default; promotes to `$browse-turn` color when `browse_mode = True`.

Implementation:
```tcss
/* hermes.tcss — always-on subtle boundary */
UserMessagePanel {
    border-top: hkey $accent 60%;
}
/* browse-mode promotion via --browse-active class on HermesApp */
HermesApp.--browse-active UserMessagePanel {
    border-top: hkey $browse-turn;
}
/* config: turn_boundary_always=False — suppress both rules */
HermesApp.--no-turn-boundary UserMessagePanel {
    border-top: none;
}
HermesApp.--no-turn-boundary.--browse-active UserMessagePanel {
    border-top: none;
}
```

`HermesApp.--browse-active` class is added/removed by `watch_browse_mode` (True → add, False → remove). `:has-ancestor()` is NOT a valid Textual pseudo-class — do not use.

When `_turn_boundary_always = False` (config off), `__init__` (after config read) adds `--no-turn-boundary` class to HermesApp once at startup — NOT in `watch_browse_mode`. This overrides both rules to `border-top: none` for the entire session.

### 4.3 Code-block + diff-block corner badges

When `browse_mode = True`, each anchored `StreamingCodeBlock` and each `ToolHeader` with `--diff-header` displays a badge text.

**`StreamingCodeBlock` badge implementation:**
- `StreamingCodeBlock` gets `_browse_badge: reactive[str] = reactive("")`.
- `watch__browse_badge(self, badge: str)` sets `self.border_title = badge` when non-empty, clears it when empty.
- **Important:** `border_title` only renders in a widget's top border strip when the widget has a non-`none` top border. `StreamingCodeBlock` has no default border in TCSS (only `background: $app-bg`). The `--anchor-pip-code` class adds `border-left: outer`, not a full border with a top strip. Therefore, the badge CSS rule for `StreamingCodeBlock` must add `border-top: tall $browse-code 30%` alongside `border-left` when the pip class is active:
  ```tcss
  StreamingCodeBlock.--anchor-pip-code {
      border-left: outer $browse-code;
      border-top: tall $browse-code 25%;
  }
  ```
  This gives the badge a top strip to render in. CSS precedence: `--browse-focused` is defined **after** `--anchor-pip-code` in `hermes.tcss`, so when both classes are present (focused pip'd widget), `--browse-focused`'s `border: tall $success 40%` (full border) wins over `border-top: tall $browse-code 25%` — clean override, no visual conflict. The badge (`border_title`) renders in whichever top strip wins.

**`ToolHeader` badge implementation:**
- `ToolHeader` gets `_browse_badge: str = ""` (plain attr, not reactive — `ToolHeader.render()` already calls `refresh()` indirectly via its existing render path).
- `render()` appends right-aligned dim badge text when `_browse_badge` is non-empty.
- `--browse-badge` CSS class dims badge text (`color: $text 50%`).

**Sequence numbers:** filtered position within `_browse_anchors` by type (computed once per rebuild).

**Badge cleanup:** `_browse_badge_widgets: list[Widget]` tracked in `HermesApp`. `_clear_browse_pips` iterates this list and sets `widget._browse_badge = ""` per widget.

**Why not `dock: top` Static child:** A `Static` docked inside `StreamingCodeBlock` at `dock: top` fills the full parent width and adds vertical height (pushes code content down). No CSS equivalent of `position: absolute` in Textual. `border_title` (with a top border) is zero-height overhead.

### 4.4 Minimap column

Opt-in via `\` (backslash) key while browse mode active. **`M` and `m` are already taken for MEDIA anchor navigation — do not use `M` for minimap.**

State: `_browse_minimap: reactive[bool] = reactive(False)`.

**Mount location:** `BrowseMinimap` is mounted as a child of `OutputPanel` with `dock: right`, `width: 1`. In Textual, `dock: right` inside a scroll container pins the widget to the right edge of the viewport (not scrolled with content) — correct behavior for a minimap. Content reflows to `width - 1`.

**Rendering:** `BrowseMinimap.render_line(y)` maps each viewport row `y` (0..viewport_height-1) to a virtual content offset:
```python
content_y = int(y / viewport_height * virtual_height)
```
where `viewport_height = self.size.height`, `virtual_height = output_panel.virtual_size.height`. Scans `_browse_anchors` for any anchor whose widget's `virtual_region.y` falls within the mapped band. Draws the type glyph from §4.1 table, or space if no anchor. Row matching `_browse_cursor` renders in inverted style.

**Refresh:** invalidated on `_browse_anchors` change and on OutputPanel scroll. Debounced to 10 Hz via `_minimap_refresh_token` counter (increment on invalidate, check before repaint).

**Performance:** O(anchors × viewport_height) per repaint. 50 anchors × 40 rows = 2000 comparisons ≈ <0.5ms.

### 4.5 Streaming → ready flash

In `StreamingCodeBlock.complete()`, after `self._state = "COMPLETE"`:
```python
if getattr(self.app, "browse_mode", False) and getattr(self.app, "_browse_markers_enabled", True) and getattr(self.app, "_browse_streaming_flash", True):
    self.add_class("--browse-newly-anchored")
    self.set_timer(0.6, lambda: self.remove_class("--browse-newly-anchored"))
```

`StreamingCodeBlock` uses `add_class + set_timer` — same pattern as the existing `--copy-flash` on `StreamingCodeBlock` in `widgets.py`. `StreamingCodeBlock` does NOT use PulseMixin (`_pulse_class()` is not a PulseMixin method).

CSS:
```tcss
StreamingCodeBlock.--browse-newly-anchored {
    border: tall $browse-code 60%;
    background: $browse-code 15%;
}
```

---

## 5. Design Decisions

- **D1: Gutter via border-left, not custom widget.** Adding a sibling gutter widget per anchor requires restructuring OutputPanel mounting and breaks scroll-into-view. CSS border is free, repaints automatically.
- **D2: Glyphs in status bar, not gutter.** Textual `border` draws solid lines only, no glyphs. Glyph-in-render would require modifying every widget's `render()` and break selection.
- **D3: Turn boundary always visible.** Subtle line above `UserMessagePanel` improves readability outside browse mode too. Cost = one CSS rule, no logic.
- **D4: Badges via reactive attrs, not mounted DOM nodes.** `Static` with `dock: top` inside `StreamingCodeBlock` expands to full parent width and pushes content down — no absolute-positioning equivalent in Textual CSS. `border_title` (with a matching top border) is zero-height overhead.
- **D5: Minimap opt-in, `\` key.** Always-on minimap clutters narrow terminals. `\` chosen because `m`/`M` are taken by MEDIA navigation; `\` is unused in browse mode and easily memorable as "toggle view."
- **D6: Sequence numbers static per rebuild.** Anchors only change when content mounts/unmounts → rebuild already triggers.

Alternatives rejected:
- *Per-line gutter via overriding `OutputPanel.render_line`*: violates Strip composition. Rejected.
- *`M` for minimap*: conflicts with existing MEDIA browse keys in `on_key` Priority -2 block. Rejected.
- *`🖼` emoji for MEDIA glyph*: 2-cell-wide, breaks status bar layout. Replaced with `▶`.

---

## 6. Configuration

```yaml
# hermes_cli/config.py DEFAULT_CONFIG["display"]
display:
  browse_markers:
    enabled: true              # gutter pips + corner badges; turn-boundary rule independent
    reasoning: true            # apply pips/badges to code blocks inside ReasoningPanel (default on)
    turn_boundary_always: true # show subtle rule above UserMessagePanel even outside browse mode
    minimap_default: false     # \ toggles; this controls initial state
    minimap_viewport_rect: true # draw a tinted band in the minimap showing scroll viewport position
    streaming_flash: true      # CSS class flash on STREAMING -> ready transition
```

**Reasoning panel note:** `_rebuild_browse_anchors` uses `output.walk_children()` recursively, so `StreamingCodeBlock` instances inside `ReasoningPanel` are already included as `CODE_BLOCK` anchors. The `reasoning` flag gates whether `_apply_browse_pips` applies visual chrome (pips + badges) to those widgets. When `False`, anchors are still navigable — only the visual pip/badge is suppressed for reasoning content.

Detection in `_apply_browse_pips`: for each anchor widget, check `_is_in_reasoning(widget)` — walks `widget.ancestors_with_self` for `ReasoningPanel`; if found and `not self._browse_reasoning_markers`, skip pip/badge for that widget.

Wired through `cli.py` → `app._browse_markers_enabled`, `app._browse_reasoning_markers`, `app._browse_minimap_default`, `app._browse_minimap_viewport_rect`, `app._browse_streaming_flash`, `app._browse_turn_boundary_always`.

---

## 7. Files Changed

**New:**
- `hermes_cli/tui/browse_minimap.py` — `BrowseMinimap(Widget)` (~120 lines)
- `tests/tui/test_browse_markers.py` — gutter/badge/boundary tests (~250 lines)
- `tests/tui/test_browse_minimap.py` — minimap render tests (~150 lines)

**Modified:**
- `hermes_cli/tui/app.py` — `_apply_browse_pips`, `_clear_browse_pips`, `watch_browse_mode` extension, `action_toggle_minimap`, `\` key binding in `on_key` Priority -2 block
- `hermes_cli/tui/widgets.py` — `StreamingCodeBlock.complete()` streaming-flash; `StreamingCodeBlock` gets `_browse_badge: reactive[str] = reactive("")` + `watch__browse_badge` sets `self.border_title`
- `hermes_cli/tui/tool_blocks.py` — `ToolHeader` gets `_browse_badge: str = ""` plain attr; `render()` appends right-aligned dim badge text
- `hermes_cli/tui/hermes.tcss` — new `$browse-{turn,code,tool,diff,media,subagent}` vars, `--anchor-pip-*` classes including `--anchor-pip-subagent` (with `border-top` on `StreamingCodeBlock` variant), `--browse-badge` class, `--browse-newly-anchored` flash, `UserMessagePanel` boundary rules (all four TCSS rules from §4.2)
- `hermes_cli/tui/theme_manager.py` — register new `browse-*` component vars including `browse-subagent`
- `hermes_cli/config.py` — `DEFAULT_CONFIG["display"]["browse_markers"]` block
- `cli.py` — wire config to app attrs

---

## 8. Implementation Plan

0. **Config scaffolding** — add `display.browse_markers` block to `DEFAULT_CONFIG`; add `hermes_cli/tui/theme_manager.py` component vars; add TCSS var declarations (`$browse-turn` etc) and all four boundary rules (§4.2) to `hermes.tcss`.
1. **Turn-boundary rule (always-on)** — TCSS rules on `UserMessagePanel` (§4.2 all four). `__init__` adds `--no-turn-boundary` class when config off. Test: class present; toggle on browse mode; config-gated.
2. **Gutter pip class application** — `_apply_browse_pips()` first calls `_clear_browse_pips()`, then walks `_browse_anchors`, adds `--anchor-pip-{type}` + `--has-pip` per anchor. Called from `watch_browse_mode(True)` and at end of `_rebuild_browse_anchors` when browse active. `_clear_browse_pips()` queries `.--has-pip`, removes `--has-pip` **and all type-specific pip classes** (`--anchor-pip-turn`, `--anchor-pip-code`, `--anchor-pip-tool`, `--anchor-pip-diff`, `--anchor-pip-media`, `--anchor-pip-subagent`) from each widget.
3. **Diff variant routing + SUBAGENT_ROOT** — when classifying `ToolHeader`, check `--diff-header` class; apply `--anchor-pip-diff` instead of `--anchor-pip-tool`. When anchor type is `SUBAGENT_ROOT`, apply `--anchor-pip-subagent`. Unrecognized types: `continue` (skip pip, no error).
4. **Corner badges** — set `widget._browse_badge = f"{lang} · {n}/{total}"` (code blocks) or `"± diff"` (diff ToolHeaders). `watch__browse_badge` on `StreamingCodeBlock` sets `self.border_title`. `ToolHeader.render()` appends badge when non-empty. Track badged widgets in `_browse_badge_widgets` for cleanup.
5. **Streaming flash** — in `StreamingCodeBlock.complete()`, after `_state = "COMPLETE"`: `add_class("--browse-newly-anchored") + set_timer(0.6, ...)` when browse + markers + streaming_flash enabled.
6. **Minimap widget** — `BrowseMinimap(Widget)` in `browse_minimap.py` with `render_line(y)` mapping anchor Y-coord to minimap row using `OutputPanel.virtual_size`.
7. **Minimap toggle** — bind `\` in browse mode Priority -2 `on_key`; flip `_browse_minimap`; mount/unmount widget on OutputPanel.
8. **Status-bar glyphs + minimap hint** — extend `update_browse_status` (no underscore — existing public method on `BrowseService`) to prepend type glyph from §4.1 table; append `\\ map` hint text when `_browse_markers_enabled`.
9. **Config wiring** — `cli.py` reads `display.browse_markers.*`, sets `app._browse_markers_enabled`, `app._browse_minimap_default`, `app._browse_minimap_viewport_rect`, `app._browse_streaming_flash`, `app._browse_turn_boundary_always`.
10. **Integration check** — run `test_browse_nav_markers.py` (existing 24 tests) to confirm no regression.

---

## 9. State Changes

| Field | Where | Read | Write |
|---|---|---|---|
| `_browse_badge_widgets: list[Widget]` | `HermesApp` | `_clear_browse_pips` (iterates to clear `._browse_badge = ""`) | `_apply_browse_pips` (tracks badged widgets) |
| `_browse_minimap: reactive[bool]` | `HermesApp` | `BrowseMinimap` mount logic | `action_toggle_minimap` |
| `_browse_markers_enabled: bool` | `HermesApp` | `_apply_browse_pips`, streaming-flash, minimap toggle | `cli.py` init |
| `_browse_reasoning_markers: bool` | `HermesApp` | `_apply_browse_pips` (skips pip/badge for ReasoningPanel children when False) | `cli.py` init |
| `_browse_minimap_default: bool` | `HermesApp` | `watch_browse_mode(True)` (auto-enables if True) | `cli.py` init |
| `_browse_minimap_viewport_rect: bool` | `HermesApp` | `BrowseMinimap.render_line` (draws tinted scroll-viewport band when True) | `HermesApp.__init__` (default `True`); overridden by `cli.py` |
| `_browse_streaming_flash: bool` | `HermesApp` | `StreamingCodeBlock.complete()` | `cli.py` init |
| `_browse_turn_boundary_always: bool` | `HermesApp` | `__init__`: if False, adds `--no-turn-boundary` class; TCSS overrides to `border-top: none` | `cli.py` init |

All `_browse_*` bool/list fields above are declared in `HermesApp.__init__` with default values (so no `AttributeError` if `cli.py` wiring runs late). `_browse_minimap_viewport_rect` default is `True` (tinted viewport band on by default). `cli.py` overwrites with config values on app construction.

No changes to `_browse_anchors`, `_browse_cursor`, `browse_index`, `_browse_hint`.

---

## 10. Capabilities Required

None. All chrome is rendered via Textual primitives. No terminal capability gates.

---

## 11. Cost Impact

- **Per browse-mode enter**: walk `_browse_anchors` (already O(N)), apply N CSS classes, set M badge attrs. ~2ms for 50 anchors. Badge application is capped at 200 widgets; beyond that, pips are applied but badges are skipped (no user-visible warning — by design, pip density > 200 is already a signal of a very long conversation).
- **Per browse-mode exit**: remove classes + clear badge attrs. Symmetric cost.
- **Per minimap refresh**: O(anchors) draw, debounced to 10 Hz. ~0.5ms for 50 anchors.
- **Always-on turn-boundary rule**: zero runtime cost (pure CSS).
- No token overhead. No network.

---

## 12. Error Conditions

| Condition | Handling |
|---|---|
| Anchor widget unmounts between rebuild and `_apply_browse_pips` | `try/except NoMatches` per widget; skip silently |
| Widget unmounted before badge attr cleared | `try/except` around `widget._browse_badge = ""`; entry removed silently from `_browse_badge_widgets` |
| Minimap `render_line` called before first `_rebuild_browse_anchors` | Return blank `Strip` |
| TCSS var missing (skin without `$browse-*`) | Falls back to `$accent` via TCSS `:root` default in `hermes.tcss` |
| `\` pressed outside browse mode | Binding only registered inside the browse-mode Priority -2 `on_key` block; no-op otherwise |
| `browse_markers.enabled = False` | All §4.1/§4.3/§4.5 chrome skipped; navigation still works |
| `HERMES_NO_UNICODE` set | MEDIA glyph falls back to `[M]`; `±` diff badge falls back to `[diff]`; `◆` SUBAGENT glyph has no fallback needed (basic Unicode coverage) |

---

## 13. Determinism Impact

None. Visual chrome only; doesn't affect agent loop or output.

---

## 14. Backward Compatibility

- `browse_markers.enabled = False` reverts to current behavior (only `--browse-focused` on focused anchor).
- `turn_boundary_always = False` removes the new line above UserMessagePanel.
- No data migration. No saved-state changes.

---

## 15. Test Plan

| Step | Test file | Tests | Focus |
|---|---|---|---|
| 1 (boundary) | `test_browse_markers.py` | 3 | UserMessagePanel border-top class present; toggle on browse mode; respects config |
| 2 (gutter) | `test_browse_markers.py` | 7 | One pip per anchor; correct class per type (including `--anchor-pip-subagent` for SUBAGENT_ROOT); cleared on exit (both `--has-pip` AND all type classes); survives anchor rebuild; diff routes to `--anchor-pip-diff`; respects `enabled=False` |
| 3 (badges) | `test_browse_markers.py` | 5 | Badge set per code/diff anchor; sequence number correct; cleanup on browse exit; updates after mid-turn rebuild; not set for tool/turn/media |
| 4 (streaming flash) | `test_browse_markers.py` | 3 | Flash fires on STREAMING→ready when browse active; no flash outside browse mode; respects `streaming_flash=False` |
| 5 (minimap) | `test_browse_minimap.py` | 8 | Mount on `\`; unmount on `\` again; renders correct glyphs; current cursor inverted; respects `minimap_default=True`; debounce works; handles 0 anchors; survives scroll |
| 6 (status bar) | `test_browse_markers.py` | 2 | Glyph prefix added to `_browse_hint`; `\\ map` hint present when markers enabled |
| 7 (config) | `test_browse_markers.py` | 4 | `enabled=False`, `turn_boundary_always=False`, `streaming_flash=False`, `reasoning=False` toggles isolate correctly |

**Total: 32 tests.**

Integration check: `test_browse_nav_markers.py` (24 tests) must pass — assert no regression in jump/focus paths.

---

## 16. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Pip CSS class accumulation across rebuilds | Med | Med | `_apply_browse_pips` always calls `_clear_browse_pips` first; clears both `--has-pip` AND all type-specific classes including `--anchor-pip-subagent` |
| `border-top` on `StreamingCodeBlock.--anchor-pip-code` clashes with `--browse-focused` | Low | Low | `--browse-focused` uses `border: tall $success 40%` (full border, overrides); the `border-top` from pip class is overridden cleanly |
| Minimap miscalc on rapid resize | Med | Low | Recompute on `on_resize`; 10 Hz debounce prevents thrash |
| `border-top: hkey` on `UserMessagePanel` shifts scroll-into-view tests | Med | Med | Use `border-top: hkey` (1-row) consistently; update affected tests |
| `--browse-newly-anchored` + `--copy-flash` coexist on same widget | Low | Low | Distinct class names; both can coexist |
| Skins without `$browse-*` vars render invisible borders | Med | Med | TCSS `:root` fallbacks to `$accent`; ThemeManager component vars are override-only |
| Performance with 500+ anchors | Low | Med | Cap badge attr sets at 200; beyond that gutter pip only, badge skipped |

---

## 17. Interaction with Other Specs

**Depends on:**
- `browse-mode-nav-markers` (implemented 2026-04-19) — provides `_browse_anchors`, `_jump_anchor`, `BrowseAnchorType`, `--diff-header` class on diff ToolHeaders. `m`/`M` already bound to MEDIA anchor navigation — do not reassign.

**Touches but does not depend on:**
- `hermes_cli/tui/theme_manager.py` — registers new component vars.
- `update_browse_status` (no underscore) / status bar — extends hint text with glyph + `\\ map`.
- `StreamingCodeBlock` — adds `_browse_badge` reactive + streaming-flash in `complete()`.

**Future specs that should respect this:**
- Any new anchor type must define matching `$browse-*` color + single-width glyph.
- SourcesBar / footnote section should not double-decorate when browse + sourcebar both visible.

---

## Notes

- Existing `--browse-focused` (current-anchor highlight) remains unchanged — it's the *active selection* indicator, layered on top of the persistent pip.
- Diff badge label uses `±` (U+00B1) — present in default unicode coverage. Fallback `[diff]` if `HERMES_NO_UNICODE` set.
- All new TCSS vars MUST be declared explicitly in `hermes.tcss` (per `reference_tcss_variable_gotcha.md`).
- `watch__browse_badge` (double underscore) is the correct Textual watcher name for a reactive named `_browse_badge` (Textual maps `_attr_name` → `watch__attr_name`).
