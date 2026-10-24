# Tool Panel v3 — Outstanding Terminal UI Spec

**Document:** Master design + implementation spec
**Status:** Draft 3 — 2026-04-18
**Owner:** TUI / Output pipeline
**Supersedes:** Draft 2 (2026-04-17) — 90 issues patched
**Builds on:** Tool Panel v2 Phase 1 (`hermes_cli/tui/tool_panel.py`, `tool_category.py`, shipped 2026-04-17)
**Target test count:** 1323 → ~1525 (+202 new)
**Estimated effort:** 10 sessions across 5 phases (A–E)

---

## Table of Contents

1. Executive Summary
2. Problem Statement — Consolidated Defects (D1–D21)
3. Design Principles
4. Architecture
5. Visual Specification
6. Interaction Model
7. Content Pipeline
8. Performance Contract
9. Accessibility & Theming
10. Rollout Plan (A–E) with Acceptance Criteria
11. Testing Strategy
12. Validation Block
13. Risks, Deferred Work & Open Questions
14. Cross-References
15. Sign-off Checklist

---

## 1. Executive Summary

Tool Panel v3 transforms Hermes tool-call rendering from an undifferentiated log dump into an IDE-grade, tool-type-aware, keyboard-first, accessibility-compliant display system.

**Five pillars:**

1. **Single-source visual hierarchy** — one gutter rail per panel, one header row, clear Input / Output / Meta separation.
2. **Polymorphic body rendering** — Shell, Search, Diff, Code, Log, JSON, Table, Fallback renderers dispatched via finalized-content classification.
3. **Semantic grouping** — GroupHeader labels derived from member content, not generic counts.
4. **Wired progressive disclosure** — L0–L3 detail levels cycle via `Enter`/chevron; L1 shows a live tail-preview so users can triage without expanding.
5. **Zero main-thread blocking** — all classification, syntax highlighting, and heavy rendering run in Textual workers with `call_from_thread` handoff.

**User-visible wins after v3:**

- Grep results look like grep: path header per file, column-aligned line numbers, query highlighted in context.
- Diffs look like a PR review: per-file stats, word-level inline diffs, collapsible hunks.
- Shell output no longer leaks `__HERMES_CWD_*__` tokens; CWD shown as dim footer line.
- Group headers identify themselves: `▼ patch+diff · input_widget.py · ● 2.1s`.
- Long outputs virtualize — no stutter at 2000 grep hits.
- Panels fully reachable via keyboard; copy/rerun available from focus.

---

## 2. Problem Statement — Consolidated Defects

Source: screenshot audit 2026-04-17 (4 screenshots). Severity: **P0** = blocks visual credibility · **P1** = high UX friction · **P2** = polish.

| # | Sev | Defect | Phase |
|---|---|---|---|
| D1 | P0 | `__HERMES_CWD_<hex>__...__HERMES_CWD_<hex>__` tokens leak into visible shell output | A |
| D2 | P0 | Grep results: raw `NNNN: <code>` dump — no path header, no match highlight, no column alignment | C |
| D3 | P0 | No visual separation between tool input (command/args) and output (stdout/result) | D |
| D4 | P1 | Double gutter — GroupHeader rail + member `┊` inline glyph | A |
| D5 | P1 | All tool types identical `CopyableRichLog` dump — no category affordances | C |
| D6 | P2 | No micro-affordances (focus ring, hover copy-row, streaming pulse) | E |
| D7 | P1 | Header chip `22L ▼ 1.2s` — no content kind indicator, can't triage without expanding | B |
| D8 | P2 | Paths underlined but no hover-peek preview | D |
| D9 | P1 | L0–L3 defined in v2 but not wired — always L2 | D |
| D10 | P1 | Grep output reflows mid-token on resize; line-number column breaks | E |
| D11 | P1 | Reasoning prose + tool panels intermix with no container boundary | D |
| D12 | P0 | Consecutive group headers identical (`2 tools · ● 2.1s` × 3) | B |
| D13 | P1 | Group header label duplicates member label | B |
| D14 | P1 | `diff +N −M ▸` is a loose sibling row, orphaned from parent | A |
| D15 | P2 | Inline numbered code fences in prose blend into paragraph text | C |
| D16 | P1 | Literal ANSI escapes (`\x1b[?1000h`) visible in agent reasoning | C |
| D17 | P2 | Path hover-peek never implemented | D |
| D18 | P2 | `search_files` header omits line-count chip — breaks row alignment | B |
| D19 | P2 | Scroll indicator floating disconnected block | E |
| D20 | P1 | Collapsed panels show chevron but no content peek | D |
| D21 | P2 | Shell mini-rows stylistically distinct but unlabeled | B |

All 21 defects resolved across Phases A–E. Every phase acceptance criterion references its D-numbers.

---

## 3. Design Principles

### 3.1 Token discipline (TCSS-first)

All color/emphasis decisions use design tokens — no hardcoded hex.

**Safe in ANY CSS property** (Textual built-ins; parsed at startup):
`$primary`, `$secondary`, `$accent`, `$warning`, `$error`, `$success`,
`$background`, `$surface`, `$surface-lighten-1`, `$surface-lighten-2`,
`$boost`, `$text`, `$text-muted`, `$text-disabled`.

**Safe in `color:` and `background:` only** (ThemeManager component tokens; resolved after startup):
e.g. `$app-bg`, `$surface-raised`, `$tool-accent`. Do **NOT** use in any `border-*` property — fails silently at parse time. Violations caught by `test_tcss_border_tokens_only_builtin`.

### 3.2 Component parts

Every new widget declares `COMPONENT_CLASSES` for external skin overrides:

```python
class ToolHeaderBar(Widget):
    COMPONENT_CLASSES: ClassVar[set[str]] = {
        "tool-header-bar--glyph",
        "tool-header-bar--label",
        "tool-header-bar--arg-summary",
        "tool-header-bar--pill",
        "tool-header-bar--line-count",
        "tool-header-bar--chevron",
        "tool-header-bar--duration",
    }
```

### 3.3 Layer discipline

| Layer | Purpose |
|---|---|
| `default` | ToolPanel, TurnPhase, GroupHeader, all output content |
| `overlay` | Hover-peek tooltip, copy-flash ring, panel filter bar |
| `modal` | Context menu, diff popup, rerun confirm dialog |

No widget mounts across layers. Cross-layer coordination via app-level `on_X_Y` message handlers.

### 3.4 Motion budget

| Effect | Duration | Note |
|---|---|---|
| Panel mount fade | 120 ms | opacity 0 → 1 |
| Renderer swap crossfade | 120 ms | old opacity 0 while new mounts |
| Streaming glyph pulse | 1000 ms period | amplitude 0.3 alpha oscillation |
| Copy-flash border | appears instantly, auto-removes after 1.5 s | no animation on appear; timed removal |

**All motion gated on `.reduced-motion` class** (§9.1). When set: all fades/pulses/crossfades skipped; state changes are atomic and instant.

### 3.5 Narrow terminal adaptation

On terminals < 80 cols, `ToolHeaderBar` chips collapse in priority order:

1. `arg-summary` collapses first (flex 1fr → `width: 0; display: none`)
2. `ResultPill` hidden next
3. `LineCountChip` hidden next
4. `DurationChip` never hidden (last, always shown)
5. `ToolLabel` truncated to 6 chars if still overflow

Breakpoints: `< 80` = level 1, `< 60` = level 2, `< 40` = level 3.

### 3.6 Visual grammar (canonical)

```
┃ ▸ tool_name  ARG_SUMMARY                         [pill]  22L  ▾  1.2s
┃   ╭─ input ─────────────────────────────────────────────────────
┃   │  <input — syntax-highlit, compact, L2+ only>
┃   ╰────────────────────────────────────────────────────────────
┃   ╭─ output ──────────────────────────── 12 hits / exit 0 ──
┃   │  <polymorphic body renderer>
┃   ╰────────────────────────────────────────────────────────────
┃   ╰→ diff +6 −4 ▸        [copy] [expand] [rerun]
```

