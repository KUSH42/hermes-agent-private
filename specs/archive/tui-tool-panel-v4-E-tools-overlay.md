# Sub-spec E — `/tools` Timeline Overlay

**Status:** Draft 1 — 2026-04-19
**Parent:** `tui-tool-panel-v4-spec.md`
**Blocks phases:** P7 (`/tools` timeline overlay).
**Elaborates:** v4 §8 (all sub-sections), §0.16 (mockup), §16.17 (gantt scale), §16.18 (export path), §16.20 (`T` key).
**Consumes from A:** `current_turn_tool_calls()` (A §10) for snapshot data + export; `tool_call_id` → `panel_id` derivation for source-panel resolution (A §2).

---

## §0 v3 post-mortem — MANDATORY review criterion (quoted from v4 §13.5)

A sub-spec or PR that drifts toward any of these patterns must be **rejected, not patched**:

1. **ToolAccent left rail** — v4 bans rails; category color lives in icon + optional MCP chip only.
2. **TurnPhase state machine** — no global reactive sequencing tool lifecycle across the turn.
3. **ResultPill chrome** — single compact line only; no persistent large chrome widget.
4. **Mandatory Header/Body/Footer tree** — mount optional widgets lazily.
5. **Reparenting tool panels mid-turn** — only ToolGroup creation at group-moment; no mid-stream moves.
6. **Big-bang landing** — one behavior per phase, independent config flag.

**Reviewer heuristic:** reject any sub-spec that proposes a new persistent chrome widget, a turn-level reactive, a cross-panel coupling, or a reparenting path that isn't §16.9.

**E-specific additions:**
- No `ToolPanel` instances mounted inside the overlay — rows are rendered `rich.Text` snapshots.
- No live-updating reactive: snapshot is frozen at overlay-open; stale data is acceptable.
- No cross-panel coupling: Enter-to-jump uses DOM walk by `id`, not a stored widget reference.

---

## §1 Scope

Sub-spec E covers the full design of the `/tools` timeline overlay introduced in v4 §8. It does **not** cover:

- Event bus design (→ sub-spec A).
- Tool classification or icon registry (→ sub-spec B).
- Result parsing (→ sub-spec C).
- ToolGroup widget (→ sub-spec D).

**In scope:**
- `ToolsScreen` class: layout, keyboard map, CSS.
- Snapshot data contract: what is read, when, and from where.
- Row renderer: `rich.Text` composition, column layout, color/icon rules.
- Gantt bar computation (authoritative; elaborates §16.17).
- Filter UI: `/` text filter + category pills + errors-only pill.
- Export: `x` key, JSON schema, file path, status bar echo.
- Activation: `/tools` slash command + `T` browse-mode binding; reconciliation with existing browse key router.
- Dismiss integration: `_dismiss_all_info_overlays`, escape priority block.
- Handling of in-progress calls (`dur_ms=None`) at overlay-open.

**Out of scope (v4 §8.6):** cross-turn timeline, trace merging, persistent DB.

---

## §2 Screen class API

### §2.1 Screen vs overlay widget — justification

v4 §8.2 mandates a full-screen `Screen`, not an inline `Widget` overlay. Rationale:

1. **Keyboard capture:** A `Screen` owns the focus stack completely; no leakage to the main app's key handler. Info overlays (HelpOverlay, WorkspaceOverlay) are `Widget`s with `layer: overlay` CSS — they share focus with the app and require `inp.disabled=True` hacks to capture printable keys. The timeline has `/` (filter input), `↑↓` row navigation, and `x` (export) — all need unambiguous capture.
2. **Scroll isolation:** A `Screen` gets its own layout tree; the main `OutputPanel` scroll position is unaffected.
3. **Cleaner dismiss:** `app.pop_screen()` is atomic; no CSS class juggling.
4. **Precedent:** Textual 8.2.3 `push_screen()` / `pop_screen()` is stable. **Correction (opus review 2026-04-19):** `AnimConfigPanel` is a `Widget` overlay, **not** a `Screen` — there is no in-repo precedent yet for `push_screen` in hermes-agent. This sub-spec is the first. Implementor must validate focus/scroll restore behavior on a spike before P7 (see §9.5 open question #3).

The main app's `_dismiss_all_info_overlays` does not touch `ToolsScreen` — it is managed via `push_screen` / `pop_screen` and has no `--visible` CSS class.

### §2.2 Class signature

```python
# hermes_cli/tui/tools_overlay.py  (new module, P7)

class ToolsScreen(Screen):
    """Full-screen /tools timeline overlay.

    Lifecycle: push_screen(ToolsScreen(snapshot)) → user navigates → pop_screen().
    Snapshot is frozen at construction time; no live update.
    """

    BINDINGS = [
        Binding("escape", "dismiss_overlay", "Close", priority=True),
        Binding("slash", "open_filter", "Filter", show=False),
        Binding("x", "export_json", "Export", show=False),
        Binding("up", "cursor_up", show=False),
        Binding("down", "cursor_down", show=False),
        Binding("enter", "jump_to_panel", "Jump", show=False),
    ]
    # NOTE (opus review 2026-04-19): `slash`, `x`, `up`, `down`, `enter`
    # must NOT be `priority=True` — while `#filter-input` has focus, keystrokes
    # must insert into the Input, not fire overlay actions. Only `escape` is
    # priority (so first-press closes filter, per §8.4). Textual routes non-priority
    # bindings after focused-widget `on_key`; verify with focused Input test.

    def __init__(self, snapshot: list[dict]) -> None:
        super().__init__()
        self._snapshot: list[dict] = snapshot   # frozen at construction
        self._filtered: list[dict] = list(snapshot)
        self._cursor: int = 0
        self._filter_text: str = ""
        self._active_categories: set[str] = set()   # empty = all
        self._errors_only: bool = False
        self._turn_total_s: float = _compute_turn_total_s(snapshot)
        self._term_w: int = 80

    def compose(self) -> ComposeResult:
        yield Static(id="tools-header")
        yield ListView(id="tools-list")
        yield Horizontal(id="filter-row",
            Static(id="filter-pills"),
            Input(id="filter-input", placeholder="filter…"),
        )
        yield Static(id="tools-footer")

    async def on_mount(self) -> None:
        self._term_w = self.app.size.width
        self.query_one("#filter-input", Input).display = False
        self._stale_timer = self.set_interval(1.0, self._update_staleness_pip)
        await self._rebuild()

    def on_unmount(self) -> None:
        self._stale_timer.stop()
```

> **Author fix (2026-04-19 iter-2 E-I2-3):** `on_mount` changed to `async def`; `_rebuild` must be `async def` (uses `await listview.clear()`). `on_unmount` added for timer cancel. `RichLog` replaced with `ListView` (§3.2 decision). `set_interval` call moved here from §2.6a prose so both fixes are visible together.

### §2.3 Layout CSS

```css
ToolsScreen {
    layout: vertical;
    background: $surface;
}
ToolsScreen > #tools-header {
    height: 1;
    background: $primary 20%;
    padding: 0 1;
}
ToolsScreen > #tools-list {
    height: 1fr;
    scrollbar-size: 1 1;
}
ToolsScreen > #filter-row {
    height: 1;
    padding: 0 1;
    background: $surface-darken-1;
}
ToolsScreen > #filter-row > #filter-input {
    width: 1fr;
    border: none;
    background: transparent;
}
ToolsScreen > #tools-footer {
    height: 1;
    padding: 0 1;
    background: $primary 10%;
    color: $text-muted;
}
```

### §2.4 Width guard

On `on_mount` and `on_resize`: if `self.app.size.width < 60` → immediately pop_screen and `app._flash_hint("⚠  terminal too narrow for /tools overlay", 2.0)` (per v4 §16.17).

### §2.5 Snapshot acquisition

`ToolsScreen` is constructed by the activation path (§7) with a frozen snapshot list. Snapshot is obtained by calling `agent.current_turn_tool_calls()` (sub-spec A §10) at activation time, not inside the Screen. The activation site is responsible for the `None`-dur handling described in §2.6.

### §2.6 In-progress calls at overlay-open

Sub-spec A §14 OQ#4 specifies `dur_ms=None` for in-progress calls. `ToolsScreen` treats `None` as a special sentinel:

- Gantt bar: treated as `dur_ms=0`; renders a 1-cell dim bar with a braille spinner glyph appended: `━⠋`.
- Duration column: renders `⠋ …` (italic dim) instead of `(Nms)`.
- Row is visually distinguishable but not excluded from the list or filter.
- Category and error state are usable even for in-progress calls (`is_error=False` by default).

### §2.6a Staleness pip — RESOLVED (user decision 2026-04-19, SHIP)

Header renders a freshness pip in the top-right corner of the frame title bar, replacing
the fixed `"6 calls · 2.3s"` stat with `"6 calls · 2.3s  ● live"` initially, dimming to
`○ stale (press r to refresh)` after 5s. Timer-driven, Screen-local, no event-bus
subscription (complies with §0 no-live-reactive rule).

**States:**

| Elapsed since snapshot | Pip glyph | Color | Trailing hint |
|---|---|---|---|
| 0–5 s   | `●` | `$success` | (none) |
| 5–30 s  | `○` | `$text-muted dim` | `"  press r to refresh"` |
| >30 s   | `○` | `$warning dim` | `"  stale — press r"` |

**`r` binding:** re-calls `agent.current_turn_tool_calls()` and rebuilds the ListView
in-place. Adds binding `Binding("r", "refresh", "Refresh snapshot")` and method
`action_refresh(self)`. Re-fetch is synchronous (A §10 accessor is memory-only), so
refresh is one frame. Preserves cursor position by `tool_call_id` match; if the
previously-cursored call is no longer in the list (retry, undo), cursor snaps to first
row. Tested in T12b (`test_refresh_preserves_cursor`) and T12c (`test_refresh_snap_on_missing`).

**Review (sonnet iter-1) — Issue #5 (OPEN-QUESTION):** A §10 labels the accessor
"memory-only" but does not address thread safety during a live turn (the orchestrator
may `list.append()` from a worker thread while `action_refresh` iterates the list on the
Textual event loop). Python's GIL makes individual `append` and `list[:]` ops atomic,
but iterating a list while it is being appended can yield a snapshot that includes
half-appended entries, or raises `RuntimeError: list changed size during iteration`.
Recommended fix at P7: orchestrator returns `list(self._tool_calls)` (a shallow copy
inside a lock), not the live list. This is an A §10 concern; flagged here so E §2.6a
implementors request the guarantee explicitly from A before P7.

**Timer — implementation contract:**

```python
def on_mount(self) -> None:
    ...
    self._stale_timer = self.set_interval(1.0, self._update_staleness_pip)