`┃` = single authoritative accent rail (v3 removes v2's `border-left` and the inline `┊` from `ToolHeader.render()`).
`╰→ diff` footer = conditional; shown only for WRITE/EDIT/PATCH categories.
Input box shown only for applicable categories (§5.4).

---

## 4. Architecture

### 4.1 Composition tree

```
TurnPhase                                  [NEW v3, Phase D]
├── AgentThought                           prose accent rail, dim
├── ToolSequence                           contains ToolPanels + GroupHeaders
│   ├── GroupHeader v3                     [UPGRADED — semantic labels]
│   └── ToolPanel v3                       [UPGRADED from v2 shell]
│       ├── ToolAccent                     [NEW] 1-cell vertical gutter rail
│       ├── ToolHeaderBar                  [UPGRADED from ToolHeader]
│       │   ├── StatusGlyph                animated; PulseMixin for streaming
│       │   ├── ToolLabel
│       │   ├── ArgSummary                 Python-truncated Rich Text
│       │   ├── ResultPill                 [NEW] conditional; not mounted for TEXT
│       │   ├── LineCountChip              always mounted; `—L` when unknown
│       │   ├── Chevron                    width 1, click→cycle detail
│       │   └── DurationChip              always right-aligned
│       ├── ArgsPane                       v2; L3 only; wired in Phase D
│       ├── BodyPane                       v2 shell
│       │   ├── InputSection               [NEW] category-gated; L2+
│       │   ├── SectionDivider             [NEW] `╭─ output ─── meta ──`
│       │   └── OutputRenderer (poly)      [NEW] dispatched at finalize
│       │       ├── ShellOutputRenderer    streaming + finalized shell
│       │       ├── SearchRenderer         file headers + aligned hits
│       │       ├── DiffRenderer           hunks + word-diff
│       │       ├── CodeRenderer           syntax via rich.Syntax
│       │       ├── LogRenderer            level coloring + timestamps
│       │       ├── JsonRenderer           collapsible tree
│       │       ├── TableRenderer          rich.table.Table
│       │       ├── EmptyStateRenderer     [NEW] "(no output)" dim widget
│       │       └── FallbackRenderer       current CopyableRichLog behavior
│       ├── DiffAffordance                 [NEW] ╰→ connector inside FooterPane
│       └── FooterPane                     v2; visible at L3
└── AgentFinalResponse                     final markdown; accent rail
```

**Variant:** `ToolPanelMini` — single-row; auto-selected for qualifying SHELL calls (§5.10).
**Note:** `ToolPanelMini` is NOT a child of the above tree; it is a sibling variant placed directly in `ToolSequence`, same DOM depth as `ToolPanel`.

### 4.2 Data model

```python
# hermes_cli/tui/tool_payload.py  [NEW]

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

class ResultKind(str, Enum):
    TEXT   = "text"    # default; FallbackRenderer
    CODE   = "code"
    DIFF   = "diff"
    SEARCH = "search"
    LOG    = "log"
    JSON   = "json"
    TABLE  = "table"
    BINARY = "binary"
    EMPTY  = "empty"

@dataclass(frozen=True)
class ToolPayload:
    tool_name: str
    category: "ToolCategory"
    args: dict[str, Any]
    input_display: str | None       # pre-rendered input line (bash-highlit for SHELL)
    output_raw: str                 # full stdout AFTER cwd-strip
    stderr_raw: str | None = None
    exit_code: int | None = None
    streaming: bool = False
    started_at: float = 0.0
    finished_at: float | None = None
    ansi: bool = False              # output contains actual ANSI escape bytes
    line_count: int = 0             # populated on finalize; 0 = unknown

@dataclass(frozen=True)
class ClassificationResult:
    kind: ResultKind
    confidence: float               # 0.0–1.0; used only for swap threshold
    metadata: dict[str, Any] = field(default_factory=dict)
    # Important keys: "hit_count", "query", "file_path", "lang"
```

### 4.3 Message protocol

```python
# hermes_cli/tui/messages.py  [EXTEND with these additions]

class ToolPanelFocused(Message):
    panel: "ToolPanel"

class DetailLevelCycled(Message):
    panel: "ToolPanel"
    old: int
    new: int  # 0–3

class ToolRerunRequested(Message):
    """Fired by `r`; handler calls panel.get_payload() lazily rather than carrying full text."""
    panel: "ToolPanel"

class ToolCopyRequested(Message):
    """Copy text is resolved lazily by handler via panel.get_copy_text(target)."""
    panel: "ToolPanel"
    target: Literal["output", "input", "command", "line"]
    line_index: int | None = None   # only for target=="line"

class PathClicked(Message):         # [NEW — was missing from Draft 2]
    path: str
    absolute: bool

class PathHoverPeek(Message):
    path: str
    screen_x: int
    screen_y: int

class RendererSwapped(Message):
    panel: "ToolPanel"
    from_kind: ResultKind
    to_kind: ResultKind

class GroupToggled(Message):
    group_id: str
    collapsed: bool
```

### 4.4 File layout

**New files:**

```
hermes_cli/tui/
├── tool_accent.py           ToolAccent widget; state→color; group continuity via render_line
├── tool_header_bar.py       ToolHeaderBar + StatusGlyph + chips
├── result_pill.py           ResultPill widget; kind→style map
├── tool_payload.py          ToolPayload, ResultKind, ClassificationResult
├── content_classifier.py   classify_content() + heuristics
├── input_section.py         InputSection; category-gated
├── section_divider.py       SectionDivider (╭─ title ─── meta ──╮ / ╰──╯)
├── diff_affordance.py       DiffAffordance (╰→ connector in FooterPane)
├── tool_panel_mini.py       ToolPanelMini single-row variant
├── turn_phase.py            AgentThought, ToolSequence, AgentFinalResponse
└── body_renderers/
    ├── __init__.py          REGISTRY, pick_renderer()
    ├── base.py              BodyRenderer ABC
    ├── shell.py             ShellOutputRenderer
    ├── search.py            SearchRenderer + VirtualSearchList
    ├── diff.py              DiffRenderer
    ├── code.py              CodeRenderer
    ├── log.py               LogRenderer
    ├── json.py              JsonRenderer
    ├── table.py             TableRenderer
    ├── empty.py             EmptyStateRenderer
    └── fallback.py          FallbackRenderer
```

**Modified files:**

- `tool_panel.py` — ToolAccent, ToolHeaderBar, DiffAffordance; L0–L3 cycling; worker dispatch
- `tool_blocks.py` — remove inline `┊`; fold streaming path into ShellOutputRenderer
- `tool_group.py` — GroupHeader semantic labels; focusable
- `widgets.py` — mount into correct ToolSequence
- `app.py` — handle new messages; TurnPhase wrapping at turn-finalize
- `response_flow.py` — ANSI literal pill; inline fence micro-blocks
- `hermes.tcss` — remove `border-left` from ToolPanel; add v3 component styles
- `theme_manager.py` — verify `.reduced-motion` class; verify `prefers-reduced-motion` detection active
- `perf.py` — register new counters (§8.1)
- `messages.py` — add new message types above

### 4.5 Config flags

Under `config.display.*`. All read at panel-mount time (no hot-reload per panel), except `detail_level_default`.

| Flag | Default | Purpose |
|---|---|---|
| `tool_panel_v3` | `True` | Master switch; `False` = fall back to v2 Phase 1 |
| `tool_panel_v3_renderers` | `True` | Polymorphic body renderers; `False` = always FallbackRenderer |
| `tool_panel_v3_input_section` | `True` | Show InputSection at L2+ |
| `tool_panel_v3_semantic_groups` | `True` | Semantic GroupHeader labels |
| `tool_panel_v3_auto_mini` | `True` | Auto-collapse qualifying SHELL to ToolPanelMini |
| `tool_panel_v3_turn_phases` | `True` | Wrap content in TurnPhase containers (Phase D) |
| `tool_panel_v3_strip_cwd` | `True` | Strip `__HERMES_CWD_*__` tokens |
| `tool_panel_v3_strip_ansi_literals` | `True` | Dim-pill literal escape strings in reasoning |
| `tool_panel_v3_virtualize_search` | `True` | VirtualSearchList when hits > 100 |
| `tool_panel_v3_hover_peek` | `True` | Path hover peek |
| `tool_panel_v3_detail_level_default` | `2` | Default detail level 0–3 (persists per-panel in session dict) |

**Note:** changing `detail_level_default` mid-session affects only newly mounted panels; existing panels retain their current level.

---

## 5. Visual Specification

### 5.1 ToolAccent (gutter rail)

**Purpose:** single authoritative vertical accent bar. Replaces v2's `border-left` AND the `┊` in `ToolHeader.render()`.

```python
class ToolAccent(Widget):
    COMPONENT_CLASSES: ClassVar[set[str]] = {"tool-accent--rail"}
    DEFAULT_CSS = """
    ToolAccent {
        width: 1;
        height: 1fr;
        background: $text-muted 20%;
    }
    """
    # States: pending | streaming | ok | error | warning | muted
    state: reactive[str] = reactive("pending")
    _position: str = "solo"  # solo | first | mid | last

    def watch_state(self, old: str, new: str) -> None:
        if old:
            self.remove_class(f"-{old}")
        self.add_class(f"-{new}")

    def set_position(self, position: Literal["solo","first","mid","last"]) -> None:
        self._position = position
        self.refresh()
```

**TCSS (in hermes.tcss — built-in tokens only):**
```css
ToolAccent.-streaming { background: $accent; }
ToolAccent.-ok        { background: $success; }
ToolAccent.-error     { background: $error; }
ToolAccent.-warning   { background: $warning; }
ToolAccent.-muted     { background: $surface-lighten-1; }
```

**Group continuity — render_line approach:**
Join chars (`├`, `╰`) are rendered via `render_line(y: int) -> Strip` override, not via TCSS borders. TCSS borders don't support custom unicode box-drawing chars. Implementation:

```python
def render_line(self, y: int) -> Strip:
    h = self.size.height
    char = "┃"
    if self._position == "first" and y == 0:   char = "┬"
    if self._position == "mid"   and y == 0:   char = "├"
    if self._position == "last"  and y == h-1: char = "╰"
    style = self.get_component_rich_style("tool-accent--rail")
    return Strip([Segment(char, style)])
```

**When groups collapse:** all member `ToolAccent` widgets are hidden (`display: none`) along with their panels. `GroupHeader`'s own accent rail (a separate `ToolAccent` with `state="muted"`) remains visible.

**Closes:** D4.

### 5.2 ToolHeaderBar (horizontal header row)

**Layout:** single row. ArgSummary is `1fr` (fills remaining space). Chips right-aligned.

```
┃ ▸ terminal  grep -rn "ENABLE_MOUSE" src/    [search]  22L  ▾  1.2s
  └─┘└──────┘└────────────────────────────┘   └──────┘└───┘└─┘└────┘
  gap label   arg-summary (1fr, Python-trunc) pill    LC  ch dur
```

**Truncation:** `ArgSummary` Python-truncates via Rich `Text` — measures `cell_len(arg_string)`, compares to available cols, appends `…`. No `text-overflow` CSS (not a Textual property).

**TCSS (hermes.tcss):**
```css
ToolHeaderBar {
    layout: horizontal;
    height: 1;
    padding: 0 1 0 0;
}
ToolHeaderBar > .tool-header-bar--glyph       { width: 2; }
ToolHeaderBar > .tool-header-bar--label       { min-width: 6; max-width: 14; text-style: bold; }
ToolHeaderBar > .tool-header-bar--arg-summary { width: 1fr; color: $text-muted; }
ToolHeaderBar > .tool-header-bar--pill        { width: auto; margin: 0 1; }
ToolHeaderBar > .tool-header-bar--line-count  { width: 5; text-align: right; color: $text-muted; }
ToolHeaderBar > .tool-header-bar--chevron     { width: 2; text-align: center; color: $text-muted; }
ToolHeaderBar > .tool-header-bar--duration    { width: 6; text-align: right; color: $text-muted; }
```

**Status glyphs:**

| State | Glyph | Color |
|---|---|---|
| pending | `▸` | `$text-muted` |
| streaming | `●` | `$accent` + PulseMixin |
| ok | `✓` | `$success` |
| error | `✗` | `$error` |
| retry | `⟳` | `$warning` |
| timeout | `◔` | `$warning` |

**PulseMixin on single-char glyph:** `StatusGlyph` extends `PulseMixin`. PulseMixin pulses the widget's `opacity` CSS property (0.4 → 1.0 over 500 ms, then back). This works on a 1-cell Static widget containing `●` — the char dims and brightens.

**Uniform chip skeleton (closes D18):** `LineCountChip` always mounted. If `line_count == 0` or `None` at header-render time, render `—L` (dim). Never omitted. `DurationChip` shows `—s` when tool hasn't finished yet.

**LineCountChip overflow:** if `line_count > 99999`, render `>99K` (5 chars, fits the fixed `width: 5`).

**Closes:** D7, D18.

### 5.3 ResultPill

Conditional — **not mounted** when `kind == TEXT` (avoids visual clutter for plain text output).

```python
class ResultPill(Static):
    DEFAULT_CSS = """
    ResultPill { width: auto; height: 1; padding: 0 1; text-style: bold; }
    ResultPill.-code   { background: $accent 20%;  color: $accent; }
    ResultPill.-diff   { background: $warning 20%; color: $warning; }
    ResultPill.-search { background: $primary 20%; color: $primary; }
    ResultPill.-log    { background: $surface-lighten-1; color: $text-muted; }
    ResultPill.-json   { background: $accent 15%;  color: $accent; }
    ResultPill.-table  { background: $primary 15%; color: $primary; }
    ResultPill.-binary { background: $error 20%;   color: $error; }
    ResultPill.-empty  { background: $surface-lighten-1; color: $text-muted; }
    """
    def set_kind(self, kind: ResultKind) -> None:
        """Reactive update: removes old kind class, adds new one."""
        for k in ResultKind:
            self.remove_class(f"-{k.value}")
        self.add_class(f"-{kind.value}")
        self.update(PILL_LABELS[kind])
```

Labels: `code`, `diff`, `search`, `log`, `json`, `table`, `bin`, `empty` (spelled out, not `∅` — some fonts render `∅` as wide char).

When `kind` changes post-classification, pill updates in-place via `set_kind()`. Handled in `ToolPanel.on_renderer_swapped()`.

### 5.4 InputSection

Shown at L2+ only. Hidden at L0/L1.

**Category dispatch:**

| Category | Renders? | Displayed content |
|---|---|---|
| `SHELL` | ✓ | bash-highlighted command |
| `READ` | ✓ | `path[:start-end]` or just `path` |
| `GREP` / `SEARCH` | ✓ | query + root path |
| `WRITE` | ✓ | target path only (content goes in output section) |
| `EDIT` / `PATCH` | ✓ | target path + `N hunks` |
| `EXECUTE_CODE` | ✗ | code IS the body; no separate input box |
| `FETCH` / `HTTP` | ✓ | `METHOD url` |
| Unknown category | ✗ | no input section rendered |

**Rendered form:**
```
  ╭─ input ───────────────────────────────────────
  │  grep -rn "ENABLE_MOUSE" src/
  ╰───────────────────────────────────────────────
```

**TCSS:**
```css
InputSection { padding: 0 0 0 2; margin-bottom: 1; }
InputSection > .section-body { padding: 0 0 0 1; background: $surface-lighten-1 20%; }
```

**Error state:** when `exit_code != 0`, InputSection still renders normally. The error is shown in the output section's `SectionDivider` meta: `╭─ output ───── exit 1 ──`.

**Empty output:** if output is empty AND exit=0, InputSection renders but OutputRenderer → `EmptyStateRenderer` (see §5.6.9).

**Closes:** D3 (with §5.5 SectionDivider).

### 5.5 SectionDivider

Reusable `╭─ title ─── meta ──╮` / `╰──╯` widget.

```python
class SectionDivider(Widget):
    COMPONENT_CLASSES = {"section-divider--title", "section-divider--meta"}

    def __init__(self, title: str = "", meta: str = "",
                 edge: Literal["top","bottom"] = "top") -> None: ...

    def render_line(self, y: int) -> Strip:
        """
        Top: ╭─ {title} ──── {meta} ──╮
        Bottom: ╰──────────────────────╯
        Title left-aligned, meta right-aligned, ─ fill.
        Truncate meta first if space tight (title has priority).
        """
        ...
```

**Width computation:** `render_line` receives full terminal-column width via `self.size.width`. Fill is `─` chars between title and meta. If title + meta > width: truncate meta with `…`. If title alone > width: truncate title. No wrapping.

**Vertical spacing:** SectionDivider has `height: 1`. Margin between InputSection and output divider comes from `InputSection.margin-bottom: 1`.

### 5.6 Body Renderers

**Base class:**

```python
# hermes_cli/tui/body_renderers/base.py

class BodyRenderer(ABC):
    kind: ClassVar[ResultKind]
    supports_streaming: ClassVar[bool] = False  # only ShellOutputRenderer = True

    def __init__(self, payload: ToolPayload, cls_result: ClassificationResult): ...

    @classmethod
    @abstractmethod
    def can_render(cls, cls_result: ClassificationResult, payload: ToolPayload) -> bool:
        """Pure — no side effects. Called on main thread."""
        ...

    @abstractmethod
    def build(self) -> "RenderableType":
        """
        Sync. Returns Rich renderable (Text, Table, Syntax, etc).
        Called in a worker for payloads > 200 lines.
        A CopyableRichLog wrapping widget consumes this.
        """
        ...

    def build_widget(self) -> Widget:
        """
        Override for renderers needing custom Widget subclass (e.g. VirtualSearchList).
        Default: wraps build() in CopyableRichLog.
        Called in worker; result handed to main thread via call_from_thread.
        """
        from hermes_cli.tui.tool_blocks import CopyableRichLog
        rl = CopyableRichLog(highlight=False, markup=False)
        rl.write(self.build())
        return rl

    def refresh_incremental(self, chunk: str) -> None:
        """Hot-path append during streaming. Only ShellOutputRenderer implements this."""
        raise NotImplementedError
```

**Registry:**

```python
# hermes_cli/tui/body_renderers/__init__.py

REGISTRY: list[type[BodyRenderer]] = [
    # Ordered from most-specific to least-specific
    SearchRenderer,
    DiffRenderer,
    JsonRenderer,
    TableRenderer,
    CodeRenderer,
    LogRenderer,
    ShellOutputRenderer,   # fallback for all SHELL; handles streaming
    EmptyStateRenderer,    # for EMPTY kind
    FallbackRenderer,      # unconditional terminator
]

# NOTE: Agent reasoning (Markdown) and final responses are NOT in this REGISTRY.
# They are handled by response_flow.py — a separate pipeline for prose content,
# not tool call output. REGISTRY is exclusively for ToolPanel body rendering.

def pick_renderer(
    cls_result: ClassificationResult,
    payload: ToolPayload,
) -> type[BodyRenderer]:
    """
    Category override: SHELL category ALWAYS uses ShellOutputRenderer,
    regardless of content classification (content may look like JSON/diff
    but came from a shell command).
    Exception: EMPTY still dispatches to EmptyStateRenderer.
    """
    from hermes_cli.tui.tool_category import ToolCategory
    if payload.category == ToolCategory.SHELL and cls_result.kind != ResultKind.EMPTY:
        return ShellOutputRenderer

    # Swap to specialized renderer only when confidence > 0.7 AND kind != TEXT
    if cls_result.confidence > 0.7 and cls_result.kind not in (ResultKind.TEXT, ResultKind.EMPTY):
        for r in REGISTRY:
            if r.can_render(cls_result, payload):
                return r

    # TEXT or low-confidence: use EmptyStateRenderer for EMPTY, else FallbackRenderer
    if cls_result.kind == ResultKind.EMPTY:
        return EmptyStateRenderer
    return FallbackRenderer
```

**Streaming contract:** while `payload.streaming == True`, only `ShellOutputRenderer` is active. `pick_renderer` is not called during streaming; it is called once on `on_tool_call_finished`.

#### 5.6.1 ShellOutputRenderer

- ANSI-preserving via `Text.from_ansi`
- Streaming: `refresh_incremental(chunk)` appends to `CopyableRichLog`
- Post-finalize: runs `_strip_cwd(text)` and updates display

**CWD stripping:**

```python
# Pattern is flexible on hex length (8–32 chars) to tolerate protocol changes
_CWD_RE = re.compile(
    r"__HERMES_CWD_[0-9a-f]{8,32}__(.*?)__HERMES_CWD_[0-9a-f]{8,32}__",
    re.DOTALL,
)

def _strip_cwd(text: str) -> tuple[str, str | None]:
    m = _CWD_RE.search(text)
    if not m:
        return text, None
    cwd = m.group(1).strip()
    return _CWD_RE.sub("", text).rstrip(), cwd
```

Footer when `detected_cwd` is not None: dim line `[cwd: /path/to/dir]` appended to CopyableRichLog after strip.

**Closes:** D1.

#### 5.6.2 SearchRenderer

**Trigger:** `cls_result.kind == ResultKind.SEARCH`.

**Visual design:**
```
src/textual/app.py                                        12 matches
    337 │  self.mouse_over: Widget | None = None
    341 │  self.mouse_captured: Widget | None = None
    349 │  self.mouse_position = Offset(0, 0)

src/textual/_event_broker.py                               4 matches
   1900 │   mouse: bool = True,
   1988 │   mouse: bool = True,
```

No `├─ matched:` annotation per file — redundant when query is visible in header.

- **Path header:** `$accent bold`, right-aligned `N matches`
- **Line number column:** fixed 6 chars, right-aligned, `$text-muted`
- **Separator `│`:** dim, `$surface-lighten-1`
- **Match highlight:** `Text.highlight_regex(pattern, style="bold $warning")` where `pattern` = `cls_result.metadata["query"]` (set by classifier; see §7.2)
- **Per-file collapse:** click path header row or `space` when focused
- **Paths clickable:** emit `PathClicked(path=..., absolute=True)`

**File state persistence:** per-panel only, in-memory, lost on panel collapse/expand. Acceptable: users re-expand if needed.

**Virtualization:** when `hit_count > 100`, mount `VirtualSearchList` (custom Widget subclass with `render_line(y) -> Strip` — NOT `ListView`, which uses `ListItem` children and doesn't virtualize). Only `viewport_height + 20` lines are computed at any time.

**Focus in VirtualSearchList:** `j`/`k` within list moves between files (skips to next/prev path header). `Enter` on a path header expands/collapses that file. `j`/`k` at panel scope (outside list focus) navigates to next/prev ToolPanel.

**Closes:** D2, D10.

#### 5.6.3 DiffRenderer

**Trigger:** `cls_result.kind == ResultKind.DIFF`.

**Visual design:**
```
path/to/file.py                                           +12 −3
── hunk @@ -12,5 +12,8 @@ def foo(): ───────────────────
  | context line
+ | added line (bg $success 10%)
- | removed line (bg $error 10%)
  | context line
```

- Per-file header: `$accent bold`, right-aligned `+N −M`
- Hunk headers: dim, `$text-muted`
- Added: `+` prefix, bg `$success 10%` (high-contrast: `$success 30%`)
- Removed: `−` prefix, bg `$error 10%` (high-contrast: `$error 30%`)
- Context: plain
- Word-diff: `difflib.SequenceMatcher` per added/removed pair; changed tokens `bold underline` (color-blind safe — underline in addition to color)
- Auto-collapse: hunks start collapsed when `total_lines > 40` OR `hunk_count > 3`
- Default DiffAffordance state: **collapsed** (user must press `d` or click to expand)

**Keyboard within focused DiffRenderer (L3):** `j`/`k` = next/prev hunk; `h` = collapse all; `H` = expand all. At L0/L1/L2 (body not sub-focused), `j`/`k` still navigates panels.

**Word-diff state:** word-diff markup is computed once on `build()` and stored in Rich Text. If panel detail level changes, the same Rich Text object is reused — no recomputation.

**Unit:** "≤ 200 lines" threshold in §8.3 refers to **output lines** (not hunk count or chars).

#### 5.6.4 CodeRenderer

**Trigger:** payload fenced with ` ``` ` delimiters OR extension in recognized set.

- `rich.syntax.Syntax(code, lexer, line_numbers=True, theme="monokai")` for dark, `"solarized-light"` for light themes
- Language auto-detected from fence annotation or file extension
- `build()` returns `Syntax` renderable

**Known extensions:** `.py .js .ts .tsx .rs .go .java .c .cpp .h .rb .php .swift .kt .scala .sh .bash .zsh .json .yaml .yml .toml .sql .html .css .md`

#### 5.6.5 LogRenderer

**Trigger:** ≥ 2 lines in first 20 lines matching `_LOG_RE`:
```python
_LOG_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}"
    r"|\b(INFO|WARN(?:ING)?|ERROR|DEBUG|TRACE|FATAL)\b)"
)
```

- Timestamps: dim, right-truncated to 19 chars (`YYYY-MM-DD HH:MM:SS`)
- Level tokens colored: `INFO`→`$primary`, `WARN`→`$warning`, `ERROR`→`$error`, `DEBUG`→`$text-muted`, `TRACE`→`$text-muted`, `FATAL`→`$error bold`
- Toggle timestamps: `t` key (hides/restores timestamp column; line text reflows into vacated space)

#### 5.6.6 JsonRenderer

**Trigger:** `json.loads(text)` succeeds. Due to cost, JSON parsing is ALWAYS done in a worker (not gated on line count):

```python
# In content_classifier.py:
# JSON check runs in worker if payload.line_count > 5 OR len(output_raw) > 500
```

- `rich.pretty.Pretty(data, max_width=..., indent_guides=True)` for initial rendering
- Top-level keys display with `▸` prefix; click or `space` collapses subtree
- Copy-subtree: right-click on a key → context menu with "Copy subtree as JSON"

#### 5.6.7 TableRenderer

**Trigger:** ≥ 3 lines with CONSISTENT column count `C` where `C ≥ 3` (pipe-delimited) or `C ≥ 2` (tab-delimited). Consistency = all rows have `± 0` column variation. This prevents false matches on Python code with bitwise OR or grep's `│` separator.

```python
def _is_table(lines: list[str]) -> bool:
    delim = "|" if sum(1 for l in lines if "|" in l) > sum(1 for l in lines if "\t" in l) else "\t"
    cols = [len(l.split(delim)) for l in lines if l.strip()]
    if not cols: return False
    modal = max(set(cols), key=cols.count)
    if modal < (3 if delim == "|" else 2): return False
    return sum(1 for c in cols if c == modal) / len(cols) >= 0.85  # 85% consistent
```

- `rich.table.Table(box=HORIZONTALS, show_header=True)` if first row looks like header
- Column alignment: numeric columns right-aligned (detect via `all(cell.strip().lstrip("−").replace(".","").isnumeric() for cell in col)`)
- Color-blind: numeric cols get `►` prefix when header absent (disambiguates from text cols)

#### 5.6.8 EmptyStateRenderer (new)

**Trigger:** `cls_result.kind == ResultKind.EMPTY` (output is empty or whitespace-only).

Renders a single dim line: `(no output)` centered in available width. Does not use CopyableRichLog. Height: 1.

#### 5.6.9 FallbackRenderer

Current `CopyableRichLog` passthrough. Unconditional `can_render` = `True`. Terminator of REGISTRY.

**Closes:** D5 (via 5.6.1–5.6.9).

### 5.7 GroupHeader semantic labels

**Algorithm:**

```python
def group_semantic_label(members: list["ToolPanel"]) -> str:
    # Use set to dedup tool names
    labels = sorted({m.tool_name for m in members})
    if len(labels) == 1:
        base = f"{labels[0]}"
        count = len(members)
        return f"{base} × {count}" if count > 1 else base
    joined = "+".join(labels[:3])
    return joined if len(labels) <= 3 else joined + "+…"

def group_path_hint(members: list["ToolPanel"]) -> str | None:
    paths = [m.payload.args.get("path") for m in members if m.payload]
    paths = [p for p in paths if p]
    if not paths: return None
    basenames = {os.path.basename(p) for p in paths}
    return basenames.pop() if len(basenames) == 1 else None