def on_unmount(self) -> None:
    self._stale_timer.stop()
```

`self._stale_timer` must be stored as an instance attribute. In Textual 8.x, `set_interval` returns a `Timer` handle; without a stored reference `on_unmount` cannot cancel it, and `_update_staleness_pip` fires after Screen dismount causing `NoMatches` on DOM queries. 1 Hz is enough granularity for the two edges at 5s and 30s.

> **Author fix (2026-04-19 iter-2 E-I2-2):** Added `self._stale_timer` attribute + `on_unmount` cancel. The prior spec text said only "stopped in `on_unmount`" without naming the handle — implementors had no method to stop it.

**Rationale:** freezing is the right choice for consistency (no jitter mid-reading), but
users need a cue when the view is outdated. Pip + hint row do this at near-zero cost and
keep the overlay fully passive (no subscription).

---

## §3 Row rendering

### §3.1 Mockup (verbatim from v4 §0.16)

```
 ┌─ Tools in this turn ────────────────────────────────── 6 calls · 2.3s ─┐
 │                                                                        │
 │  0.0s ┊ 󰈙 read_file  src/app.py                 ━━             (12ms)  │
 │  0.1s ┊ ? grep "TODO"                           ━━━━━          (42ms)  │
 │  0.2s ┊ 󰈙 read_file  src/widgets.py             ━━             (18ms)  │
 │  0.3s ┊ ✎ write_file  src/app.py                ━━━━━━━━      (480ms)  │
 │  0.8s ┊ $ pytest tests/                         ━━━━━━━━━━━  (1100ms)  │
 │  1.9s ┊ ✓ think                                 ━━             (80ms)  │
 │                                                                        │
 │  Filter: [all] [errors] [file] [shell] [search] [web] [mcp]            │
 │  [Enter] focus  [Esc] close  [/] search  [x] export                    │
 └────────────────────────────────────────────────────────────────────────┘
```

### §3.2 Renderer function signature

```python
def render_tool_row(
    entry: dict,
    cursor: bool,
    turn_total_s: float,
    term_w: int,
) -> Text:
    """Compose one Rich Text timeline row for entry.

    Args:
        entry:        dict from current_turn_tool_calls() (A §10 schema).
        cursor:       True if this row is the current cursor position.
        turn_total_s: denominator for gantt bar width (§4).
        term_w:       terminal width in cells (for layout budget).
    Returns:
        Rich Text, single line, no trailing newline.
    """