```

**Rendered form examples (after dedup):**
```
▼ patch × 2 · input_widget.py · ● 2.1s
▼ terminal × 3 · ● 21.1s
▼ patch+diff · input_widget.py · ● 1.9s
▼ search+patch+write · ● 3.2s
```

**Layout:** GroupHeader row is width `1fr`. Label truncates at available width, path hint truncates before label.

**GroupHeader focusability:** `can_focus = True`. `j`/`k` from output panel navigation reaches GroupHeader rows. `space`/`Enter` or `g` toggles group collapse.

**Closes:** D12, D13.

### 5.8 TurnPhase containers

**Implemented in Phase D** (not A — DOM restructure risk is too high before B/C are stable).

Three container variants:

| Phase | When | Left rail | Color |
|---|---|---|---|
| `AgentThought` | Streaming reasoning/thinking | 1-cell accent | `$text-muted 30%` (very dim) |
| `ToolSequence` | Contiguous tool panels within a turn | no extra rail (panels own theirs) | — |
| `AgentFinalResponse` | Final markdown turn response | 1-cell accent (conditional; see below) | `$accent 50%` |

**AgentFinalResponse accent conditional:** rail rendered only if response is > 1 line. Single-sentence responses (common for tool summaries) have no rail — avoids visual weight on trivial content.

**Interleaved thought+tool handling:** within a single turn, each contiguous span of the same phase type gets its own container. If agent alternates thought → tool → thought, that produces `[AgentThought][ToolSequence][AgentThought]` — correct.

**Scroll preservation during TurnPhase wrap:** before wrapping, record `output_panel._scroll_y`. After wrap completes (all DOM mutations done), restore `scroll_y` via `output_panel.scroll_to(y, animate=False)`. This prevents jump when MessagePanel finalizes.

**Closes:** D11.

### 5.9 DiffAffordance — connector + reparent

Reparented from loose sibling into `FooterPane` of owning Write/Edit/Patch block:

```python
class DiffAffordance(Widget):
    """Conditional — only mounted when parent tool has diff metadata."""
    DEFAULT_CSS = """
    DiffAffordance {
        layout: horizontal;
        height: 1;
        display: none;           /* hidden until diff metadata available */
    }
    DiffAffordance.-has-diff { display: block; }
    """
    def compose(self) -> ComposeResult:
        yield Static("  ╰→ ", classes="connector")
        yield Static("diff", classes="label")
        yield Static("", classes="added")
        yield Static("", classes="removed")
        yield Static(" ▸", classes="chevron")

    def set_diff(self, added: int, removed: int) -> None:
        self.query_one(".added").update(f"  +{added}" if added else "")
        self.query_one(".removed").update(f"  −{removed}" if removed else "")
        self.add_class("-has-diff")
```

**Initial state:** collapsed (inline diff body hidden). `d` key or click on `▸` toggles `DiffRenderer` expansion below footer. `DiffRenderer` built lazily on first expand.

**Closes:** D14.

### 5.10 ToolPanelMini

**Auto-select criteria** (evaluated at finalize, not mount):
- `category == SHELL`
- `exit_code == 0`
- `line_count <= 3` (populated at finalize)
- `stderr_raw` empty or None

**Rendered form:**
```
┃  cd ~/.hermes/hermes-agent && source venv/bin/activate    0.5s
```

- Single row, `height: 1`
- Shows bash-highlighted truncated command (not bare `$` — tool name visible contextually)
- `ToolAccent` preserved (same state logic as full panel)
- Click or `Enter` → expand to full `ToolPanel` (lazy renderer instantiation on first expand)
- **Mini-mode toast:** shown once per session (first expansion) — `"Mini mode: compact shell output — Enter to expand"` — auto-dismisses after 3 s

**Closes:** D21.

### 5.11 Response flow extensions

#### 5.11.1 Literal ANSI escape handling

Agent reasoning may contain ESCAPED literal strings like `\x1b[?1000h` (as text the model wrote, not actual escape bytes). These look like garbage on screen.

Detection runs on raw text before Rich markdown rendering:

```python
# Matches the LITERAL STRING "\x1b[...m", not the actual escape byte
_LITERAL_ANSI_RE = re.compile(r"\\x1b\[[0-9;?]*[a-zA-Z]")

def _replace_ansi_literal(m: re.Match) -> str:
    seq = m.group(0)[4:]   # strip leading "\x1b"
    # Render as dim bracket notation, e.g. "[?1000h]"
    return f"[dim][{seq}][/dim]"
```

Result: `\x1b[?1000h` → `[?1000h]` rendered dim. Config-gated.

**Closes:** D16.

#### 5.11.2 Inline code fence micro-blocks

Numbered code snippets in reasoning prose (`1 | cd ~/...`) get a mini `CodeFenceWidget` — small bordered block, not merged with paragraph text.

Detection: ≥ 2 consecutive lines matching `^\s*\d{1,3}\s*\|\s+\S` at paragraph start (not mid-sentence). The `\S` requirement prevents false matches on tables where cells might be empty.

```python
class InlineCodeFence(Widget):
    DEFAULT_CSS = """
    InlineCodeFence {
        padding: 0 0 0 2;
        border-left: vkey $text-muted;
        margin: 0 0 1 0;
    }
    """
```

**Closes:** D15.

### 5.12 Scroll indicator (anchored)

```css
/* hermes.tcss */
OutputPanel {
    scrollbar-gutter: stable;
    scrollbar-background: $surface;
    scrollbar-color: $text-muted;
    scrollbar-color-active: $accent;
    scrollbar-color-hover: $accent;
}
```

Reserves gutter column permanently so scrollbar appears/disappears without layout shift.

**Closes:** D19.

### 5.13 L1 preview peek

When `detail_level == 1`:

| Panel state | Preview |
|---|---|
| Streaming | FIRST 3 lines of output + `  ⋯` placeholder |
| Completed, `line_count ≥ 3` | LAST 3 lines of output (result tail) |
| Completed, `line_count < 3` | All lines (nothing to truncate) |
| EMPTY kind | `(no output)` dim |

`⋯` placeholder updates on each `refresh_incremental` (replaces oldest line to maintain 3-line window). On stream completion, smoothly switches to tail view (no animation — atomic replacement).

**L3 visual indicator:** focused panel at L3 shows a subtle `$accent 8%` background tint (`ToolPanel:focus.-l3 { background: $accent 8%; }`). This distinguishes "deep focus" mode from ordinary L2.

**Closes:** D20.

---

## 6. Interaction Model

### 6.1 Keyboard map

**Focus hierarchy:**
- App → HermesInput (default)
- `o` → OutputPanel focus
- `j`/`k` → iterate `ToolPanel` / `GroupHeader` children
- `Enter` / `l` → enter focused panel (L3 mode, sub-focus body)
- Body sub-focus: `j`/`k` acts within renderer (hunk nav for DiffRenderer, file nav for SearchRenderer)
- `Esc` or `h` → exit sub-focus back to panel
- `i` → return focus to HermesInput from anywhere in output

| Key | Action | Scope |
|---|---|---|
| `o` | Focus OutputPanel | App |
| `i` | Focus HermesInput (return from output) | App |
| `j` / `k` | Next / previous panel or GroupHeader | OutputPanel |
| `Enter` / `l` | Enter sub-focus (L3 body) | Focused panel |
| `Esc` / `h` | Exit sub-focus → panel scope | Sub-focused body |
| `space` | Toggle collapse L0 ↔ restore | Focused panel |
| `Enter` (no sub-focus) | Cycle detail level L0→L1→L2→L3→L0 | Focused panel |
| `g` | Toggle group collapse | Focused GroupHeader |
| `G` | Jump to last panel | OutputPanel |
| `gg` | Jump to first panel | OutputPanel |
| `y` | Copy output (clipboard or OSC52) | Focused panel |
| `Y` | Copy input / command | Focused panel |
| `d` | Toggle DiffAffordance expansion | Focused Write/Edit/Patch panel |
| `r` | Emit ToolRerunRequested | Focused panel |
| `/` | Open panel body filter | Focused panel |
| `t` | Toggle timestamp column | Focused log panel, sub-focused |
| `j` / `k` (body sub-focus) | Next/prev hunk (Diff) or next/prev file (Search) | Body sub-focused |
| `h` | Collapse all hunks | Diff panel, any level |
| `H` | Expand all hunks | Diff panel, any level |
| `Esc` (filter active) | Close filter, return focus to panel | Filter mode |
| `Esc` (no filter, body focused) | Exit sub-focus → panel | Sub-focused body |

**Disambiguation for `Enter`:** when panel has no sub-focus, `Enter` cycles detail level. When body is sub-focused, `Enter` expands/collapses the focused item (file group in SearchRenderer, hunk in DiffRenderer). These are disjoint states — no ambiguity.

**Bindings declared on:** `ToolPanel.BINDINGS`, `OutputPanel.BINDINGS`, App-level for `o`/`i`.

### 6.2 Mouse

| Input | Action |
|---|---|
| Click header | Toggle collapse |
| Click chevron | Cycle detail level |
| Shift+click header (focused or any) | Expand/collapse all panels in same group |
| Right-click | Context menu (extended, see §6.4) |
| Hover path token (output or prose) | Peek preview after 300 ms (CountdownMixin) |
| Hover line at L3 | `⋮` copy-row affordance appears; click copies that line |
| Left-click path token | Emit `PathClicked` message |

**Hover path detection:** path tokens are identified by existing `_render_path_label` in `tool_blocks.py`. In body text (OutputRenderer), paths are pre-highlighted at render time with a `"link"` style tag. Hover on a link-styled Segment emits `PathHoverPeek` via `on_mouse_move`.

**Hover debounce:** `CountdownMixin` (already in `hermes_cli/tui/animation.py`) restarts a 300 ms timer on each `on_mouse_move`. Tooltip mounts only on expiry. Path validation via `anyio.to_thread.run_sync(Path(p).is_file)` (async, not blocking main thread) before content fetch.

**Tooltip positioning:** prefer below the path token. If within 8 rows of bottom edge, open above. If terminal < 40 cols, use a full-width overlay instead of inline tooltip.

### 6.3 Detail levels (fully wired)

| Level | Content shown | Visual indicator |
|---|---|---|
| L0 | ToolHeaderBar only | no extra indicator |
| L1 | Header + 3-line preview (§5.13) | `▸` in chevron |
| L2 | Header + InputSection + full OutputRenderer | `▾` in chevron |
| L3 | L2 + ArgsPane + per-line copy + FooterPane | `▾` in chevron + `$accent 8%` bg tint |

State stored in `app._panel_detail_levels: dict[str, int]` keyed by `panel.id`. Default from `config.display.tool_panel_v3_detail_level_default`.

**"Re-render as…":** context menu entry lets user override classifier choice. Submenu lists all registered renderer labels. Choosing one calls `panel.force_renderer(kind)`, bypassing classification (stored in `panel._forced_renderer_kind`).

### 6.4 Context menu extensions

Existing `context_menu.py` gains new entries for ToolPanel context:

- Copy output (raw text)
- Copy command / input
- Copy as plaintext (strip Rich markup)
- Rerun *(greyed out if agent doesn't support)*
- Focus panel
- Expand all in group / Collapse all in group
- Re-render as… → [search | diff | code | log | json | table | text]
- ─────────────
- Open path in editor *(shown when right-click target is a path)*

**Clipboard failure handling:** if both system clipboard and OSC52 fail, show a 3 s toast: `"Copy failed — use mouse select + Shift+drag"`.

---

## 7. Content Pipeline

### 7.1 Lifecycle

```
on_tool_call_started(tool_name, args, category)
  → create ToolPayload(streaming=True, ...)
  → mount ToolPanel (or ToolPanelMini if applicable — see §5.10, but mini
    requires finalized data, so always mount ToolPanel first, convert post-finalize)
  → InputSection populated from args (sync; run before body visible)
  → OutputRenderer = ShellOutputRenderer (streaming mode)
  → ToolAccent.state = "streaming"
  → StatusGlyph pulse starts

on_stream_delta(chunk)
  → shell_renderer.refresh_incremental(chunk)
  → no classification during streaming

on_tool_call_finished(exit_code, stderr)
  → payload = payload.replace(streaming=False, exit_code=..., ...)
  → cwd_strip on output_raw
  → payload.line_count = output_raw.count("\n")
  → check ToolPanelMini criteria → if met: convert panel to mini
  → if line_count > 200: run_worker(classify_content, payload, thread=True)
    else: cls_result = classify_content(payload)  [sync, on main thread]
  → on classify complete (main thread via call_from_thread):
      Renderer = pick_renderer(cls_result, payload)
      if Renderer is not ShellOutputRenderer:
          renderer_swap(current=shell_renderer, next=Renderer)
      ResultPill.set_kind(cls_result.kind)
      ToolAccent.state = "ok" | "error"
      LineCountChip.update(payload.line_count)
      post_message(RendererSwapped)
```

**Worker race:** streaming may still be appending to `ShellOutputRenderer` while the classify worker runs. This is safe because:
1. The classify worker reads `payload.output_raw` (a snapshot taken at `on_tool_call_finished`).
2. `refresh_incremental` still appends to the live `CopyableRichLog` during the race window — acceptable (the worker will swap it out anyway on completion).
3. Worker group `f"classify-{panel.id}"` ensures only one classification per panel at a time. `panel.id` is Textual's unique incremental widget ID — no collision.

### 7.2 Classifier heuristics

```python
# hermes_cli/tui/content_classifier.py

def classify_content(payload: ToolPayload) -> ClassificationResult:
    text = payload.output_raw
    if not text.strip():
        return ClassificationResult(ResultKind.EMPTY, 1.0)

    # Binary: check first 4096 bytes; EXCLUDE all bytes with high bit (valid UTF-8 continuation)
    # Only count ASCII control chars (< 0x20) excluding tab/newline/CR/ESC
    sample = text[:4096].encode("utf-8", errors="replace")
    nonprint = sum(1 for b in sample if b < 0x20 and b not in (0x09, 0x0A, 0x0D, 0x1B))
    if nonprint / max(1, min(4096, len(sample))) > 0.05:
        return ClassificationResult(ResultKind.BINARY, 0.95)

    # Diff: unified diff markers at line start
    if re.search(r"^(---|\+\+\+|@@)", text, re.MULTILINE):
        return ClassificationResult(ResultKind.DIFF, 0.9)

    # Search: ≥ 3 lines with line-number prefix
    # "Consecutive" means ≥ 3 such lines exist in total; file gaps OK
    hits = len(re.findall(r"^\s*\d+[:\-]\s", text, re.MULTILINE))
    # Derive query for SearchRenderer highlight
    query = None
    if payload.args:
        query = payload.args.get("query") or payload.args.get("pattern") or \
                payload.args.get("regex") or payload.args.get("search")
    if hits >= 3:
        return ClassificationResult(
            ResultKind.SEARCH, 0.85,
            {"hit_count": hits, "query": query}
        )

    # JSON: only attempt if size warrants it (avoids false match on tiny {}-shaped output)
    s = text.lstrip()
    if s and s[0] in "{[" and (len(text) > 20 or "\n" in text):
        # JSON parsing always in worker (caller must have used run_worker for large payloads)
        try:
            json.loads(text)
            return ClassificationResult(ResultKind.JSON, 0.95)
        except (json.JSONDecodeError, MemoryError):
            pass

    # Table: consistent column structure (see §5.6.7)
    lines = [l for l in text.splitlines() if l.strip() and not l.startswith("#")]
    if _is_table(lines):
        return ClassificationResult(ResultKind.TABLE, 0.8)

    # Log: level tokens or timestamps
    log_hits = sum(1 for ln in text.splitlines()[:20] if _LOG_RE.search(ln))
    if log_hits >= 2:
        return ClassificationResult(ResultKind.LOG, 0.7)

    # Code: fenced block or file extension match
    if text.startswith("```") or payload.args.get("path", "").endswith(_CODE_EXTS):
        return ClassificationResult(ResultKind.CODE, 0.75)

    return ClassificationResult(ResultKind.TEXT, 1.0)

_LOG_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}"
    r"|\b(INFO|WARN(?:ING)?|ERROR|DEBUG|TRACE|FATAL)\b)"
)
_CODE_EXTS = (".py",".js",".ts",".tsx",".rs",".go",".java",".c",".cpp",
              ".h",".rb",".php",".swift",".kt",".scala",".sh",".bash",
              ".zsh",".json",".yaml",".yml",".toml",".sql",".html",".css",".md")