```

This is a pure function (no DOM access, no side effects). Called by `_rebuild()` inside `ToolsScreen`.

**Container choice — RESOLVED (user decision 2026-04-19): `ListView` + `ListItem(Static)`.**

Not `RichLog`. Rationale:
- Row-level focus, click-to-select, arrow-nav, and visible cursor highlight come free from
  Textual's built-in `ListView` behavior. No manual `_rebuild()` full-clear on every
  cursor move; `ListView.index` reactively drives the highlight.
- Matches the precedent already in the repo (`HistorySearchOverlay` uses `ListView`).
- The rendered `Text` from `render_tool_row(...)` becomes the child `Static`'s renderable
  — `Static(text)` inside `ListItem`. v4 §13.5 non-goal preserved: overlay still does
  not mount `ToolPanel` instances; `Static(Text)` is the lightest possible widget.
- `Enter` on a selected `ListItem` emits `ListView.Selected` — the overlay maps that to
  the source-panel jump (§8.2). No manual y-to-index math.
- Snapshot tests (§9.1) use Pilot's `listview.index` rather than RichLog text-lines —
  test shape changes but count stays the same (6 tests → 6 tests).

**Rebuild path:** `async def ToolsScreen._rebuild()` clears the `ListView` (`await listview.clear()`) then appends `ListItem(Static(render_tool_row(entry, ...)))` per entry. Every call site must `await self._rebuild()`:
- `on_mount` (async) — `await self._rebuild()`
- `_apply_filter` (async) — `await self._rebuild()`
- `on_resize` width-guard handler (async) — `await self._rebuild()`

Triggered only on: (1) initial mount, (2) filter change, (3) width-guard resize crossing the minimum threshold. Not triggered per-cursor — `ListView.index` handles that natively.

> **Author fix (2026-04-19 iter-2 E-I2-3):** `_rebuild` is `async def`. All call sites use `await`. A bare `self._rebuild()` creates and silently discards a coroutine; the ListView would never populate.

### §3.3 Column layout — Draft 2 (RESOLVED flex budget, 2026-04-19)

Row template (literal, L→R): `" {ts_col} ┊ {icon} {label}  {gantt}  {dur_col} "`.

**Fixed-width columns (cells):**

| Column | Width | Literal | Notes |
|---|---|---|---|
| outer pad L | 1 | `" "` | frame-internal padding |
| ts_col | 5 | `"N.Ns "` | e.g. `"0.3s "`; always 5 wide (right-aligned to `.Ns`) |
| gutter | 3 | `"┊ "` + 1 leading space | literal gutter + space |
| icon | 3 | glyph + 2 trailing spaces | category or MCP icon |
| gap-1 | 2 | `"  "` | label→gantt separator |
| gap-2 | 2 | `"  "` | gantt→dur separator |
| dur_col | 9 | `"(NNNNms) "` right-padded; in-progress renders `" ⠋ …     "` | 8-char payload + 1 trailing space |
| outer pad R | 1 | `" "` | |

Fixed total: `1+5+3+3+2+2+9+1 = 26` cells.

**Flex budget (remaining cells):**

```
flex = term_w - 26
label_w, gantt_w = _split_flex(flex)
```

`_split_flex(flex) -> (label_w, gantt_w)`:

| `flex` range | `label_w` | `gantt_w` (pre-clamp) | Notes |
|---|---|---|---|
| `flex ≥ 80`  | 40                         | `flex - 40`                | cap label at 40; gantt keeps the rest |
| `50 ≤ flex < 80`  | `max(20, flex // 2)`   | `flex - label_w`           | even 50/50 split; label floor 20 |
| `30 ≤ flex < 50`  | `max(16, flex - 20)`   | 20 (pre-clamp target)      | label shrinks; gantt target 20 |
| `flex < 30`  | `max(10, flex - 16)`        | 16 (pre-clamp target)      | label floor 10; gantt target 16 |
| `flex < 26`  | overlay renders width-guard fallback (§2.4); row not emitted | | |

**Mandatory post-bracket clamp (always applied, not optional):**
```python
gantt_w = min(gantt_w, flex - label_w)
```
This clamp is **not an edge-case footnote** — it is part of every bracket's definition. At `flex=34` (term_w=60): bracket `30 ≤ flex < 50` gives `label_w = max(16, 34-20) = 16`, pre-clamp `gantt_w = 20`, post-clamp `gantt_w = min(20, 34-16) = 18`. Sum = 34 ✓. Without the clamp, `16+20=36 > 34` — a 2-cell overflow at the terminal boundary.

The `gantt_w` column above shows the **pre-clamp target**; the implementation must always apply the clamp after computing both values. T7b covers `flex ∈ {26,27,…,200}` verifying `label_w + gantt_w == flex` invariant (post-clamp) and both floors hold.

> **Author fix (2026-04-19 iter-2 E-I2-1):** Table column renamed to "pre-clamp"; mandatory clamp block promoted from footnote to first-class rule with worked example at flex=34 showing the overflow without it.

Worked examples:

| `term_w` | `flex` | `label_w` | `gantt_w` (post-clamp) | Row width check |
|---|---|---|---|---|
| 120  | 94 | 40 | 54 | 26 + 40 + 54 = 120 ✓ |
| 100  | 74 | 37 | 37 | 26 + 37 + 37 = 100 ✓ |
| 80   | 54 | 27 | 27 | 26 + 27 + 27 = 80 ✓  |
| 72 (mockup) | 46 | 26 | 20 | 26 + 26 + 20 = 72 ✓ |
| 60   | 34 | 16 | 18 | 26 + 16 + 18 = 60 ✓ |
| 50   | 24 | 10 | 16 | 26 + 10 + 16 = 52; width-guard triggers (flex < 26 → fallback) |
| 40   | 14 | — | — | width-guard fallback (§2.4) |

**Truncation** (unchanged from original §3.4): `label` truncated with `…` when
`len(label) > label_w`; last char is U+2026.

**Width-guard fallback (§2.4 cross-ref):** `ToolsScreen.on_resize` monitors `term_w`; when
`flex < 26`, overlay displays a compact fallback message `"Terminal too narrow — resize to ≥60 cols"` instead of rendering rows. Existing frame + filter + hints still render (their dimensions are already covered by §2.4). Matches `HistorySearchOverlay` narrow-terminal
pattern.

### §3.4 Label composition

`label = f"{display_name}  {primary_arg_preview}"` where:
- `display_name`: `entry["name"]`, formatted as MCP display name if `mcp_server` non-null (i.e. `"{mcp_server}.{tool_short}`).
- `primary_arg_preview`: first value from `entry["args"]` matching the spec's `primary_arg` key, truncated to `min(label_w - len(display_name) - 2, 30)` cells, with dim styling.
- If `primary_arg` not present in args or unknown: `primary_arg_preview = ""`.
- Truncation: trailing `…` dim; no ellipsis if fits exactly.

Label text uses `rich.Text` `append()` calls, never f-string markup — preserves special chars in paths/commands.

### §3.5 Color and style rules

| Condition | Style applied |
|---|---|
| `cursor=True` | row background `$primary 25%`; bold label |
| `is_error=True` | icon in `$error`; dur_col in `$error dim`; gantt bar `━` in `$error dim` |
| in-progress (`dur_ms=None`) | gantt bar dim; dur_col italic dim |
| category=MCP | icon in `tool-mcp-accent` TCSS var (v4 §9.4) |
| default | icon in `tool-{category}-accent` TCSS var |
| ts_col | always dim |
| gutter `┊` | style `$primary 60%` |

No new TCSS vars introduced beyond those already declared in v4 §9.4 and sub-spec B §6.2. `cursor=True` background is applied to the entire row via `Text.stylize(background_style, 0, len(text))` before return.

### §3.6 Icon source

Icon is resolved using the same `resolve_icon(spec, nerd_font_capable)` function defined in sub-spec B §6.1. The overlay reads `ToolSpec` from `TOOL_REGISTRY[entry["name"]]` if present; falls back to category-default ASCII glyphs from sub-spec B §6.2. No separate icon table in this spec.

The `┊` in the row is a style separator, not a BrowseAnchor — it is literal markup.

---

## §4 Gantt scale algorithm

Authoritative elaboration of v4 §16.17.

### §4.1 Inputs

- `entry["start_s"]`: float, seconds since first tool call start in the turn (monotonic, relative).
- `entry["dur_ms"]`: int | None.
- `turn_total_s`: `max((entry["start_s"] + entry["dur_ms"]/1000 for entry in snapshot if entry["dur_ms"] is not None), default=0)`, floored at 0.001 (prevents div-by-zero).
  **Review (sonnet iter-1) — Issue #2:** Original formula omitted `default=0`. When all
  `dur_ms` are `None`, the generator is empty and Python's `max()` raises `ValueError`
  before the floor guard applies. Fix: add `default=0` to `max()`. FIXED-INLINE.
- `gantt_cells`: `gantt_w` (from `_split_flex(flex)` in §3.3 — same call site).
  **Review (sonnet iter-1) — Issue #3:** Original said `gantt_cells: 60 if term_w >= 80 else 40`.
  This is a stale pre-Draft-2 value. After Draft 2 introduced `_split_flex()`, `gantt_w` varies
  per terminal width (e.g., gantt_w=27 at term_w=80). If `gantt_cells` were kept at 60 while
  `gantt_w=27`, the rendered bar string (60 chars) would overflow the 27-cell column. Fix:
  `gantt_cells` must equal `gantt_w` from `_split_flex`. The `render_tool_row` function already
  receives `turn_total_s` and `term_w`; implementor computes `_, gantt_w = _split_flex(term_w -
  26)` at the top of the function and passes `gantt_cells = gantt_w` into §4.2–4.3 formulas.
  FIXED-INLINE.

### §4.2 Bar width in cells

```
bar_cells = max(1, round(dur_s / turn_total_s * gantt_cells))
```

Where `dur_s = entry["dur_ms"] / 1000.0`. For in-progress entries (`dur_ms=None`): `bar_cells = 1`.

Cap: `bar_cells = min(bar_cells, gantt_cells)`.

### §4.3 Bar start offset in cells

The gantt bar is left-aligned within the `gantt_cells`-wide column and starts at a horizontal offset proportional to `start_s`:

```
offset_cells = round(entry["start_s"] / turn_total_s * gantt_cells)
offset_cells = min(offset_cells, gantt_cells - bar_cells)
```

Visual: `" " * offset_cells + "━" * bar_cells + " " * (gantt_cells - offset_cells - bar_cells)`.

For in-progress: `"━⠋"` (1-cell bar + spinner glyph) at the offset position; spinner glyph is static at snapshot time (no animation in overlay).

### §4.4 Special cases

- Single tool call in turn: `turn_total_s = dur_ms/1000`; bar fills all `gantt_cells`.
- All calls have `dur_ms=None` (overlay opened mid-first-call): `turn_total_s = 0.001` (via
  `max(..., default=0)` returning 0, then floored to 0.001 — see §4.1 Issue #2 fix above).
  All bars render as 1-cell dim. **Clarification (opus review 2026-04-19):** offset_cells in this degenerate case is also forced to 0 (not derived from `start_s / turn_total_s`, which would overflow to `gantt_cells - 1`). Implementor: when `all(e["dur_ms"] is None for e in snapshot)`, short-circuit offset=0 and render all in-progress markers left-aligned.
- Concurrent calls (overlapping `start_s + dur_ms/1000`): rendered on separate rows as normal; the gantt bars overlap visually. No stacking or lane logic.

---

## §5 Filter UI

### §5.1 Pill row

The filter row always shows category pills and an errors-only pill, rendered as dim `[all]`, `[errors]`, `[file]`, `[shell]`, `[search]`, `[web]`, `[mcp]` Static chips in the `#filter-pills` container. Active pills use `$primary` style; inactive use dim.

Pills are `Static` widgets with `can_focus=False`. Click toggles the pill's active state; no keyboard navigation within the pill row itself — arrow keys remain for row cursor.

**Accessibility note (opus review 2026-04-19):** row style for `is_error` pairs icon+dur color with a `$error` tint, but `cursor=True` also re-tints background. Verify that an errored cursor-selected row remains visually distinct under `reduced-motion`/`high-contrast` themes (v4 §16.19). Gantt bar color for non-error categories relies solely on `tool-{category}-accent`; add a redundant visual cue (e.g., prefix glyph `■` for file, `●` for shell, `▲` for web) at P7 if colorblind test flags the gantt as ambiguous. Deferrable, not blocking.

### §5.2 Text filter input

`/` key inside `ToolsScreen`:
1. Shows `#filter-input` Input widget.
2. Focuses it.
3. `Input.Changed` → `await _apply_filter()` → `await _rebuild()`.
4. `Escape` inside the filter input: clears filter text, hides Input, returns focus to Screen.

`on_input_submitted` (Enter): same as Escape — close filter input and jump to cursor row.

### §5.3 Filter logic

```python
async def _apply_filter(self) -> None:
    text = self._filter_text.lower()
    cat_filter = self._active_categories   # empty = all
    self._filtered = [
        e for e in self._snapshot
        if (not text or text in e["name"].lower() or _primary_arg_str(e).lower().startswith(text))
        and (not cat_filter or e["category"] in cat_filter)
        and (not self._errors_only or e["is_error"])
    ]
    self._cursor = max(0, min(self._cursor, len(self._filtered) - 1))
    await self._rebuild()
```

`_primary_arg_str(e)`: extracts the primary-arg string value from `e["args"]` using the same logic as §3.4 but as a plain string (for text matching).

### §5.4 Empty filter result

If `_filtered` is empty after filter: `#tools-list` renders a single dim centered line `"no matching tool calls"`.

---

## §6 Export

### §6.1 Trigger

`x` key (bound in BINDINGS, §2.2) calls `action_export_json`.

### §6.2 JSON schema (from v4 §8.4 + A §10)

```json
{
  "turn_id": "<str or null>",
  "exported_at": "<ISO 8601 UTC>",
  "calls": [
    {
      "tool_call_id": "…",
      "name": "read_file",
      "category": "file",
      "start_s": 0.0,
      "dur_ms": 12,
      "is_error": false,
      "error_kind": null,
      "args": {"path": "src/app.py"},
      "primary_result": "4.2kb",
      "mcp_server": null
    }
  ]
}
```

`turn_id` is `None` if the orchestrator does not expose it. `exported_at` = UTC ISO 8601 timestamp at export time. `primary_result` is the string from `entry["primary_result"]` as returned by `current_turn_tool_calls()` (may be empty string if not yet finalized).

In-progress calls (`dur_ms=None`) are included as-is in the export with `dur_ms: null`.

### §6.3 File path (v4 §16.18)

```python
from datetime import datetime, timezone
ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
path = hermes_root / ".hermes" / f"tools_{ts}.json"
```

`hermes_root` = project root (same logic as existing `.hermes/wdo.txt` resolution in the app). Fallback: `Path.cwd() / ".hermes"`. The `.hermes/` directory is created if absent (`mkdir(parents=True, exist_ok=True)`).

**Clarification (opus review 2026-04-19):** no shared `hermes_root()` util currently exists in `hermes_cli/tui/` — look for existing `.hermes/wdo.txt` access in `hermes_agent/` (likely `agent.py` or `memory.py`); if none, factor one in the P7 prelude PR rather than duplicating inline in `tools_overlay.py`. Also enumerate error paths in §6.4:
- `PermissionError` on `.hermes/` (readonly mount / root-owned) → `_flash_hint("✗ export failed: permission denied on {path}", 3.0)`.
- `OSError` (disk full) → `_flash_hint("✗ export failed: {e.errno}", 3.0)`.
- `mkdir` itself failing → same OSError branch; do not crash the overlay.

Microseconds (`%f`) prevent clobber on rapid repeated exports.

### §6.4 Status bar echo

After successful write:
```python
self.app._flash_hint(f"✓ exported → {path}", 3.0)
```

Uses existing `_flash_hint` method. No toast widget; no new UI chrome.

On write failure (PermissionError, OSError): `self.app._flash_hint(f"✗ export failed: {e}", 3.0)`.

### §6.5 Blocking concern

`json.dumps` + `path.write_text` is synchronous. For the expected data volume (≤200 tool calls per turn, ≤50kb JSON), this is acceptable on the event loop thread. No `@work` required.

---

## §7 Activation + key routing

### §7.1 `/tools` slash command

In `HermesApp._handle_tui_command`:

```python
if stripped == "/tools":
    self._open_tools_overlay()
    return True
```

`_open_tools_overlay`:
1. `self._dismiss_all_info_overlays()` — clear any visible info Widget overlays.
2. Obtain snapshot: `agent = getattr(self.cli, "agent", None)`. If `None`: `_flash_hint("⚠  No active agent", 2.0)`, return.
3. `snapshot = agent.current_turn_tool_calls()` — may return empty list.
4. If empty and agent has never run: `_flash_hint("⚠  No tool calls in this turn", 2.0)`, return.
5. `self.push_screen(ToolsScreen(snapshot))`.

Config gate: checked before step 1 — `if not self._cfg_get("display.tools_overlay", True): return True` (silently ignores; `/tools` typed in input clears normally).

**Correction (opus review 2026-04-19):** returning `True` from `_handle_tui_command` means the command was *handled* (do not forward to agent) — the Input buffer is cleared by the submit path regardless. Wording "clears normally" is correct by accident but misleading; the gate should also `_flash_hint("⚠  /tools disabled in config", 2.0)` so the user isn't left wondering if the command typoed. Silent no-op is a UX trap.

### §7.2 `T` browse-mode binding

v4 §16.20 confirms `T` is currently unused in browse mode. Confirmed by inspection of `app.py` `on_key` browse block (lines ~3269–3363): existing browse-mode keys are `tab/shift+tab/enter/c/a/A/escape/]/[/{/}/alt+up/alt+down/m/M` (plus `J/K` handled above browse-mode branch for panel focus). Neither `t` nor `T` appear. (opus review 2026-04-19: confirmed line numbers; `J/K` are checked above the `if self.browse_mode:` gate and don't conflict.)

Integration: add to the `elif self.browse_mode:` block in `on_key`, after the `M` branch and before the catch-all printable-key handler:

```python
elif key == "T":
    self._open_tools_overlay()
    event.prevent_default()
    return
```

`T` (uppercase) chosen to reduce conflict risk. Lowercase `t` remains unbound in browse mode — available for future use. `T` in browse mode does **not** exit browse mode before opening; `ToolsScreen` is pushed on top; when popped, browse mode is still active.

### §7.3 `_BROWSE_BINDINGS_GUARD`

v4 §16.20 mentions adding `T` to `_BROWSE_BINDINGS_GUARD`. Verify at P7 that this list exists; if not, document in P7 PR that the guard is app.py's `browse_mode` branch itself (the explicit `elif key == "T"` + `prevent_default` is sufficient).

### §7.4 Interaction with agent_running

`_open_tools_overlay` does not check `agent_running`. The overlay is informational and read-only; it is valid (and useful) to open it mid-stream to inspect in-progress calls. The `watch_agent_running(True)` path calls `_dismiss_all_info_overlays()` which does not affect `ToolsScreen` (Screen, not a Widget overlay). A running agent will not forcibly close the overlay.

### §7.5 Focus-restore spike — REQUIRED before P7 kickoff (2026-04-19)

`push_screen` / `pop_screen` is a first-of-its-kind pattern in hermes-agent. Before P7 implementation starts, a 30-minute spike must verify in Textual 8.2.3:

| # | Pre-condition | Action | Expected |
|---|---|---|---|
| 1 | `HermesInput` has focus; user types `/tools` + Enter | `push_screen(ToolsScreen(...))`; then `pop_screen()` | `HermesInput` regains focus; cursor position and partial input preserved |
| 2 | Browse mode active; cursor on a `ToolHeader` anchor | `push_screen(...)`; `pop_screen()` | Browse mode still active; `_browse_cursor` index preserved; CSS class `--browse-focused` still on the same anchor |
| 3 | Browse mode; user presses `Enter` on a row → `pop_screen` + focus target panel | same | Target panel has `:focus`; `browse_mode` stays True; `_browse_cursor` updated to the jumped-to index |
| 4 | `OutputPanel.scroll_y=1234` before opening overlay | `push_screen` + `pop_screen` | `scroll_y` unchanged (must not auto-scroll to bottom) |

Spike file: `tests/tui/spike_tools_overlay_focus.py`. **Binary gate:** all 4 must pass. If any fails, P7 cannot start; either fix via explicit `action_dismiss_overlay` focus restore (capture `self.app.focused` in `on_mount`; restore on `on_unmount`) or escalate. Spike file is deleted after gate passes; do not land with P7 impl.

---

## §8 Dismiss integration

### §8.1 `_dismiss_all_info_overlays` — no change

`ToolsScreen` is a `Screen`, not a Widget with `--visible`. It is not in the `_dismiss_all_info_overlays` loop and must not be added. It is dismissed only by:
- `action_dismiss_overlay` → `self.app.pop_screen()`.
- `Enter` (jump to panel) → `self.app.pop_screen()` then panel focus.

### §8.2 Escape priority block

The escape chain in `on_key` (Priority -2 through Priority 2) fires only when the main app screen is active. When `ToolsScreen` is the active screen, it owns `on_key` and handles `escape` via its own BINDING (`priority=True`). No changes to the main `on_key` escape chain are needed.

Concretely: `Binding("escape", "dismiss_overlay", priority=True)` in `ToolsScreen.BINDINGS` fires before any main-app handler.

### §8.3 Jump-to-panel dismiss flow

`action_jump_to_panel`:
1. If `_filtered` is empty: do nothing.
2. `entry = _filtered[_cursor]`.
3. `panel_id = f"tool-{entry['tool_call_id']}"` (sub-spec A §2 derivation).
4. `self.app.pop_screen()`.
5. On the next event loop tick (`self.app.call_later`): walk DOM — `self.app.query_one(f"#{panel_id}")` — and scroll into view + set browse focus if browse mode is active.
6. If panel not found (tool call from a previous turn, or panel was garbage-collected): `_flash_hint("⚠  panel not found", 2.0)`. No crash.

**Missing path (opus review 2026-04-19):** step 5 must also handle:
- Source panel exists but is inside a **collapsed ToolGroup** (sub-spec D §2.4): expand the group first, then `scroll_visible(animate=False)`. If the group is not expanded, `scroll_visible` targets an offscreen descendant and the user lands on an invisible row.
- Source panel's ToolBlock body is collapsed: expand it (call `block.toggle()`) — otherwise the jump lands on the header with body invisible.
- Browse mode active: set `self.browse_index` to the ToolHeader index matching the jumped panel; otherwise browse cursor is stale and subsequent `]`/`[` jumps from the wrong anchor.

Example flow:
```python
def _after_pop(panel_id: str) -> None:
    try:
        panel = self.app.query_one(f"#{panel_id}")
    except NoMatches:
        self.app._flash_hint("⚠  panel not found", 2.0); return
    # expand enclosing ToolGroup if collapsed (D §2.4)
    grp = panel.ancestor_of_type(ToolGroup) if hasattr(panel, "ancestor_of_type") else None
    if grp and not grp.is_expanded: grp.expand()
    # expand own body if collapsed
    if hasattr(panel, "_body") and not panel._body.has_class("expanded"):
        panel.toggle()
    panel.scroll_visible(animate=False)
    if self.app.browse_mode:
        self.app._sync_browse_index_to(panel)   # helper to add in P7
```

`call_later` is required because `pop_screen()` is asynchronous in Textual 8.2.3; the DOM query must wait for the prior screen to unmount.

### §8.4 Filter input dismiss

When `#filter-input` is focused and `escape` is pressed:
- Input `BINDINGS` escape intercept is **not** declared in `ToolsScreen`; the filter Input widget handles it via `on_key` inside `ToolsScreen`:

```python
async def on_key(self, event) -> None:
    if event.key == "escape":
        fi = self.query_one("#filter-input", Input)
        if fi.display:
            self._filter_text = ""
            fi.display = False
            fi.value = ""
            await self._apply_filter()
            event.prevent_default()
            return
    # falls through to BINDINGS escape → action_dismiss_overlay
```

> **Author fix (2026-04-19 iter-3 E-I3-1):** `on_key` changed to `async def`; `_apply_filter()` call changed to `await self._apply_filter()`. Without `await`, the async coroutine was silently discarded and the ListView would not repopulate after filter-clear via Escape.

This ensures Escape closes the filter first, then (on second press) closes the overlay — matching the layered dismiss pattern used throughout the app.

---

## §9 Testing outline (~20 tests)

All tests in `tests/tui/test_tools_overlay.py`.

### §9.1 Snapshot and row rendering (6 tests)

1. `test_render_row_basic` — single completed entry renders ts_col, icon, label, gantt, dur_col in correct order.
2. `test_render_row_in_progress` — `dur_ms=None` entry: gantt shows `━⠋`, dur_col shows `⠋ …`.
3. `test_render_row_error` — `is_error=True`: icon styled `$error`, dur_col styled `$error dim`.
4. `test_render_row_cursor` — `cursor=True`: row has bold label and background style.
5. `test_render_row_mcp` — `mcp_server="github"`: display_name is `"github.search_repositories"`; icon uses `tool-mcp-accent`.
6. `test_render_row_long_label_truncation` — label exceeds `label_w`; truncated with `…`.

### §9.2 Gantt scale (4 tests)

7. `test_gantt_single_call` — single call fills all `gantt_cells`.
8. `test_gantt_multi_call_proportional` — 3 calls with known durations; bar_cells proportional (within ±1 cell rounding).
9. `test_gantt_min_one_cell` — sub-millisecond call → 1 cell bar.
10. `test_gantt_all_in_progress` — all `dur_ms=None`; `turn_total_s=0.001`; all bars = 1 cell.

### §9.3 Filter (4 tests)

11. `test_filter_by_text` — text filter `"read"` hides non-matching entries.
12. `test_filter_by_category_pill` — activating `[file]` pill hides non-file entries.
13. `test_filter_errors_only` — activating `[errors]` pill hides non-error entries.
14. `test_filter_empty_result` — no matches renders `"no matching tool calls"` dim line.

### §9.4 Export (3 tests)

15. `test_export_json_writes_file` — `action_export_json` creates `.hermes/tools_{ts}.json`; file parses as valid JSON matching schema.
16. `test_export_includes_in_progress` — snapshot with `dur_ms=None` entry: exported JSON has `"dur_ms": null`.
17. `test_export_flash_hint` — after successful write, `app._flash_hint` called with path string.

### §9.5 Key routing (3 tests)

18. `test_t_key_opens_overlay_browse_mode` — `T` pressed in browse mode → `ToolsScreen` pushed.
19. `test_tools_slash_command_opens_overlay` — `/tools` in input → `ToolsScreen` pushed.
20. `test_escape_closes_overlay` — `escape` in `ToolsScreen` → `pop_screen` called; main app screen active.
21. `test_escape_closes_filter_first` — filter input open → first `escape` closes filter; second `escape` closes overlay. *(bonus, ~21 total)*

### §9.6 Staleness pip + refresh (2 tests — from §2.6a)

**Review (sonnet iter-1) — Issue #4:** §2.6a references `T12b` and `T12c` by label but §9
contained no corresponding numbered entries. FIXED-INLINE below.

22. `test_refresh_preserves_cursor` — (T12b) snapshot has 5 entries; cursor on entry 3 by `tool_call_id`; `action_refresh` called; new snapshot returns same 5 entries; cursor still on same `tool_call_id`.
23. `test_refresh_snap_on_missing` — (T12c) snapshot has 5 entries; cursor on entry 3; `action_refresh` called; new snapshot has 4 entries (entry 3 removed); cursor snaps to index 0 (first row).

*(~23 tests total)*

---

## Open questions

1. **`turn_id` availability.** A §10 specifies `current_turn_tool_calls()` returns a list of dicts; `turn_id` is not in that schema — it is a separate accessor. At P7, verify whether `agent.current_turn_id()` (or similar) exists, or whether `turn_id` must be omitted from export. Proposed fallback: `"turn_id": null` in export JSON; acceptable per §6.2.

2. **Gantt offset alignment when start_s values are non-zero-anchored.** Sub-spec A §10 specifies `start_s` as seconds since first call in the turn (relative). If the orchestrator returns absolute monotonic timestamps instead, the overlay must subtract `min(start_s)` to anchor to 0. Confirm with sub-spec A implementor before P7.

3. **`push_screen` / `pop_screen` focus restoration.** In Textual 8.2.3, `pop_screen` restores focus to whatever held focus on the previous screen. If `HermesInput` was focused before opening the overlay, it regains focus automatically. Verify in P7 spike that browse-mode focus state (cursor index, CSS classes) is also preserved — or add explicit restore in `action_dismiss_overlay`.

4. **Filter pill click registration.** `Static` with `can_focus=False` does not emit `Click` events by default in some Textual versions. May need `can_focus=True` + `@on(Click)` or replace with `Button`. Verify at P7 kickoff; prefer `Button(variant="default")` with custom CSS if `Static` click proves unreliable.

5. **Width guard timing.** `on_mount` fires before the Screen's layout is finalized on first frame; `self.app.size.width` may report the pre-resize value. Confirm the guard check in `on_resize` is sufficient as the primary guard; `on_mount` guard is a secondary safety net.

---

## Review Log (opus, 2026-04-19)

Sub-spec E reviewed against v4 §13.5, §8, §0.16, §16.17, §16.18, §16.20; sub-spec A §2+§10; live `app.py`/`overlays.py`/`drawille_overlay.py`. Spec does **not** violate §13.5 (no rails, no TurnPhase, no ResultPill, no cross-panel coupling, no mid-stream reparenting; explicitly frozen snapshot, Text rows not `ToolPanel` mounts).

Issues found:

1. **§2.1 factual error — AnimConfigPanel precedent.** Claim that `push_screen` is "already used in the codebase" via AnimConfigPanel is wrong — AnimConfigPanel is a `Widget`, not a `Screen`. *Fixed inline at §2.1; flags implementor to spike push_screen before P7.*
2. **§2.2 priority=True on non-escape bindings.** All BINDINGS marked priority would trap keystrokes before the `#filter-input` Input widget sees them — `/` could never be typed into the filter after opening it. *Fixed inline at §2.2 with a note; confirm only escape is priority.*
3. **§3.3 width math bug.** `label_w = term_w − 5 − 2 − 2 − gantt_w − 9 − 4` yields `−2` at both term_w=80 (gantt=60) and term_w=60 (gantt=40). Widths don't fit declared frame. *Flagged inline; **blocks P7** until Draft 2 recomputes budgets.*
4. **§4.4 offset undefined for all-in-progress.** `turn_total_s=0.001` + any non-zero `start_s` → `offset_cells` overflows to `gantt_cells − 1`. Not explicitly handled. *Fixed inline with short-circuit instruction.*
5. **§6.3 missing hermes_root util.** Spec says "same logic as `.hermes/wdo.txt`" but no shared helper exists in TUI. Plus error-path taxonomy (PermissionError / OSError) absent. *Fixed inline; P7 prelude should factor a util.*
6. **§7.1 config-gate UX trap.** Silent no-op when `display.tools_overlay=false` leaves user confused. *Fixed inline — add `_flash_hint`.*
7. **§8.3 jump-to-panel missing cases.** Collapsed ToolGroup (D §2.4) and collapsed ToolBlock body break scroll_visible; browse_index not synced post-jump. *Fixed inline with example flow.*
8. **§2.6 / §3.x stale-snapshot invisibility.** Frozen semantics accepted but user has no visual cue that data is stale. *Fixed inline: add dim "● live / ○ stale" header pip driven by a Screen-local `Timer.interval` (no event bus coupling).*
9. **§3.2 RichLog cursor/click gap.** Text rows give no focus/click affordance; Enter-on-row requires manual y→index translation. Recommend switching to `ListView`+`ListItem(Static)` (parity with `HistorySearchOverlay`). *Fixed inline as recommendation; not blocking but strongly preferred.*
10. **§5.3 accessibility** (colorblind/reduced-motion) not explicitly inherited. *Fixed inline at §5 with deferrable colorblind-prefix suggestion.*
11. **§7.2 browse-key audit correct but off-by-range.** Spec cited lines ~3290–3363; actual block starts at 3269. *Fixed inline.*

Escalated — RESOLVED (user 2026-04-19):

- **(a) §3.3 width math:** resolved via **flex-share budget** — §3.3 (rewritten as "Draft 2")
  replaces broken arithmetic with deterministic `_split_flex(flex)` rules, floors
  (`label_w≥10`, `gantt_w≥16`), worked examples at 7 terminal widths, and T7b
  range test.
- **(b) RichLog → ListView:** approved. §3.2 rewritten to specify `ListView` + `ListItem(Static(Text))`
  pattern. Matches `HistorySearchOverlay`; row focus / click / arrow-nav / cursor highlight
  all built-in. §9.1 test shape updates to ListView semantics, count unchanged (6 tests).
- **(c) Staleness cue:** SHIP as §2.6a (new). Header pip `● live → ○ stale` with timer-driven
  transitions at 5s / 30s; `r` key refreshes snapshot. Timer is Screen-local — no event bus
  subscription (preserves §0 no-live-reactive rule). T12b + T12c cover refresh.
- **(d) Focus-restore spike:** scheduled as §7.5 (new) — 4 binary-gated scenarios,
  `tests/tui/spike_tools_overlay_focus.py`, required-pass before P7 kickoff.

Non-issues (explicitly OK):

- v3 post-mortem §13.5: E is additive, snapshot-only, no turn-level reactive, no cross-panel coupling, no rail, no chrome widget, no mid-stream reparenting. **Not rejected.**
- `T` browse-mode binding: truly unused; chosen uppercase to avoid future lowercase-`t` grabs. Clean.
- Screen-vs-Widget choice: justified for keyboard isolation; bypass of `_dismiss_all_info_overlays` is intentional and documented (§8.1). Acceptable once spike passes.
- Export path under `./.hermes/` with microsecond suffix: correct per v4 §16.18.

---

## Sonnet Review — Iter 1

Reviewed against: v4 §8, §0.16, §16.17, §16.18, §16.20, §13.3, §13.5; sub-spec A §10; live `app.py` `_dismiss_all_info_overlays`, `_handle_tui_command`, browse key block (lines 3269–3363); live `overlays.py`.

**Numbered issues found:**

1. **§3.3 worked example — term_w=72 row wrong.** FIXED-INLINE.
   flex=46 is in the `30 ≤ flex < 50` bracket → formula gives label_w=26, gantt_w=20, total=72 ✓. The
   previous row showed label=23/gantt=23 (even-split, which is the `50 ≤ flex < 80` formula). Both sum
   to 72 so the row-width check passed, but the individual column widths were wrong and would mislead
   implementors. Corrected in-place. T7b will detect any future drift.
   **Disposition: FIXED-INLINE.**

2. **§4.1 `max()` on empty generator — `ValueError` when all `dur_ms` are None.** FIXED-INLINE.
   The formula `max(... for e in snapshot if e["dur_ms"] is not None)` raises `ValueError` on an empty
   iterable (all-None case). The floor-at-0.001 guard runs after `max()` and cannot prevent the
   exception. Fix: add `default=0` to `max()`. Corrected in-place in §4.1 formula.
   **Disposition: FIXED-INLINE.**

3. **§4.1 `gantt_cells` stale after Draft 2 — overflow bug.** FIXED-INLINE.
   `gantt_cells: 60 if term_w >= 80 else 40` is a pre-Draft-2 value that predates `_split_flex()`.
   At term_w=80, `_split_flex(54)` gives `gantt_w=27`, but `gantt_cells=60` → the rendered bar string
   is 60 chars wide in a 27-cell column: overflow. Fix: `gantt_cells = gantt_w` (from `_split_flex`
   at the render call site). Corrected in §4.1 definition; `render_tool_row` must call `_split_flex`
   and use the returned `gantt_w` as the scale variable throughout §4.2–4.3.
   **Disposition: FIXED-INLINE.**

4. **§9 missing T12b / T12c entries.** FIXED-INLINE.
   §2.6a references `T12b (test_refresh_preserves_cursor)` and `T12c (test_refresh_snap_on_missing)`
   but §9 test outline had no corresponding numbered entries. Added as §9.6 (tests 22–23), bringing
   the total to ~23 tests.
   **Disposition: FIXED-INLINE.**

5. **§2.6a `action_refresh` thread-safety — OPEN-QUESTION surfaced to A §10.** NEEDS-AUTHOR.
   A §10 says `current_turn_tool_calls()` is "memory-only" but does not specify whether the returned
   list is a copy or a live reference. If the orchestrator appends to its internal list from a worker
   thread while `action_refresh` iterates on the Textual event loop, `RuntimeError: list changed
   size during iteration` can occur. This is an A §10 contract gap; E §2.6a adds a note requesting
   the guarantee. Fix must come from A §10 implementor: return `list(self._tool_calls)` (shallow copy
   inside a lock), not the live list.
   **Disposition: NEEDS-AUTHOR (A §10 fix, not E).**

**Non-issues confirmed:**

- §3.3 `_split_flex` range-bracket arithmetic: 120/100/80/60 worked examples compute correctly against
  the formula. Fixed-example row (term_w=72) was the only discrepancy.
- §3.2 ListView filter state across `_rebuild()`: `_apply_filter()` writes `self._filtered` before
  calling `_rebuild()`; state persists. OK.
- §4.4 `turn_total_s=0.0` exactly: unreachable after the floor; the only gap was the empty-sequence
  case (Issue #2, fixed). OK.
- §7.5 scenario 3 vs §8.3 jump-to-panel: coherent — both say browse_mode stays True and
  `_sync_browse_index_to` is called post-pop. OK.
- §6.3 export path vs v4 §16.18: both say `project_root/.hermes/tools_{ts}.json`. OK.
- §13.5 compliance: no ToolPanel mounts, no turn-level reactive, no event-bus subscription. PASS.
- `T` browse key: confirmed unused in live `app.py` lines 3269–3363. PASS.

**Issue summary:** 4 FIXED-INLINE, 1 NEEDS-AUTHOR (A §10 thread safety). No OPEN-QUESTION-RESOLVED
items remaining from this iteration that require author action on sub-spec E itself.

**Gate status:** Issues #1–#4 are fixed inline. Issue #5 is surfaced to A §10 and does not block
E's gate. Remaining open questions from §9.5 (OQ1–OQ5) are pre-existing and deferred to P7 spike.
**Iter 1 result: 1 item needs author action (A §10); E spec itself is ready for iter-2 if A §10
thread-safety guarantee is added. Recommend author add `default=0` + copy-not-reference language to
A §10 §10 accessor doc, then this sub-spec can close at iter-2.**

---

## Sonnet Review — Iter 2

Reviewed: §3.3 flex math, §4.1 `gantt_cells`/`turn_total_s`, §9.6 T12b/T12c, §2.6a thread-safety + timer, §3.2 `_rebuild`, §13.5. A §10 shallow-copy guarantee verified present.

**Issues found:**

### E-I2-1 — §3.3 `term_w=60` table vs inline-comment contradiction — NEEDS-AUTHOR

The `30 ≤ flex < 50` bracket table rule states `gantt_w = 20` (fixed). At `flex=34`:
- `label_w = max(16, 34-20) = 16`
- Table `gantt_w = 20`
- `label_w + gantt_w = 36 > flex = 34` — overflows the budget by 2 cells; row renders 62 cells wide on a 60-column terminal.

The inline cell comment says `"gantt = 34-16 = 18"` and `"26+16+18 = 60 ✓"`, which is correct, but contradicts the table column. The "final clamp" note (`gantt_w = min(gantt_w, flex - label_w)`) resolves this to 18, but the clamp is stated as an afterthought and the table does not reflect it. An implementor who reads only the table will code `gantt_w = 20` for this bracket and produce overflowing rows at `34 ≤ flex < 36` (i.e. `60 ≤ term_w < 62`).

**Required fix:** Either:
- (a) Change the table `gantt_w` column for the `30 ≤ flex < 50` bracket from `20` to `min(20, flex - label_w)` — making the clamp part of the bracket definition, not a footnote; OR
- (b) Add an explicit statement that `gantt_w` from the table is always a *pre-clamp* value and the final-clamp rule `gantt_w = min(gantt_w, flex - label_w)` is **mandatory, not optional**, applied after every bracket. The T7b range test (`label_w + gantt_w == flex` for all flex 26–200) will catch any drift.

This was the original §3.3 bug from iter-1 (Issue #1), which was partially fixed (the term_w=72 row was corrected) but the term_w=60 example still exposes the inconsistency. **Blocks P7** until resolved.

### E-I2-2 — §2.6a staleness timer: no stored reference → cannot cancel in `on_unmount` — NEEDS-AUTHOR

§2.6a says: *"Timer: `Timer.interval(1.0)` in `on_mount` → `_update_staleness_pip()`; stopped in `on_unmount`."*

The spec does not show `self._stale_timer = self.set_interval(...)`. In Textual 8.x, `set_interval` returns a `Timer` handle; cancellation in `on_unmount` requires `self._stale_timer.stop()` (or `.pause()`). Without a stored reference, the implementor has no handle to stop the timer, and `_update_staleness_pip` will continue firing after the Screen is unmounted, causing `NoMatches` or `AttributeError` on DOM queries against a dismounted widget.

**Required fix:** Change the timer spec to:

```python
def on_mount(self) -> None:
    ...
    self._stale_timer = self.set_interval(1.0, self._update_staleness_pip)

def on_unmount(self) -> None:
    self._stale_timer.stop()
```

The attribute name `_stale_timer` (or similar) must be declared so T12b/T12c tests can verify it is set and `stop()` is called on unmount.

### E-I2-3 — §3.2 `_rebuild` async/await mismatch — NEEDS-AUTHOR

§3.2 specifies: *"`ToolsScreen._rebuild()` clears the `ListView` (`await listview.clear()`) then appends…"*

`await listview.clear()` requires `_rebuild` to be `async def`. However, `on_mount` (§2.2, line 117) calls `self._rebuild()` as a plain synchronous call — no `await`. If `_rebuild` is `async def`, the bare `self._rebuild()` in `on_mount` creates a coroutine object and immediately discards it; the ListView never populates on mount.

Similarly, `_apply_filter` (§5.3) calls `self._rebuild()` synchronously.

**Required fix:** One of:
- (a) Make `_rebuild` a `async def` and change every call site (`on_mount`, `_apply_filter`, width-guard resize handler) to `await self._rebuild()` — which requires `on_mount` and `_apply_filter` to also be `async def`. This is the correct Textual 8.x pattern.
- (b) Use `self.call_after_refresh(self._rebuild)` at sync call sites — but this defers rendering one frame and complicates test assertions.

Option (a) is preferred. Update §2.2 `on_mount` signature to `async def on_mount(self) -> None:` and show `await self._rebuild()`. Update §5.3 `_apply_filter` to call `await self._rebuild()` (requires `_apply_filter` to be `async def` too, or split into sync filter + async rebuild dispatch). Snapshot tests in §9.1 should use `async with pilot` and `await pilot.pause()` to let the async rebuild complete before asserting.

**Non-issues confirmed:**

- **§4.1 `gantt_cells` fix** — §4.1 correctly states `gantt_cells: gantt_w (from _split_flex)` and the render function is instructed to call `_split_flex` internally. No stale 60/40 value remains. PASS.
- **§4.1 `turn_total_s` floor order** — `max(..., default=0)` returns 0 for all-None, then floor-at-0.001 applies. Div-by-zero prevented. PASS.
- **§9.6 T12b / T12c** — Tests 22–23 appear in §9.6 with correct names and semantics. PASS.
- **§2.6a thread-safety (A §10)** — A §10 now explicitly guarantees `list(self._turn_calls)` shallow copy. The OPEN-QUESTION note in E §2.6a (iter-1 Issue #5) is now stale — it should be updated to `(RESOLVED: A §10 now guarantees shallow copy)` in a future editorial pass, but does not block the gate.
- **§13.5 compliance** — No rail, no TurnPhase, no ResultPill, no cross-panel coupling, no mid-stream reparenting. Snapshot-frozen rows of `Static(Text)`, not `ToolPanel` mounts. PASS.

**Issue summary:** 3 NEEDS-AUTHOR (E-I2-1 through E-I2-3).

**Gate status: BLOCKED — 3 open issues. Iter-3 required after author pass.**

---

## Author fixes — iter 2 (2026-04-19)

| Issue | Fix applied |
|---|---|
| E-I2-1 (gantt_w overflow at flex=34) | §3.3 table column renamed to "pre-clamp"; mandatory clamp block promoted to first-class rule with worked example showing overflow without it. term_w=60 row updated to show correct post-clamp gantt_w=18. |
| E-I2-2 (staleness timer no cancel ref) | §2.6a and §2.2 `on_mount` updated: `self._stale_timer = self.set_interval(...)` + `on_unmount: self._stale_timer.stop()`. |
| E-I2-3 (`_rebuild` async/sync mismatch) | `on_mount` changed to `async def`; `_apply_filter` changed to `async def`; both call `await self._rebuild()`. §3.2 prose updated to specify `async def _rebuild()`. `compose` updated to yield `ListView` (not `RichLog`). |

**Gate status after author pass: READY FOR ITER-3 REVIEW.**