```

**Classification caching:** LRU cache keyed by `hash(payload.output_raw)`, 32 entries. Prevents re-classification on theme reload or detail-level change. Cache enabled by default; disabled in tests via `classify_content.cache_clear()` in fixtures.

### 7.3 Renderer swap semantics

```
1. Record output_panel._scroll_y (absolute line offset)
2. Build new renderer widget in worker if payload.line_count > 200, else sync
3. Mount new_widget into BodyPane alongside old_widget; new_widget opacity: 0
4. If NOT reduced-motion: animate new_widget opacity 0→1 over 120 ms; then unmount old
   If reduced-motion: unmount old atomically, set new_widget opacity: 1
5. Restore scroll_y via output_panel.scroll_to(y, animate=False)
6. call_from_thread: post_message(RendererSwapped)
```

**"Restore if possible":** if new content is shorter than scroll_y, scroll to max (bottom). This is the defined fallback.

### 7.4 Budget gap for mid-size payloads

Classification for 200–1000 lines: inline (p95 ≤ 10 ms — between the 3 ms / 30 ms budgets). No separate counter needed; `content_classify_ms` covers both ranges. Perf budgets are advisory targets.

---

## 8. Performance Contract

### 8.1 Budgets (p95)

| Operation | Budget | Counter |
|---|---|---|
| ToolPanel mount → first paint | 8 ms | `tool_panel_v3_mount_ms` |
| OutputRenderer attach (any kind) | 16 ms | `output_renderer_attach_ms` |
| classify_content (≤ 200 lines) | 3 ms | `content_classify_ms` |
| classify_content (> 200 lines, worker) | 30 ms | `content_classify_worker_ms` |
| SearchRenderer render 500 hits | 40 ms | `search_render_500_ms` |
| DiffRenderer render 50 hunks | 60 ms | `diff_render_50_hunks_ms` |
| Header state-change re-render | 2 ms | `header_state_ms` |
| ToolAccent color change | 1 ms | `accent_state_ms` |
| Group collapse (20 members) | 25 ms | `group_collapse_ms` |
| Renderer swap (stream → final) | 20 ms | `renderer_swap_ms` |
| Detail level cycle | 5 ms | `detail_level_cycle_ms` |

**Note on unmount cost:** collapsing a panel at L2/L3 hides (not unmounts) children via `display: none`. Full unmount only on group destroy. This keeps unmount cost outside critical paths.

### 8.2 Worker strategy

```python
if payload.line_count > 200 or (cls_result.kind == ResultKind.JSON and len(payload.output_raw) > 500):
    self.run_worker(
        partial(classify_content, payload),
        thread=True,
        exclusive=True,
        group=f"classify-{self.id}",   # self.id is Textual's unique widget int ID
    )
else:
    result = classify_content(payload)  # sync; p95 ≤ 10 ms for mid-size
```

Syntax highlighting in CodeRenderer and bash-highlighting in headers: worker-bound when > 100 lines.

### 8.3 Virtualization

`VirtualSearchList` (custom `Widget` with `render_line`):
- Maintains a `_lines: list[Strip]` buffer
- Only computes strips for `[scroll_y, scroll_y + viewport_height + 20]` range
- Per-file groups mount their header rows always; content rows are included in `_lines` lazily on expand

`DiffRenderer` eager for ≤ 200 output lines; lazy-hunk for > 200 lines (hunk content computed on expand).

### 8.4 Streaming append-only contract

`ShellOutputRenderer.refresh_incremental(chunk)` calls `copyable_rich_log.write(Text.from_ansi(chunk))`. `CopyableRichLog` is confirmed to be `hermes_cli/tui/tool_blocks.py::CopyableRichLog` (NOT Textual's built-in `RichLog`). O(delta) cost per chunk.

---

## 9. Accessibility & Theming

### 9.1 Reduced motion

`.reduced-motion` class applied to app root by `theme_manager.py` when `prefers-reduced-motion` media query fires. **Verify this detection exists in live code before Phase E** — if absent, add detection via `os.environ.get("HERMES_REDUCE_MOTION", "")` as a fallback.

When active:
- All opacity fades → atomic (no intermediate states)
- StatusGlyph pulse → suppressed (glyph stays at full alpha; state still communicated via glyph shape)
- Renderer swap → unmount old, mount new in single tick
- Copy-flash border → instant appear + instant remove after 1.5 s

### 9.2 High contrast

Detection: theme name starts with `high-contrast-` (by convention in `theme_manager.py`).

When active: all `background: $X N%` rules where `N < 30` promote to `N = 30` minimum. Applied via a blanket override rule in `hermes.tcss`:

```css
.high-contrast ResultPill { background: $accent 30%; }
.high-contrast ToolAccent.-ok { background: $success 40%; }
/* ... etc for each low-% rule */
```

Result pill borders rendered in high contrast (normally borderless):
```css
.high-contrast ResultPill { border: solid $accent; }
```

### 9.3 Color-blind palettes

ThemeManager ships `deuteranopia`, `protanopia`, `tritanopia` variants. v3 commitments (all apply regardless of theme):

- State never communicated by color alone — always paired with glyph shape
- Diff add/remove: `+`/`−` prefix in addition to background color
- Search match: `bold` + `underline` in addition to highlight color
- DiffRenderer word-diff: `bold underline` on changed tokens (not just bold)
- TableRenderer numeric columns: `►` prefix indicator when color unavailable

### 9.4 Selection & screen-reader

- `CopyableRichLog` supports mouse-selection drag
- `ToolPanel.ACCESSIBLE_DESCRIPTION = f"{tool_name} {status} {duration}"` for Textual accessibility layer
- Keyboard fully navigable (§6.1) — no mouse-required paths
- Copy flow: `y` → clipboard first, OSC52 second, failure toast third

---

## 10. Rollout Plan

### Phase A — Foundations (2 sessions)

**Scope:** single-source gutter, CWD strip, DiffAffordance reparent.
*(TurnPhase intentionally deferred to Phase D — DOM restructure risk)*

1. `ToolAccent` widget: `watch_state` with add/remove class; `render_line` for join chars; group continuity with `set_position`
2. Remove inline `┊` from `ToolHeader.render()`
3. Remove `border-left` from `ToolPanel` TCSS; replace with `ToolAccent`
4. Wire `ToolAccent` into `ToolPanel` compose
5. GroupHeader accent rail continuity (chain with member ToolAccents)
6. CWD-token strip in `ShellOutputRenderer` (flexible hex length regex)
7. `DiffAffordance` widget inside FooterPane; default collapsed state
8. CWD footer line dim rendering

**Acceptance:**
- [ ] D1: zero `__HERMES_CWD_*__` visible in any shell output
- [ ] D4: exactly one gutter rail per panel (automated visual snapshot)
- [ ] D14: `DiffAffordance` is a child of `FooterPane`, never a DOM sibling
- [ ] GroupHeader accent chains through member accents with correct join chars
- [ ] `test_tool_accent.py` (10 tests: state transitions, render_line chars, group continuity, class management)
- [ ] `test_diff_affordance.py` (6 tests: default hidden, set_diff, expansion toggle, collapsed state)
- [ ] No regression in v2 Phase 1 tests (all 1197 still pass)

**Tests added: ~18**

---

### Phase B — Header + Semantic Grouping (2 sessions)

**Scope:** ToolHeaderBar, ResultPill, GroupHeader semantics, ToolPanelMini.

1. `ToolHeaderBar`: horizontal layout, component classes, narrow-terminal adaptation
2. `StatusGlyph` + PulseMixin integration
3. `ResultPill`: `set_kind()` with add/remove class pattern; not mounted for TEXT
4. `LineCountChip`, `DurationChip` as separate widgets (uniform skeleton, `—L`/`—s` fallbacks)
5. `group_semantic_label()` + `group_path_hint()` helpers (dedup + count)
6. GroupHeader `refresh_stats()` uses semantic label; `can_focus = True`
7. `ToolPanelMini` + auto-select criteria (evaluated at finalize)
8. `content_classifier.py` stub: API + `EMPTY` / `TEXT` only — full classifier in C

**Acceptance:**
- [ ] D7: ResultPill present for all kinds except TEXT
- [ ] D12: no two consecutive group headers have same label
- [ ] D13: group label never equals sole member's tool name (use `× N` form)
- [ ] D18: every header row has `LineCountChip` (shows `—L` before finalize)
- [ ] D21: SHELL+exit0+≤3L+no-stderr mounts as ToolPanelMini
- [ ] Narrow terminal: header degrades correctly at <80/60/40 cols (snapshot test)
- [ ] `test_tool_header_bar.py` (12 tests)
- [ ] `test_result_pill.py` (9 tests: each kind, not-mounted for TEXT, set_kind transitions)
- [ ] `test_group_semantic_label.py` (14 tests: dedup, count, path hint, overflow)
- [ ] `test_tool_panel_mini.py` (8 tests: criteria, expand, lazy renderer, toast once)

**Tests added: ~43**

---

### Phase C — Body Renderers + Classification (3 sessions)

**Scope:** polymorphic rendering pipeline.

1. `BodyRenderer` ABC + `supports_streaming` + REGISTRY + `pick_renderer()`
2. Full `classify_content()` (all heuristics, LRU cache, query extraction)
3. `ShellOutputRenderer` (port existing; CWD strip integration; `refresh_incremental`)
4. `SearchRenderer` (path headers, aligned line-num col, match highlight, VirtualSearchList)
5. `DiffRenderer` (hunks, word-diff with SequenceMatcher, auto-collapse, `h`/`H`)
6. `CodeRenderer` (Pygments via `rich.Syntax`, dark/light theme selection)
7. `LogRenderer` (level colors, timestamp column, `t` toggle)
8. `JsonRenderer` (rich.pretty, collapsible, copy-subtree)
9. `TableRenderer` (consistent-column heuristic, rich.table, color-blind prefix)
10. `EmptyStateRenderer` (dim placeholder)
11. `FallbackRenderer` (CopyableRichLog passthrough)
12. Renderer swap infra (crossfade, scroll preservation)
13. Response flow: ANSI literal pill + inline fence micro-blocks (`InlineCodeFence`)

**Acceptance:**
- [ ] D2: grep output shows path headers, 6-char aligned line-num col, query highlighted
- [ ] D5: each category produces visually distinct, specialized output
- [ ] D10: resize 80→40→80 preserves SearchRenderer column integrity
- [ ] D15: `\d+\s*\|` prose sequences render as `InlineCodeFence`, not inline text
- [ ] D16: `\x1b[...` literal strings in reasoning render as dim pills
- [ ] SHELL category always → ShellOutputRenderer (not overridden by content classifier)
- [ ] EMPTY result → EmptyStateRenderer `(no output)` placeholder
- [ ] Renderer swap: scroll offset preserved within 2 lines (integration test)
- [ ] LRU cache hit rate > 0 in multi-theme-change test
- [ ] `test_content_classifier.py` (24 tests: all kinds, edge cases, dedup, query extraction)
- [ ] `test_body_renderer_*.py` (~7 tests each × 9 renderers = 63)
- [ ] `test_renderer_swap.py` (8 tests: crossfade, scroll, reduced-motion, EMPTY)
- [ ] `test_virtual_search_list.py` (8 tests: render_line, focus, j/k skip, >100 hits)
- [ ] `test_inline_code_fence.py` (5 tests)

**Tests added: ~108**

---

### Phase D — Interaction + Detail Levels + TurnPhase (2 sessions)

**Scope:** keyboard, hover, L0–L3, InputSection, TurnPhase, context menu.

1. `InputSection` widget + category dispatch table
2. `SectionDivider` widget: `render_line`, title-priority truncation
3. L0–L3 cycling: `watch_detail_level`, CSS class per level, L3 bg tint
4. L1 preview: tail-3 / head-3 logic + streaming placeholder
5. Keyboard bindings: full map from §6.1 on `ToolPanel.BINDINGS` + App-level `o`/`i`
6. Mouse: path hover debounce via `CountdownMixin`, tooltip positioning, `PathClicked`
7. Context menu: new entries + "Re-render as…" submenu
8. `TurnPhase` wrapping in `MessagePanel` finalization (with scroll-offset preservation)
9. Focus-follows-selection (L3 sub-focus state machine)
10. ArgsPane wired at L3

**Acceptance:**
- [ ] D3: InputSection visible at L2+ for all applicable categories; absent for EXECUTE_CODE
- [ ] D8/D17: hover on path shows tooltip after 300 ms; tooltip dismisses on move-away
- [ ] D9: `Enter` cycles L0→L1→L2→L3→L0; content density changes visibly at each
- [ ] D11: TurnPhase containers wrap content correctly; scroll preserved after wrap
- [ ] D20: L1 shows 3-line tail preview (or head if streaming)
- [ ] ArgsPane visible at L3, hidden at L0/L1/L2
- [ ] `i` key returns focus to HermesInput from any output location
- [ ] L3 shows `$accent 8%` bg tint; sub-focus `j`/`k` navigates within renderer
- [ ] `test_input_section.py` (12 tests: each category, absent for EXECUTE_CODE, error state)
- [ ] `test_detail_levels.py` (14 tests: cycling, L1 preview, L3 indicator, persistence)
- [ ] `test_keyboard_nav.py` (16 tests: all bindings, sub-focus scoping, `i` return)
- [ ] `test_hover_peek.py` (8 tests: debounce, positioning, async path validation, failure)
- [ ] `test_turn_phase.py` (10 tests: wrapping, scroll preservation, interleaved, accent)
- [ ] `test_context_menu_v3.py` (8 tests: new entries, re-render-as submenu)

**Tests added: ~68**

---

### Phase E — Polish, Perf, Accessibility (1 session)

**Scope:** reduced motion, high contrast, perf instrumentation, scrollbar, stress tests, docs.

1. Reduced-motion audit: every fade/pulse/crossfade gates on `.reduced-motion`
2. Verify `theme_manager.py` emits `.reduced-motion`; add `HERMES_REDUCE_MOTION` env fallback
3. High-contrast audit: promote all `< 30%` opacity backgrounds; add `.high-contrast` rules
4. Color-blind: verify all states have non-color indicator
5. `scrollbar-gutter: stable` + bar styling in hermes.tcss
6. All §8.1 perf counters wired via `perf.py`
7. Stress test harness `test_stress_v3.py` (8 scenarios)
8. Focus ring: `:focus` TCSS on ToolPanel
9. Update `tui-development` SKILL.md + `references/gotchas.md`

**Acceptance:**
- [ ] D6: focus ring visible on focused `ToolPanel` and `ToolPanelMini` in TCSS `:focus`
- [ ] D10 final: resize 80→40→80, SearchRenderer column integrity preserved post-resize
- [ ] D19: scrollbar never causes layout shift (snapshot before/after gutter test)
- [ ] All §8.1 p95 budgets met in stress test S1–S8
- [ ] Reduced-motion: no fades/pulses fire when `.reduced-motion` set (test_reduced_motion.py)
- [ ] `test_perf_budgets.py` (10 slow-marked)
- [ ] `test_reduced_motion.py` (6 tests)
- [ ] `test_scrollbar_anchored.py` (3 tests)
- [ ] `test_accessibility.py` (8 tests: color-blind indicators, focus ring, a11y descriptions)
- [ ] Skill updated; gotchas updated

**Tests added: ~27**

---

### Phase totals

| Phase | Sessions | Tests | D's closed |
|---|---|---|---|
| A | 2 | ~18 | D1, D4, D14 |
| B | 2 | ~43 | D7, D12, D13, D18, D21 |
| C | 3 | ~108 | D2, D5, D10 (partial), D15, D16 |
| D | 2 | ~68 | D3, D8, D9, D11, D17, D20 |
| E | 1 | ~27 | D6, D10 (final), D19 |
| **Total** | **10** | **~264** | **All 21** |

**Cumulative:** 1323 → ~1587. Trim overlapping coverage during implementation. **Final target: 1460–1525** (test counts in phase plans are maxima, not mandates).

---

## 11. Testing Strategy

### 11.1 Categories

| Category | Purpose | Target |
|---|---|---|
| Unit | Widget construction, state transitions, helpers, heuristics | ~120 |
| Integration | Full lifecycle: mount → stream → finalize → swap → interact | ~50 |
| Snapshot | Golden-file rendered output comparison | ~30 |
| Perf | Budget assertions (slow-marked) | ~15 |
| A11y | Reduced motion, high contrast, keyboard-only paths, color-blind | ~25 |

### 11.2 Fixtures

New entries in `tests/tui/conftest.py`:

```python
@pytest.fixture
def make_payload(kind: ResultKind, **kwargs) -> ToolPayload:
    """Build ToolPayload for any ResultKind with sensible defaults."""

@pytest.fixture
def classify_golden() -> dict[str, ClassificationResult]:
    """30 known (input, expected) pairs covering all heuristic branches."""

@pytest.fixture(autouse=True)
def clear_classify_cache():
    """Auto-clears LRU cache between tests for determinism."""
    classify_content.cache_clear()
    yield
    classify_content.cache_clear()

@pytest.fixture
def stress_stream_source(lines: int = 500, rate_ms: int = 10):
    """Async generator yielding line chunks at rate_ms intervals."""
```

### 11.3 Golden files

`tests/tui/golden/tool_panel_v3/`:

- `search_simple.txt`, `search_many_files.txt`, `search_empty.txt`, `search_no_query.txt`
- `diff_single_hunk.txt`, `diff_many_hunks.txt`, `diff_word_level.txt`, `diff_collapsed.txt`
- `code_python.txt`, `code_javascript.txt`, `code_no_lang.txt`
- `log_timestamped.txt`, `log_leveled.txt`, `log_mixed.txt`
- `json_object.txt`, `json_array.txt`, `json_nested.txt`
- `table_pipe.txt`, `table_tsv.txt`, `table_markdown_header.txt`
- `shell_with_cwd.txt` (cwd stripped, footer line present)
- `shell_ansi.txt` (ANSI preserved)
- `binary_detected.txt`
- `empty_state.txt`

Generated/regenerated via `pytest --snapshot-update`. CI fails on drift.

### 11.4 Visual regression

`test_visual_diff_no_regression.py`:

- Render each golden at widths 40, 80, 100, 120
- Compare to `golden/visual/<name>_W<width>.txt`
- Fail on line diff
- Run in both dark and light theme modes

---

## 12. Validation Block

### 12.1 Instrumentation

```python
# hermes_cli/tui/perf.py — add to existing registry

TOOL_PANEL_V3_COUNTERS = [
    "tool_panel_v3_mount_ms",
    "output_renderer_attach_ms",
    "content_classify_ms",
    "content_classify_worker_ms",
    "search_render_500_ms",
    "diff_render_50_hunks_ms",
    "header_state_ms",
    "accent_state_ms",
    "group_collapse_ms",
    "renderer_swap_ms",
    "detail_level_cycle_ms",
    "result_pill_change_count",    # counter, not timer
    "renderer_swap_count",         # counter
    "mini_panel_expansion_count",  # counter
]
# All exposed via /perf slash command with p50/p95/max columns
```

### 12.2 Devtools checks

- `textual console` — watch for `ReactiveError` on accent/state/detail-level watches
- `SHOW_LAYOUT=1` — verify ToolAccent is exactly 1 cell wide; ToolHeaderBar children widths sum to terminal width
- `TEXTUAL=devtools` — live TCSS reload; verify theme swap doesn't flash or lose accent state

### 12.3 Stress scenarios

| # | Scenario | Pass criteria |
|---|---|---|
| S1 | Stream 500 lines shell + resize 80→40→80 mid-stream | 0 frame drops; header stays responsive |
| S2 | Open diff with 200 hunks | First paint < 200 ms; `j`/`k` hunk nav < 33 ms |
| S3 | Grep 2000 hits across 50 files | Mount < 300 ms; scroll at 60 fps; heap < baseline + 30 MB |
| S4 | 10 grouped panels, toggle collapse | Complete < 50 ms; accent rail redraws correctly |
| S5 | Theme reload during streaming | No flash; accent lag < 1 frame (16 ms) |
| S6 | 50 consecutive tool calls | Heap growth < 5 MB from baseline (measured after 5-call warmup) |
| S7 | Rapid stream→final swap 100× | No scroll jump; heap stable |
| S8 | Resize during hover peek | Tooltip reflows or dismisses cleanly; no crash |

All via `pytest -m slow tests/tui/test_stress_v3.py`.

---

## 13. Risks, Deferred Work & Open Questions

### 13.1 Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| Renderer swap scroll jump | Medium | Explicit `scroll_y` capture + restore; integration test |
| Classifier false positives | Medium | Confidence threshold 0.7; SHELL category override; "Re-render as…" context menu escape hatch |
| VirtualSearchList keyboard focus | Medium | Explicit test: `j`/`k` scope, file-level vs panel-level navigation |
| TurnPhase DOM restructure scroll loss | High | Scroll-offset preservation policy in §5.8; test in Phase D |
| Theme reload races renderer swap worker | Low | Worker holds payload snapshot; aborts if panel unmounted (weak ref check) |
| ToolPanelMini surprise | Low | Config-gated; toast first occurrence; expand with single keypress |
| `prefers-reduced-motion` not detected | Medium | Env var fallback `HERMES_REDUCE_MOTION`; Phase E verification |
| TableRenderer false match on grep output | Low | Column-count consistency threshold 85% + `|` vs `│` char differentiation |

### 13.2 Deferred

- **Sticky panel header** (when scrolled past a long output, header stays pinned) — high UX value, complex; separate spec
- **Fold markers in CodeRenderer** — stretch Phase E
- **Per-panel filter `/`** — complex (overlay + async search); separate spec
- **OSC 8 hyperlinks** — terminal matrix varies; fall back to in-app `PathClicked` (already works)
- **Very-large search virtualization (> 10k hits)** — stretch Phase E
- **i18n/locale** — all labels English; no plans to extract
- **Session-persistent detail levels** — cross-session persist requires config file write; intentionally not in v3
- **Rerun UI** — `r` binding stubbed with capability check; rerun protocol is separate agent-side concern

### 13.3 Open questions (resolved in Draft 3)

1. **Word-diff algorithm:** `difflib.SequenceMatcher` (stdlib, no new dep). ✓ Decided.
2. **Rerun semantics:** `r` emits `ToolRerunRequested(panel=...)`, no-op with toast if agent capability absent. ✓ Decided.
3. **Mini expansion animation:** instant (atomic, reduced-motion-aligned). ✓ Decided.
4. **Classification cache:** LRU 32 entries keyed by `hash(output_raw)`. ✓ Decided. Auto-cleared in tests.
5. **Path peek async:** `anyio.to_thread.run_sync(Path(p).is_file)` + 300 ms debounce via CountdownMixin. ✓ Decided.
6. **Focus return from output:** `i` key → refocus HermesInput. ✓ Decided, added to §6.1.
7. **`Esc` behavior clarified:** filter active → close filter, focus stays on panel. No filter, body sub-focused → exit sub-focus to panel scope. No filter, panel-scope → no-op (don't steal Esc from app). ✓ Decided.
8. **AgentFinalResponse accent:** conditional on response > 1 line. ✓ Decided.

---

## 14. Cross-References

**Specs:**
- `/home/xush/.hermes/tui-tool-panel-v2-spec.md` (v2 master; Phase 1 shipped)
- `/home/xush/.hermes/execute-code-block-spec.md`
- `/home/xush/.hermes/tui-response-flow-spec.md`
- `/home/xush/.hermes/overlay-design-spec.md`

**Code anchors:**
- `hermes_cli/tui/tool_panel.py` — v2 Phase 1 (extend for v3)
- `hermes_cli/tui/tool_category.py` — `ToolCategory` enum + `classify_tool()`
- `hermes_cli/tui/tool_blocks.py` — `ToolHeader`, `CopyableRichLog`, streaming blocks
- `hermes_cli/tui/tool_group.py` — `GroupHeader`
- `hermes_cli/tui/response_flow.py` — reasoning/final markdown streaming
- `hermes_cli/tui/perf.py` — `record_timing()`, `counter()`
- `hermes_cli/tui/theme_manager.py` — skin + `.reduced-motion`
- `hermes_cli/tui/animation.py` — `PulseMixin`, `CountdownMixin`
- `hermes_cli/tui/messages.py` — extend with new message types

**Skill docs:**
- `~/.claude/skills/tui-development/SKILL.md` (update after each phase)
- `~/.claude/skills/tui-development/references/gotchas.md`
- `~/.claude/skills/tui-development/references/patterns.md`

---

## 15. Sign-off Checklist

Before starting Phase A:

- [ ] This spec reviewed to 0 issues (per feedback policy)
- [ ] All open questions in §13.3 confirmed closed (all resolved in Draft 3)
- [ ] Golden-file baselines generated for v2 output (for regression comparison)
- [ ] Perf baseline measured for v2 (for budget comparison)
- [ ] `test_tcss_border_tokens_only_builtin` test exists and passes
- [ ] Verify `theme_manager.py` emits `.reduced-motion` class
- [ ] Verify `CopyableRichLog` class name confirmed in `tool_blocks.py`
- [ ] Branch: `feat/tool-panel-v3-phase-a` based on `main`

**When all checked: begin Phase A.**

---

*End of Tool Panel v3 spec, Draft 3 (2026-04-18). All 90 Draft 2 review issues addressed.*
