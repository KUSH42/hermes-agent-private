# Tool Panel v2 — Unified Tool Call Display Architecture

**Status:** Implemented (All 3 phases complete)
**Date:** 2026-04-17
**Completed:** 2026-04-17 — 1304 TUI tests passing (84 new in Phase 3)
**Target branch:** `feat/textual-migration`
**Repo:** `hermes-agent`
**Supersedes-at-merge:** Ad-hoc patches on top of `tool_blocks.py` /
`execute_code_block.py` / `write_file_block.py`. Coexists during migration
(§9).

---

## 0. Reading order

- §1 — what is actually a mess today, with receipts
- §2 — goals and non-goals
- §3 — `ToolPanel` composition contract (the core abstraction)
- §4 — `ToolCategory` taxonomy and per-category defaults
- §5 — `BodyRenderer` strategy (single syntax/formatting pipeline)
- §6 — detail levels L0–L3 (progressive disclosure)
- §7 — `ToolGroup` container (related-tool grouping)
- §8 — keyboard navigation model
- §9 — migration plan (three non-breaking phases)
- §10 — TCSS tokens, COMPONENT_CLASSES, skin hooks
- §11 — Validation block: instrumentation, devtools, stress tests
- §12 — tests
- §13 — impl order + effort
- §14 — risks, rejected alternatives, out-of-scope
- §15 — open questions

---

## 1. Problem — receipts from the current code

The tool-call display has accreted five generations of features (ToolBlock,
StreamingToolBlock, ToolPendingLine [now removed], ExecuteCodeBlock,
WriteFileBlock, OmissionBar, context-menu path actions, diff child gutter).
Each generation shipped fast without reconciling the underlying model. The
result is real: a developer watching a turn sees inconsistent visuals,
inconsistent affordances, and inconsistent information density across tools
that are conceptually siblings.

Concrete deficiencies, each verified against live code:

### 1.1 Three parallel body-render paths

- `ToolBlock._render_body` — `tool_blocks.py:531` — static, writes `Text.from_ansi` with a diff-line intercept.
- `StreamingToolBlock._flush_pending` — `tool_blocks.py:876` — 60fps drain into one `CopyableRichLog`.
- `ExecuteCodeBlock._flush_pending` — `execute_code_block.py:316` — overrides parent to write to `OutputSection` rather than `_body`, duplicating ~40 lines of drain/cap/tail logic.
- `WriteFileBlock._emit_content_line` + `_rehighlight_body` — `write_file_block.py:135,210` — per-line Syntax then full Syntax re-render, a fourth shape.

Four body paths, four cap/tail handling stories, four copy-source contracts.

### 1.2 Syntax highlighting is incoherent

- Terminal stdout: `Text.from_ansi` (raw ANSI)
- Python (execute_code) streaming: per-line Pygments `TerminalTrueColorFormatter` → ANSI → Rich Text
- Python (execute_code) finalized: `rich.Syntax` on lines `[1:]` only (line 0 lives in the header)
- write_file streaming: per-line `rich.Syntax` (one Syntax per line, expensive)
- write_file finalized: one full-body `rich.Syntax`
- Diff: hand-rolled regex in `ToolBlock._render_diff_line`
- Other tools (`read_file`, `patch`, `web_search`, ...): no highlight at all

There is no single entry point that answers "given this tool's output, how is
it rendered?" The answer is spread across five files.

### 1.3 Information hierarchy is scattered

What a developer wants from one tool call, in priority order:

1. What tool, what category, what succeeded
2. Key input (path, command, query)
3. Output (truncated by default)
4. Stats (duration, lines, exit code, +/- for diff)
5. Full input args (rarely — debug only)
6. Raw provider JSON (even rarer)

What the UI surfaces today:

- 1 and 2 fused into the header label; label is silently truncated
- 3 in body, cap-truncated at 200 lines
- 4 in header tail only: either `3.2s`, `12L`, or `+5 -2`. Never all three.
- 5 never shown
- 6 never shown

No structured argument pane exists. Full inputs are only visible via the
model's own output.

### 1.4 Affordance logic is split across three overrides

`_has_affordances` is set in:

- `ToolBlock.__init__:443` based on `line_count > COLLAPSE_THRESHOLD`
- `StreamingToolBlock.on_mount:776` → forced to `False` (no toggle while streaming)
- `StreamingToolBlock.complete:843,846,849` → reset to `True`/default by branch
- `ExecuteCodeBlock._apply_execute_mount_overrides:151` → forced to `True` (always toggle-able)
- `ExecuteCodeBlock.complete:393,400,404` → reset again

Whether a block is clickable to toggle is answered by walking through two
inheritance overrides plus a post-refresh callback that reapplies settings
after the parent `on_mount` overwrites them (see `_apply_execute_mount_overrides`
comment). This is fragile and explicitly documented as such.

### 1.5 Copy contracts are divergent

- `ToolBlock.copy_content` returns `_plain_lines`
- `StreamingToolBlock.copy_content` returns `_all_plain` (bypasses visible cap)
- `ExecuteCodeBlock.copy_content` returns `_code_lines + "\n\n" + _all_plain`
- `WriteFileBlock.copy_content` returns `_content_lines` (no output to merge)

Each subclass re-implements the contract. Context menu "Copy tool output"
works; there is no "copy input args", no "copy full invocation", no single
"copy everything" button that returns a structured blob (e.g. the whole
tool_call as JSON).

### 1.6 No grouping of related tools

A typical turn:

```
read_file  src/a.py
read_file  src/b.py
patch      src/a.py
write_file src/a.py   (diff child)
terminal   pytest -x
```

Renders as five siblings with identical gutter glyphs. The `╰─` connector
only fires for `label == "diff"` and only attaches diffs to the most-recent
file-tool STB (`widgets.py:1020`). There is no visual grouping for:

- Two consecutive `read_file`s on related paths
- A `patch` + its resulting `diff`
- A chain of terminal commands in the same pipeline

Developers read turns top-down looking for cause-and-effect. Flat siblings
force them to reconstruct that structure mentally.

### 1.7 Tool category is implicit

`_FILE_TOOL_NAMES` is the only taxonomic set in the code (`tool_blocks.py:48`).
There is no notion of "shell tools", "search tools", "web tools", "code
tools". Each accent color, icon choice, args-formatter, and result-parser
that wants to vary by tool has to switch on tool_name individually. New
tools silently fall through to the generic StreamingToolBlock path.

### 1.8 Args preview is inconsistent

- `terminal` — header label shows full command (good)
- `execute_code` — header label shows first non-empty code line, syntax-highlighted (good)
- `read_file` / `write_file` / `patch` — header label shows the path (good)
- `web_search` — header label shows `"web_search"` literal (bad)
- `web_extract` — header label shows `"web_extract"` literal (bad)
- `bash` (if added) — header label shows `"bash"` literal (bad)
- Any other tool — header shows tool name, no argument context

The label-as-args-preview story breaks down for every tool whose key
argument isn't a path or a command.

### 1.9 Virtualization gaps

`CopyableRichLog` renders all written lines every frame. The 200-line cap
bounds the worst case, but a single turn with 20 tool calls × 200 visible
lines is 4,000 lines in the DOM all repainting. On a 150-row terminal only
~100 lines are ever on-screen at once. No `render_line` / `ListView` virtualization.

### 1.10 Right-click path actions are non-discoverable

The context menu (spec'd in `tui-tool-block-path-ux-spec.md`) exposes
"Open / Copy path / Open containing folder" for file-tool and diff blocks.
Three problems:

- No keyboard equivalent. Keyboard-first developers never see these.
- No visible cue that right-click has meaning here. No hover state change,
  no corner glyph.
- Actions duplicate rather than complement the body's inline linked paths
  (which do not exist either — see §1.11).

### 1.11 Inline paths in diff bodies are not actionable

`ToolBlock._render_diff_line` (`tool_blocks.py:492`) styles the filename
bold but emits it as a plain Rich Text span. The path is not a link, not
hyperlinked via OSC-8, not clickable, not copyable except via body select.

### 1.12 Error surface is weak

On error:

- Icon turns red (`set_error(True)`)
- Header flashes `--flash-error` for 450ms
- Body still shows whatever stdout/stderr was captured

Missing:

- Exit code badge (`exit 1` chip)
- Structured "last 20 lines of stderr" preview when body is collapsed
- "Retry this call" affordance

### 1.13 Browse-mode count is per-ToolBlock, not per-operation

`_browse_total` increments by 1 for each mounted ToolBlock
(`app.py` `_open_gen_block` / `_open_execute_code_block` / `_open_write_file_block`).
If the user wants to jump to "the previous `patch` call", they have to step
through every `read_file` and `terminal` between.

---

## 2. Goals / non-goals

### 2.1 Goals

- **G1** — one composition contract for every tool-call display
- **G2** — one body-render strategy dispatch (`BodyRenderer`), chosen by `ToolCategory`
- **G3** — progressive disclosure: L0 collapsed → L1 preview → L2 expanded → L3 inspect
- **G4** — structured input args pane (L3) separate from label/body
- **G5** — per-category accent color, glyph, and result parser, all TCSS-driven
- **G6** — `ToolGroup` auto-grouping for related tool calls
- **G7** — keyboard navigation between tool panels, detail-level cycling, action shortcuts
- **G8** — single copy contract: "copy output", "copy full invocation (JSON)", "copy args"
- **G9** — virtualized body rendering for long outputs
- **G10** — error surface: exit code chip, stderr preview, retry affordance
- **G11** — migration is stepwise; each phase ships independently; existing tests keep passing

### 2.2 Non-goals

- Not a rewrite. `StreamingToolBlock`/`ExecuteCodeBlock`/`WriteFileBlock`
  remain; `ToolPanel` wraps them internally.
- Not an agent-loop change. `_on_tool_*` callbacks stay as-is.
- No new dependencies. Rich + Textual 8.x + wcwidth + pygments only.
- No server-side schema change. Tool metadata is introspected client-side.
- No live-editing of tool output. Display only.

---

## 3. `ToolPanel` — core composition contract

### 3.1 Widget

New widget `ToolPanel(Widget)` in `hermes_cli/tui/tool_panel.py`. It owns a
fixed four-section compose tree:

```
ToolPanel
├── ToolHeader         (always visible, height:1)
├── ArgsPane           (display:none by default; height:auto)
├── BodyPane           (display:none by default; height:auto)
└── FooterPane         (display:none by default; height:1)
```

Each child is a named slot. Renderers mount content into slots; slots are
shown or hidden via a single `_detail_level` reactive.

```python
class ToolPanel(Widget):
    COMPONENT_CLASSES = {
        "tool-panel--accent",   # category accent color strip
        "tool-panel--error",    # error state (red border)
        "tool-panel--grouped",  # part of a ToolGroup — suppresses outer gutter
        "tool-panel--focused",  # keyboard focus
    }

    DEFAULT_CSS = """
    ToolPanel { height: auto; layout: vertical; }
    ToolPanel.tool-panel--error { border-left: solid $error-accent; }
    ToolPanel.tool-panel--focused { background: $panel-focus-tint 10%; }
    """

    detail_level: reactive[int] = reactive(1, layout=True)  # 0..3

    def __init__(self, tool_call: ToolCall, **kwargs):
        super().__init__(**kwargs)
        self._tool_call = tool_call
        self._category = classify_tool(tool_call.name)
        self._renderer = BodyRenderer.for_category(self._category)
        self._header = ToolHeader(...)            # existing widget, reused
        self._args_pane = ArgsPane(tool_call)
        self._body_pane = BodyPane(self._renderer)
        self._footer_pane = FooterPane()
```

### 3.2 `ToolCall` dataclass

Normalized input. All lifecycle callbacks hand a `ToolCall` to `ToolPanel`.

```python
@dataclass
class ToolCall:
    idx: int                        # gen-slot index
    tool_call_id: str | None        # filled at tool_start
    name: str                       # "execute_code", "read_file", ...
    args_partial: str = ""          # accumulated JSON text while streaming
    args_final: dict | None = None  # parsed once complete
    started_monotonic: float = 0.0
    completed_monotonic: float | None = None
    is_error: bool = False
    result_preview: str = ""        # first ~240 chars of final output text; populated by cli.py `_on_tool_complete` from `function_result`; used by status-line hover tooltips and history-search snippet. Distinct from L1 preview, which is computed live by `renderer.preview(all_plain, ...)`.
    exit_code: int | None = None    # shell / execute_code
    diff_stats: ToolHeaderStats | None = None
    result_paths: list[str] = field(default_factory=list)  # populated by SearchRenderer.finalize (§7.1 rule 2)
```

`cli.py` fills `ToolCall` fields across `_on_tool_gen_start` →
`_on_tool_gen_args_delta` → `_on_tool_start` → `_on_tool_complete`. The
agent-loop wiring is unchanged; the bridge constructs `ToolCall` once and
mutates fields as chunks arrive.

**Field availability per lifecycle stage** (guarantees for readers at each stage):

| Stage           | name | idx | tool_call_id | args_partial | args_final | started | completed | is_error | result_preview | exit_code | diff_stats |
|-----------------|------|-----|--------------|--------------|------------|---------|-----------|----------|----------------|-----------|------------|
| GEN_START       | maybe* | ✓   | None         | ""           | None       | ✓       | None      | False    | ""             | None      | None       |
| GEN_STREAMING   | ✓    | ✓   | None         | growing      | None       | ✓       | None      | False    | ""             | None      | None       |
| TOOL_START      | ✓    | ✓   | ✓            | final text   | dict\|None | ✓       | None      | False    | ""             | None      | maybe      |
| EXEC_STREAMING  | ✓    | ✓   | ✓            | final text   | dict\|None | ✓       | None      | maybe    | growing        | maybe     | maybe      |
| COMPLETED       | ✓    | ✓   | ✓            | final text   | dict\|None | ✓       | ✓         | final    | final          | maybe     | maybe      |

\*OpenAI streams the tool name in chunks; `name` may be `""` until the
first complete name arrives. Covered by the ordering guarantee in
execute-code-block-spec §6.1. While `name == ""`, `classify_tool("")`
returns `ToolCategory.UNKNOWN` and the panel uses `TextRenderer` +
neutral accent. At the first full name arrival, `ToolPanel` calls
`_reclassify()` which recomputes `_category`, swaps the renderer, and
repaints header glyph + accent. No data is lost because no deltas have
been routed through a renderer yet (args still accumulating into
`args_partial`).

`args_final` is `None` when the provider delivered malformed JSON, or
the tool errored before `tool_start` (interrupt during gen). Consumers
(ArgsPane, Shift+C) MUST handle the None case explicitly; see Q3 and
T-K4b.

`exit_code` is only populated for shell/code categories whose result
parser extracts it; `None` for tools where exit code is meaningless
(search, web, agent).

### 3.3 Why not delete `StreamingToolBlock`?

`StreamingToolBlock` retains the 60fps flush timer, spinner, duration ticker,
OmissionBar mount logic, and `_all_plain` buffer. Rebuilding these inside
`ToolPanel` risks regressions in the 1,040 existing TUI tests. Instead:

- `ToolPanel` delegates body streaming to an internal
  `StreamingToolBlock` instance (or its subclasses) **as the content of
  `BodyPane`**. `BodyPane` is a thin container — one child, the streaming
  block. It is NOT the current `ToolBodyContainer`; the streaming block
  still owns its own `ToolBodyContainer`/`ExecuteCodeBody` as today.
- `ToolHeader` is reused but its `__init__` and `render()` paths grow an
  optional `panel: ToolPanel | None` back-reference so detail-level toggles
  and category accents work correctly (§3.6).

**OmissionBar location:** unchanged from omission-controls-spec. The bar is
a sibling of the RichLog **inside `StreamingToolBlock._body`** (for plain
streaming tools) or **inside `OutputSection`** (for `ExecuteCodeBlock`).
`BodyPane` is one level above — it does not host the OmissionBar directly.
Phase 2 does not move the bar; it remains where it lives today.

**ExecuteCodeBody reconciliation:** `ExecuteCodeBlock` keeps its two-section
body (`CodeSection` + `OutputSection`). In v2, that body is the single
child of `BodyPane`. The `CodeRenderer` (§5.3) is split into two methods to
match: `render_code_line` (writes to `CodeSection`) and
`render_output_line` (writes to `OutputSection`). `finalize_code()` and the
stdout streaming path stay exactly as in `execute_code_block.py` today;
only the per-line formatting is delegated to the renderer (§5.3.1).

This keeps the existing streaming plumbing intact while adding the v2
shell around it.

### 3.4 Section semantics

- **`ToolHeader`** — never hidden. Line 1 of the panel. Always shows
  category glyph, tool-name or primary-arg label, stats tail, status icon.
- **`ArgsPane`** — hidden at L0/L1/L2. Revealed at L3. Contains a
  key/value render of `args_final` (see §5.5). Scrolls if tall.
- **`BodyPane`** — hidden at L0. Shown at L1/L2/L3. Hosts the existing
  streaming block (or static ToolBlock); visible height varies with level.
- **`FooterPane`** — shown when there is a footer-worthy event: non-zero
  exit code, clipped output, grouping hint, retry link. Height:1.

### 3.5 `detail_level` semantics

`ToolPanel.detail_level` reactive drives DOM visibility. See §6 for the
full table.

### 3.6 `ToolHeader` back-reference

`ToolHeader.__init__` gains optional `panel: ToolPanel | None = None`. The
header uses it to:

- Pull category accent color via `panel._category` →
  `_CATEGORY_DEFAULTS[panel._category].accent_var` (the `accent_var`
  field on `CategoryDefaults`, not `accent_css_var` — single
  authoritative name)
- Read detail level for tail rendering (e.g. show inspect-glyph at L3)
- Route `on_click` up to `panel.cycle_detail()` rather than the current
  `parent.toggle()`

When `panel is None` (legacy path during migration), existing behavior is
preserved — this is how Phase 1 ships without breaking tests.

---

## 4. `ToolCategory` — taxonomy

### 4.1 Enum + registry

`hermes_cli/tui/tool_category.py`:

```python
class ToolCategory(Enum):
    FILE    = "file"      # read_file, write_file, create_file, patch, view, edit_file
    SHELL   = "shell"     # terminal, bash
    CODE    = "code"      # execute_code
    SEARCH  = "search"    # web_search, grep, glob
    WEB     = "web"       # web_extract, fetch, http
    AGENT   = "agent"     # think, plan, delegate, subagent
    UNKNOWN = "unknown"
```

Registration lives in one module-level dict keyed by tool name:

```python
_TOOL_CATEGORY: dict[str, ToolCategory] = {
    "read_file":         ToolCategory.FILE,
    "write_file":        ToolCategory.FILE,
    "create_file":       ToolCategory.FILE,
    "edit_file":         ToolCategory.FILE,
    "str_replace_editor":ToolCategory.FILE,
    "patch":             ToolCategory.FILE,
    "view":              ToolCategory.FILE,
    "terminal":          ToolCategory.SHELL,
    "bash":              ToolCategory.SHELL,
    "execute_code":      ToolCategory.CODE,
    "web_search":        ToolCategory.SEARCH,
    "grep":              ToolCategory.SEARCH,
    "glob":              ToolCategory.SEARCH,
    "web_extract":       ToolCategory.WEB,
    "fetch":             ToolCategory.WEB,
    "http":              ToolCategory.WEB,
    "think":             ToolCategory.AGENT,
    "plan":              ToolCategory.AGENT,
    "delegate":          ToolCategory.AGENT,
}

def classify_tool(name: str) -> ToolCategory:
    return _TOOL_CATEGORY.get(name, ToolCategory.UNKNOWN)
```

Unknown tools fall back to the generic StreamingToolBlock flow with a neutral
accent. No bespoke icon.

### 4.2 Per-category defaults

Each category binds a small config blob:

```python
@dataclass(frozen=True, slots=True)
class CategoryDefaults:
    accent_var: str           # $ TCSS variable name (w/o $) for accent
    glyph_var: str            # $var for nerd-font glyph
    ascii_fallback: str       # single-char ASCII fallback
    args_formatter: str       # args_preview method name (§5.5)
    result_parser: str        # result parser name (§5.6)
    default_detail: int       # default initial detail level, 0-3
    default_collapsed_lines: int  # threshold for auto-collapse

_CATEGORY_DEFAULTS: dict[ToolCategory, CategoryDefaults] = {
    ToolCategory.FILE:   CategoryDefaults("tool-file-accent",   "tool-glyph-file",   "F", "file_args",   "file_result",   1, 3),
    ToolCategory.SHELL:  CategoryDefaults("tool-shell-accent",  "tool-glyph-shell",  "$", "shell_args",  "shell_result",  1, 3),
    ToolCategory.CODE:   CategoryDefaults("tool-code-accent",   "tool-glyph-code",   "P", "code_args",   "code_result",   2, 3),
    ToolCategory.SEARCH: CategoryDefaults("tool-search-accent", "tool-glyph-search", "?", "search_args", "search_result", 1, 6),
    ToolCategory.WEB:    CategoryDefaults("tool-web-accent",    "tool-glyph-web",    "@", "web_args",    "web_result",    1, 6),
    ToolCategory.AGENT:  CategoryDefaults("tool-agent-accent",  "tool-glyph-agent",  "*", "agent_args",  "agent_result",  0, 1),
    ToolCategory.UNKNOWN:CategoryDefaults("tool-unknown-accent","tool-glyph-unknown","?", "generic_args","generic_result",1, 3),
}
```

`accent_var` and `glyph_var` are declared in `hermes.tcss` (§10). Skin
files override them to re-theme whole categories at once.

### 4.3 Accent rendering

`ToolHeader` uses the accent in two ways:

- A 1-cell vertical accent bar replaces the current dim `┊` gutter for
  panels with known category. Focused panel: `┃` in accent color.
  Unknown category: dim `┊` (current behavior).
- Tail stats adopt accent color when category == diff-producing
  (`file`+patch, `shell`+grep output).

This is a pure render-path change inside `ToolHeader.render()`; no new
widget needed.

---

## 5. `BodyRenderer` — single syntax/formatting dispatch

### 5.1 Interface

```python
class BodyRenderer:
    """Base class. Concrete renderers subclass this.

    Not a `Protocol` — using a concrete base lets us supply a no-op
    default for `extract_sidecar` (§7.1) and a shared cache for
    `for_category` (§5.2). Subclasses override the three primary
    methods; `extract_sidecar` is optional and only SearchRenderer
    overrides it in v2.
    """

    def render_stream_line(self, raw: str, plain: str) -> ConsoleRenderable:
        raise NotImplementedError
    def finalize(self, all_plain: list[str]) -> ConsoleRenderable | None:
        """Optional pass: replace per-line stream content with a single
        canonical renderable (e.g. rich.Syntax for code). Called at tool_complete.
        Return None to skip finalize (shell-style ANSI passthrough).

        Enqueueing: `BodyPane` never calls `finalize` directly. Instead it
        posts a closure `lambda: self._apply_finalize(renderer.finalize(...))`
        to the module-level `finalize_queue` (§14.1). The queue drains one
        closure per frame on the event loop. Renderer authors do NOT
        handle async directly — `finalize` is a synchronous function.
        The queue handles serialization and backpressure.
        """
        return None

    def extract_sidecar(self, tool_call: "ToolCall", all_plain: list[str]) -> None:
        """Optional post-finalize hook for per-tool sidecar data.

        Default: no-op. Override only when the renderer needs to mutate
        `ToolCall` after finalize (SearchRenderer populates
        `result_paths`; no other renderer overrides this in v2). Runs
        on the event loop immediately after `finalize`'s closure drains
        from the finalize_queue, and before the `BodyPane` notifies
        listeners of finalize-complete.
        """
        return
    def preview(self, all_plain: list[str], max_lines: int) -> ConsoleRenderable:
        """Compact preview for L1 detail. Typically last N lines, dimmed.

        Performance contract (tiered):
        - Target: < 4 ms (1/4 of a 60fps frame). Operates within budget.
        - Warning threshold: > 4 ms. `perf.record("preview_slow",
          dt_ms, tool=...)` fires for every call over budget. No UX
          change; used for dashboards.
        - Fallback threshold: > 16 ms (one full frame). The call's
          output is still used this time, but the panel is tagged with
          `_preview_fallback = True`. All subsequent preview requests
          on this panel bypass the renderer and use
          `TextRenderer.preview` (last N lines dim) for the panel's
          remaining lifetime. A one-time console warning logs.

        Must not perform I/O, network calls, or spawn threads. Must not
        call `rich.Syntax` (too slow for preview — use per-line
        lightweight styling).
        """
```

### 5.2 Registry + factory

```python
_RENDERERS: dict[ToolCategory, type[BodyRenderer]] = {
    ToolCategory.FILE:    FileRenderer,
    ToolCategory.SHELL:   ShellRenderer,
    ToolCategory.CODE:    CodeRenderer,
    ToolCategory.SEARCH:  SearchRenderer,
    ToolCategory.WEB:     WebRenderer,
    ToolCategory.AGENT:   AgentRenderer,
    ToolCategory.UNKNOWN: TextRenderer,
}

# Factory + cache methods live on the BodyRenderer base class defined
# in §5.1. Shown here as a patch for locality:
#
#     class BodyRenderer:  # (defined in §5.1)
#         _CACHE: dict[ToolCategory, "BodyRenderer"] = {}
#
#         @classmethod
#         def for_category(cls, category: ToolCategory) -> "BodyRenderer":
#             """Return a stateless singleton renderer for the category.
#
#             Renderers are stateless — per-panel state lives on the
#             ToolCall and the streaming block. One instance per
#             category is reused across all ToolPanels.
#             """
#             if category not in cls._CACHE:
#                 cls._CACHE[category] = _RENDERERS[category]()
#             return cls._CACHE[category]
```

### 5.3 Seven initial implementations

**`ShellRenderer`** — current terminal/stdout behavior:

- `render_stream_line`: `Text.from_ansi(raw)`
- `finalize`: None (ANSI passthrough)
- `preview`: last `max_lines` lines of `all_plain`, joined, dim style

**`CodeRenderer`** — execute_code behavior, extracted from
`ExecuteCodeBlock`:

- `render_stream_line`: per-line Pygments via `_highlight_line`, `Text.from_ansi` wrap
- `finalize`: `rich.Syntax(all, lexer="python", line_numbers=False)` when content > 1 line
- `preview`: first non-empty code line, syntax-highlighted

**`FileRenderer`** — dispatches on sub-operation:

- For `read_file` results → extension-driven `rich.Syntax` with line numbers
- For `patch` / `diff` → diff-aware rendering (reuse `_render_diff_line`)
- For `write_file` / `create_file` → `WriteFileBlock`-style per-line Syntax, re-highlight on finalize

**`SearchRenderer`** — formats web_search / grep results:

- `render_stream_line`: plain
- `finalize`: builds a structured list — for web_search, `{title}\n  {url}\n  {snippet}` with bold title, dim url, wrapped snippet. For grep, `{file}:{line}: {content}` with dim file, bold line.
- `preview`: first 3 formatted entries

**`TextRenderer`** — fallback:

- `render_stream_line`: `Text.from_ansi(raw)` (keep ANSI if present)
- `finalize`: None
- `preview`: last `max_lines`

**`AgentRenderer`** — used by think/plan/delegate:

- `render_stream_line`: markdown via ResponseFlow sub-renderer if available, else plain
- `finalize`: None
- `preview`: first line, italic

**`WebRenderer`** — used by web_extract / fetch / http:

- `render_stream_line`: `Text.from_ansi(raw)` (plain ANSI, typically no ANSI in fetched content)
- `finalize`: for fetched HTML/text: builds a compact header
  `"{content_type}  {size_human}  ·  {truncation_note}"` as a dim Text,
  followed by the first `max_lines=40` lines of the body. Larger
  payloads are pre-truncated by the tool; the renderer does not
  re-truncate. For JSON: pretty-prints with `rich.json.JSON` into a
  `rich.Syntax("json", ...)` renderable.
- `preview`: first 3 non-empty lines, dim.

### 5.3.1 `CodeRenderer` two-method split for execute_code

`CodeRenderer` is the only renderer that targets two sibling sections
inside one body. Interface:

```python
class CodeRenderer(BodyRenderer):
    def render_code_line(self, raw: str, plain: str) -> ConsoleRenderable:
        """Python line → per-line Pygments (used during GEN_STREAMING)."""
    def render_output_line(self, raw: str, plain: str) -> ConsoleRenderable:
        """Stdout line → Text.from_ansi (used during EXEC_STREAMING)."""
    def finalize_code(self, code: str) -> ConsoleRenderable | None:
        """Full-body rich.Syntax for CodeSection at TOOL_START."""
    # No output finalize — stdout is ANSI and stays as-streamed.
```

`ExecuteCodeBlock._emit_code_line` calls `render_code_line`,
`_flush_pending` calls `render_output_line`, `finalize_code` calls
`finalize_code`. Everything else in `execute_code_block.py` (the
state machine, pacer, extractor, cursor) is untouched.

**Protocol conformance:** `CodeRenderer` also implements the base
`BodyRenderer` protocol (`render_stream_line`, `finalize`, `preview`)
for generic ToolPanel consumption. The protocol methods delegate
internally: `render_stream_line` → `render_output_line` (the
streaming body is stdout at runtime, never code lines — code streams
to CodeSection via the specialized method). `finalize` returns `None`
(output is ANSI stdout, no canonical replacement). `preview` returns
last 3 output lines. The `finalize_code` / `render_code_line` pair is
a superset interface used only by `ExecuteCodeBlock`.

For the other six categories, `BodyRenderer` exposes only
`render_stream_line` / `finalize` / `preview` (§5.1) — one body section,
one renderer code path.

### 5.4 Migration of existing highlight paths

The four existing highlight paths (§1.2) collapse to three renderers:

| Old location | New home |
|---|---|
| `ExecuteCodeBlock._highlight_line` + `finalize_code`    | `CodeRenderer` |
| `WriteFileBlock._emit_content_line` + `_rehighlight_body`| `FileRenderer` (write_file branch) |
| `ToolBlock._render_diff_line`                            | `FileRenderer` (diff branch) |
| `StreamingToolBlock._flush_pending`'s `Text.from_ansi`   | `ShellRenderer` / `TextRenderer` |

`ExecuteCodeBlock` and `WriteFileBlock` become thin subclasses whose only
remaining role is owning streaming state machinery (pacer, extractor,
cursor). Their body-render code is deleted.

### 5.5 Args formatters

Module-level pure functions (`hermes_cli/tui/tool_args_format.py`) keyed by
category default. Each returns a list of `(label_text, value_rich)` tuples
for the ArgsPane to render.

Example formatters:

```python
def file_args(args: dict) -> list[tuple[str, Text]]:
    rows = []
    if "path" in args:
        rows.append(("path", _style_path(args["path"])))
    if "line_range" in args:
        rows.append(("range", Text(str(args["line_range"]))))
    if "content" in args and len(args["content"]) > 80:
        rows.append(("content", Text(f"{len(args['content'])} chars", style="dim")))
    return rows

def shell_args(args: dict) -> list[tuple[str, Text]]:
    rows = [("command", Text(args.get("command", ""), style="bold"))]
    if args.get("cwd"):
        rows.append(("cwd", _style_path(args["cwd"])))
    if args.get("timeout"):
        rows.append(("timeout", Text(f"{args['timeout']}s", style="dim")))
    return rows

def code_args(args: dict) -> list[tuple[str, Text]]:
    code = args.get("code", "")
    return [("code", Text(f"{code.count(chr(10)) + 1} lines", style="dim"))]

def search_args(args: dict) -> list[tuple[str, Text]]:
    return [("query", Text(args.get("query", args.get("pattern", "")), style="italic"))]

def web_args(args: dict) -> list[tuple[str, Text]]:
    return [("url", _style_path(args.get("url", "")))]
```

`ArgsPane` consumes these and renders a two-column aligned view.

### 5.5.1 `ArgsPane` responsive layout + large-args handling

`ArgsPane.on_resize` watches `size.width` and swaps between two layouts
by toggling CSS classes:

- `width >= 80`: `.wide` class — two-column grid, key column
  `min-width: 10` + `1fr` value
- `width < 80`: `.narrow` class — single-column inline `key: value` rows,
  key bold

TCSS:

```tcss
ArgsPane.narrow > .args-row { layout: horizontal; }
ArgsPane.narrow .args-pane--key  { width: auto; padding-right: 1; }
ArgsPane.wide   > .args-row { grid-size: 2 1; grid-columns: 10 1fr; }
```

**Large-args handling:**

- Each formatter's value is capped at 2 KB of rendered text. Beyond
  that, the formatter must emit a placeholder (e.g., `code_args` already
  does this with `"N lines"`). For `shell_args` commands > 2 KB, the
  command is truncated to 1800 chars with a `" … (+K chars)"` suffix.
- `ArgsPane` itself has `max-height: 20` (rows); beyond that it scrolls
  internally. `overflow-y: auto` applied via TCSS. A wide JSON blob
  does not blow out the layout.
- Tests T-A7, T-A8 cover the responsive class swap. Cap / scroll
  behavior is covered by `test_tool_args_format.py::test_cap_and_scroll`.

### 5.6 Result parsers

Module-level functions keyed by category default. Each takes `function_result: str`
(the raw tool-output string as the agent sees it) and returns a
`ResultSummary`:

```python
@dataclass
class ResultSummary:
    exit_code: int | None = None       # shell/code: exit code
    stat_badges: list[str] = field(default_factory=list)  # right-side chips
    stderr_tail: str = ""              # used by FooterPane on error
    retry_hint: str | None = None      # user-facing, e.g. "  ↻ Retry with --verbose"
    is_error: bool = False             # derived: exit_code not in (None, 0) OR tool raised
```

`FooterPane` renders `exit_code`, `stat_badges`, `stderr_tail`, `retry_hint`
based on this summary.

**`stat_badges` format:** each badge is a single non-whitespace token.
Valid shapes recognized by the style dispatch + group rollup:

- `+N` / `-N` — additions / deletions. Regex: `^[+-]\d+$`
- HTTP status: `^\d{3} [A-Z]+$` (e.g., `"200 OK"`)
- Size: `^\d+(?:\.\d+)?(?:[KMGT])?B$` (e.g., `"320kB"`, `"1.5MB"`)
- Count: `^\d+ (?:files?|lines?|rows?|matches?)$`
- Free-text fallback: any other string renders as dim badge, ignored by
  group rollup.

Result parsers (§5.6) are the sole producers of `stat_badges`. Each
parser validates its output against the regexes above; a test in
`tests/tui/test_tool_result_parse.py` rejects badges that don't match
any known shape (prevents parsers from inventing unrecognized formats).

Group rollup (§7.3) scans only `+N`/`-N` badges; everything else is
ignored for aggregate totals. This is intentional — summing HTTP status
codes is meaningless.

### 5.7 `FooterPane` rendering

Single-line layout by default (`height: 1`), grid-aligned:

```
 [exit 1]  +12 -4  320kB  ·  stderr: permission denied            ↻ Retry
 └chip┘   └─ stat_badges ─┘   └── stderr_tail (dim, 1 line) ──┘   └hint┘
```

- `exit_code` renders as a chip `[exit N]` in `$error-accent` when
  `exit_code not in (None, 0)`. Styled via
  `footer--exit-chip`.
- `stat_badges` is `list[str]`, rendered as a dim-separated sequence
  `"  ".join(badges)` with each badge wrapped in `Text(badge, style=...)`
  where the style is chosen by badge content: `+N` / `-N` use
  diff colors; size strings (`320kB`) use `$text-muted`; HTTP codes
  use `$info` for 2xx / `$error-accent` for 4xx/5xx. Styled via
  `footer--badge`.
- `stderr_tail` truncates to the terminal width; only one line ever.
  On `size.width < 60`, `stderr_tail` is hidden to save room for chip +
  badges. Styled via `footer--badge` (dim).
- `retry_hint` is right-flushed via a `1fr` spacer; click posts
  `RetryRequested(tool_call_id)` message. Styled via
  `footer--retry-hint`, `$accent` color, underlined.

When `stderr_tail` is multi-line it is truncated to first 80 chars of
the last non-empty line. Full stderr is available via Shift+C or L3
ArgsPane (args tab of the tool result). No stderr scrollback lives in
the footer.

FooterPane `on_resize` toggles `.compact` class when `size.width < 60` to
hide `stderr_tail`. TCSS:

```tcss
FooterPane { layout: horizontal; height: 1; }
FooterPane > .footer--exit-chip   { width: auto; padding: 0 1; background: $error-accent 20%; }
FooterPane > .footer--badge       { width: auto; padding-right: 1; }
FooterPane > .footer--spacer      { width: 1fr; }
FooterPane > .footer--retry-hint  { width: auto; color: $accent; text-style: underline; }
FooterPane.compact > .footer--stderr { display: none; }
```

---

## 6. Detail levels — progressive disclosure

### 6.1 The four levels

| Level | Header | ArgsPane | BodyPane | FooterPane | Typical use |
|-------|--------|----------|----------|------------|-------------|
| **L0** | shown, with `▸` | hidden | hidden | hidden | noisy tool in a long turn |
| **L1** | shown, with `▾` | hidden | preview only (3 dim lines tail) | footer shown if exit≠0 or badges | default for large outputs |
| **L2** | shown, with `▾` | hidden | full (capped by OmissionBar) | footer shown if present | default for small outputs |
| **L3** | shown, with `▾▾` | shown | full | shown (always) | inspection / debugging |

### 6.2 Defaults on mount

The reactive declaration `detail_level: reactive[int] = reactive(1, ...)`
sets the compile-time default to L1. The actual starting level is
assigned in `ToolPanel.on_mount()` (NOT in `__init__`, because
`_category` is finalized and the body line count may be nonzero at
mount for static `ToolBlock`s):

```python
def on_mount(self) -> None:
    defaults = _CATEGORY_DEFAULTS[self._category]
    total_lines = self._body_line_count()  # usually 0 at mount
    if total_lines == 0 or total_lines <= defaults.default_collapsed_lines:
        initial = max(defaults.default_detail, 2)   # at least L2 when small
    else:
        initial = defaults.default_detail
    # Clamp to 0..3
    self.detail_level = max(0, min(3, initial))
```

For streaming blocks, `total_lines` is 0 at mount, so initial is
`max(default_detail, 2)` — they start at L2 (expanded). At
`_apply_complete_auto_level` (§6.4), the level is re-evaluated once
content has arrived. This matches the current "expanded during
streaming, collapsed on complete if > 3 lines" heuristic for
SHELL/CODE with `default_collapsed_lines = 3`.

AGENT panels (default `default_detail = 0`) start at L2 while
streaming like everything else. `_apply_complete_auto_level` always
picks between L1 and L2 (see §6.4 code); L0 is reachable only via a
user action (click, `D` cycle, or `0` key). The `default_detail = 0`
declaration on AGENT signals "if user has no preference, prefer to
hide these after completion" — implemented by the category's
`default_collapsed_lines = 1`, which causes any agent output > 1 line
to auto-collapse to L1 at completion.

The `reactive(1, ...)` compile-time default is never user-visible —
`on_mount` fires before the first render.

### 6.3 Cycling

- **Left click on header:**
  - From L2 → L1, and from L1 → L2 (primary toggle)
  - From L0 → L1 (reveal — covers AGENT category's default and any
    panel whose `default_detail == 0`; resolves Q7)
  - From L3 → L2 (leave inspect)
- `D` keybind (when a ToolPanel is focused): `L1 → L2 → L3 → L1` cycle;
  at L0, `D` jumps to L1 first (joins the cycle).
- `Shift+D`: reverse (`L3 → L2 → L1 → L0`); at L0, stays.
- `0`/`1`/`2`/`3`: jump directly to that level
- Right click → Context menu: "Collapse / Preview / Expand / Inspect"
  entries with radio-style check

### 6.4 User override persistence

If the user explicitly sets a level via keyboard or click, a flag
`_user_detail_override: bool` is set. Once set, completion-time auto-level
logic no longer overrides. Matches the current `_user_toggled` pattern in
`ExecuteCodeBlock.toggle`.

Completion flow (in `watch_agent_running(False)` downstream, or
`complete()` on the streaming block):

```python
def _apply_complete_auto_level(self) -> None:
    if self._user_detail_override:
        return  # respect user's manual choice
    total = self._body_line_count()
    if total > _CATEGORY_DEFAULTS[self._category].default_collapsed_lines:
        self.detail_level = 1   # preview
    else:
        self.detail_level = 2   # full

def _body_line_count(self) -> int:
    """Return total body lines for collapse-threshold comparison.

    - For StreamingToolBlock subclasses: returns `block._total_received`
      (stdout line count) + `len(block._code_lines)` for ExecuteCodeBlock.
    - For static ToolBlock: returns `len(block._plain_lines)`.
    - For WriteFileBlock: returns `block._content_line_count`.
    Dispatched via a thin adapter method `_streaming_line_count()` on
    each block subclass; ToolPanel does not branch on class.
    """
```

Test T-D10 (§12.1) verifies the full sequence: user jumps to L2 at
stream time → override flag set → completion would normally collapse to
L1 (over threshold) → panel stays at L2.

**Error + override interaction:** A tool completing with
`is_error=True` runs `_apply_complete_auto_level` per the rule above,
i.e. override wins. Exception: if the user's override was L0 (fully
collapsed) AND the tool errored, `_apply_complete_auto_level` promotes
to L1 so the user sees the footer's exit chip and stderr tail. This is
the single auto-promotion; no other path overrides user choice. Rule:

```python
if self._user_detail_override:
    if result_summary.is_error and self.detail_level == 0:
        self.detail_level = 1
    return
# ...normal completion auto-level logic
```

Test T-D10b covers the L0 → L1 error promotion. Test T-D10c covers
L1/L2/L3 override surviving error completion unchanged.

### 6.5 Level watcher

```python
def watch_detail_level(self, old: int, new: int) -> None:
    self._args_pane.styles.display = "block" if new == 3 else "none"
    self._body_pane.styles.display = "none" if new == 0 else "block"
    self._body_pane.set_mode("preview" if new == 1 else "full")
    self._footer_pane.styles.display = "block" if self._should_show_footer(new) else "none"
    self._header.update_toggle_glyph(new)
```

`_should_show_footer(new)` is True when ANY of:

- `new == 3` (inspect mode unconditionally shows footer, even if
  empty — at L3 the pane is always reserved), OR
- `new >= 1` AND `result_summary.exit_code not in (None, 0)`, OR
- `new >= 1` AND output was clipped (`_total_received > _VISIBLE_CAP`), OR
- `new >= 1` AND `result_summary.retry_hint` is not None.

Group state does not affect child footer visibility. Group-level badges
are rendered on `GroupHeader` (§7.3), not on any child's footer. A
collapsed `ToolGroup` (group itself at L0) still propagates its children's
individual footer rules; when the group body is `display: none` those
footers are simply not visible regardless.

L0 never shows footer (body is hidden; footer would be orphaned).

### 6.6 Preview mode for `BodyPane`

`BodyPane.set_mode(mode: str)` toggles between two **visibility** paths.
The streaming block is always mounted; preview mode only hides it and
mounts a lightweight `Static` sibling with the renderer's preview output.

- `"full"`: the streaming block's `display: block`; any preview Static is
  `display: none`.
- `"preview"`:
  - The streaming block stays mounted but `display: none`.
  - A `Static` widget (`#body-preview`) is created if absent, updated
    with `renderer.preview(all_plain, max_lines=3)`, and shown.
  - When the source block is an `ExecuteCodeBlock`, preview is built
    from the OutputSection's `_all_plain` only. CodeSection is not
    previewed — it is rendered by `finalize_code` at tool_start and
    lives in the (now hidden) block. Users who want to see code at L1
    can press `D` to cycle to L2 or `3` to jump to L3.

State invariants (critical for the HIGH issue about execute_code
finalize at L1):

- `finalize_code()` is called from `cli._on_tool_start`, not from any
  detail-level watcher. It always runs regardless of `detail_level`.
  Lifecycle is orthogonal to display mode.
- The `_pacer` / `_extractor` / `_cursor_timer` on `ExecuteCodeBlock`
  continue to drain while `display: none` — they are App-level timers
  referenced by the widget, and Textual does not stop widget timers
  when display changes. `on_unmount` is the only teardown point; mere
  hiding does not trigger it. Test T-D11 (new) verifies: stream 100
  code chars, toggle L2 → L1 → L2, pacer drained cleanly, no chars
  lost.
- Memory: `_all_plain` on the streaming block is bounded by the
  `_VISIBLE_CAP`-and-`_LINE_BYTE_CAP` contract in
  `StreamingToolBlock.append_line`. Hiding the block at L1 does not
  change the retention policy. There is no unbounded memory growth.

Toggling is non-destructive: `_all_plain` stays on the block; toggling
from preview→full simply re-shows the existing rendered content.

**OmissionBar interaction with detail-level transitions:**

- The OmissionBar is a sibling of the RichLog inside the streaming
  block's `_body` (or `OutputSection` for ExecuteCodeBlock). When the
  entire streaming block is `display: none` (L1 preview), the bar is
  hidden along with the block. Its state (`_visible_end`) is preserved
  on the bar instance — no teardown, no re-init.
- When the user toggles L1 → L2, the streaming block's `display` becomes
  `block` again, and the bar reappears with the same `_visible_end` it
  had before the hide. No RichLog rewrite needed.
- When the user toggles L2 → L1, the bar is hidden along with its
  parent block. The current `_visible_end` is retained.
- `copy_content()` always returns the full `_all_plain` regardless of
  `_visible_end` — preserving today's invariant.

Test T-D11 (§12.1) pins this sequence end-to-end.

---

## 7. `ToolGroup` — auto-grouping

### 7.1 Grouping rules

Evaluation is **incremental**: at each `_mount_nonprose_block` in a
`MessagePanel`, check the immediately-previous sibling (or its enclosing
group if the previous sibling is already grouped). Only siblings within
the **same `MessagePanel`** are eligible — cross-message grouping is
blocked by construction because `MessagePanel` scope is the only lookup
context. (Q4 reaffirmed; impl must not walk up past its own parent.)

Rules, **first match wins**, evaluated in this fixed order:

1. **Diff attachment** — `patch`/`write_file`/`create_file` followed by a
   diff-labeled ToolBlock. (Current `_last_file_tool_block` behavior
   promoted from attachment-only to full grouping.)
2. **Search + open** — a search tool followed by a file-tool whose
   primary path appears in the search result set. Implementation:
   each `SearchRenderer.finalize` additionally populates
   `ToolCall.result_paths: list[str]` — extracted per sub-type:
   - `web_search` → the set of URLs in the result JSON
   - `grep` → file-path prefix of each `{file}:{line}:` hit
   - `glob` → each path in the result list
   The grouping rule checks
   `any(path.endswith(file_panel.primary_path) or file_panel.primary_path.endswith(path) for path in search_panel._tool_call.result_paths)`.
   For other search-category tools not yet known, `result_paths` stays
   empty and rule 2 does not fire — this is a graceful degradation.

   **How `result_paths` is populated.** Renderers cannot mutate
   `ToolCall` from the `BodyRenderer` interface (§5.1) — the `finalize`
   signature only returns a renderable. Instead, `BodyPane.apply_finalize`
   calls a separate optional `renderer.extract_sidecar(tool_call, all_plain)`
   method after `finalize`. `SearchRenderer` overrides `extract_sidecar`
   to parse its own emitted structure and write
   `tool_call.result_paths[:] = [...]`. Default implementation on the
   `BodyRenderer` base class is a no-op. The sidecar method is the only
   permitted mutation path for `ToolCall` from a renderer; it runs on
   the event loop after `finalize` completes.
3. **Shell pipeline** — two consecutive shell tools within 250 ms of
   each other, or chained via `&&`/`||`/`;` markers the bridge can
   detect in the command string.
4. **Same-path chain** — two consecutive file tools whose primary path
   argument shares a common directory prefix of depth ≥ 2
   (e.g. `src/a.py` + `src/b.py` → group; `src/a.py` + `docs/readme.md` →
   no group). Lowest priority because it is the broadest.

Precedence example — `patch src/a.py` → `read_file src/a.py` →
`diff src/a.py`:

- At mount of `read_file`: previous sibling is `patch`. Rule 1 does not
  apply (read_file is not a diff). Rule 4 matches (both file tools, same
  path) → group forms with patch + read.
- At mount of `diff`: rule 1 walkback (§7.5.1) finds `patch` within the
  existing group, within the 10 s window → diff attaches into the same
  group-id. All three panels share the group.

See §7.5.1 for the rule 1 walkback semantics that make this work
without reparenting.

### 7.2 Composition — virtual grouping

There is no `ToolGroup` DOM container. A "group" is:

- A `GroupHeader` widget mounted as a sibling in `MessagePanel` just
  before the first member panel.
- All member `ToolPanel`s tagged with a shared class
  `group-id-<hex>` and with `tool-panel--grouped`.

Logically:

```
MessagePanel
├── ...
├── GroupHeader   (data-group-id="a1b2c3d4")
├── ToolPanel     (class: group-id-a1b2c3d4, tool-panel--grouped)
├── ToolPanel     (class: group-id-a1b2c3d4, tool-panel--grouped)
└── ToolPanel     (class: group-id-a1b2c3d4, tool-panel--grouped)
```

When the GroupHeader is collapsed (`▸`), an
`on_click` handler adds `hidden` class to every sibling with the matching
`group-id-*` class (Textual CSS: `ToolPanel.hidden { display: none; }`).
Expanding removes it. No DOM moves.

`ToolPanel` with `tool-panel--grouped` gets TCSS padding-left +
suppresses its own outer gutter glyph in favor of a shared group gutter
drawn by `GroupHeader`'s sibling-adjacent style.

### 7.3 Group statistics

`GroupHeader` composition:

```
GroupHeader (height:1, layout:horizontal)
 ├── Static "▾"/"▸"    (toggle glyph, 1 cell)
 ├── Static "N tools"  (dim, auto)
 ├── Static "·"        (dim separator)
 ├── Static dot        ("●" in green/red/amber, 1 cell)
 ├── Static stats      (e.g. "+12 -4  2.3s", dim, auto)
 └── Static "1fr"      (spacer; pushes anything to edges)
```

Rollup rules:

- **Dot color**: green if all children succeeded, red if any errored,
  amber if any are still streaming.
- **Duration**: wall-clock time from the earliest
  `started_monotonic` to the latest `completed_monotonic` (or `now()`
  if any child is still streaming). NOT the sum of per-child durations.
- **Count**: number of children currently mounted under `GroupBody`.
- **Diff stats**: sum of additions / deletions across all children's
  `ResultSummary.stat_badges` that parse as `+N`/`-N`.

GroupHeader is recomputed on every child `complete()` via a message
`GroupStatsChanged` posted up from the finishing `ToolPanel` to its
enclosing `ToolGroup`.

Tests T-G9 and T-G10 (added to §12.3) verify dot color and duration
rollup. Adjusts §12.3 count to ~17.

### 7.4 Browse-mode counter

**Phase 1 + 2:** `_browse_total` continues to increment by 1 per mounted
block (current behavior, tool_blocks.py / cli.py unchanged). No user-
visible change.

**Phase 3 only:** `_browse_total` rework — counter increments by 1 per
top-level block in `MessagePanel._nonprose_children`:

- A flat `ToolPanel` counts as 1
- A `ToolGroup` counts as 1 (regardless of child count)

Drill-down model:
- `J`/`K` moves between top-level entries (flat panels or whole groups)
- `j`/`k` (lowercase) descends: when a `ToolGroup` is focused, `j`/`k`
  moves focus between the group's children
- `Esc` at a child's focus returns focus to the group entry
- `G J`/`G K` skip over non-group siblings to reach the next group

All browse-mode tests in `test_turn_lifecycle.py` that assert specific
`_browse_total` values must be updated in Phase 3; the test migration is
part of the Phase 3 effort estimate (§13).

### 7.5 Group lifecycle — "virtual group" design (no reparenting)

**No already-mounted widget is ever remounted.** Grouping is achieved
via two operations only:

1. `parent.mount(GroupHeader(...), before=anchor_panel)` — mounts a
   brand-new GroupHeader widget. The anchor panel is not touched.
2. `existing_panel.add_class(f"group-id-{hex}")` — adds a CSS class to
   an already-mounted panel. This does not invoke any lifecycle hook;
   Textual's `Widget.add_class` updates the widget's CSS class set and
   triggers a refresh, nothing more.

Because no `remove()` call occurs and no widget is re-mounted, there is
no opportunity for a timer to be torn down and re-created. This
entirely sidesteps the `on_unmount` → `set_interval.stop()` cleanup
path on the streaming widget. `ToolGroup` is not a DOM container; it is
a sibling-adjacent `GroupHeader` widget plus a shared `group-id` tag
class applied to member `ToolPanel`s. All panels remain direct children
of `MessagePanel`.

Rule evaluation runs in `MessagePanel._mount_nonprose_block` at the
moment panel N+1 is about to mount:

1. Walk back through already-mounted siblings within this `MessagePanel`.
2. If a grouping rule (§7.1) matches the most-recent eligible ancestor
   panel M (where "eligible" depends on rule — see below), proceed.
3. If panel M already has a `group-id` class, reuse it. If not, mint a
   new `group-id = uuid4().hex[:8]` and:
   - Insert a new `GroupHeader` with `data-group-id = group-id` as a
     sibling **before** panel M via
     `MessagePanel.mount(GroupHeader(group_id=...), before=panel_M)`.
   - Apply `group-id-<hex>` class to panel M. (Class only — no mount
     change to M.)
4. Mount panel N+1 as the next sibling after the last current member
   (whatever that is in DOM order). Apply the same `group-id-<hex>`
   class.

The TCSS rules target `.group-id-<hex>` siblings of `GroupHeader` to
apply indent + shared gutter. Because no existing panel is detached or
re-mounted, streaming timers on panel M keep running without
interruption. The T-G7 test verifies this by: start a 500-line shell
stream into panel M, at line 100 mount a sibling panel N that triggers
grouping against M, verify lines 100–500 keep flowing into M without
drop or double.

**Why virtual over real container:** A real container requires
`panel.remove(); group.mount(panel)`, which by Textual 8.2.3 contract
fires `panel.on_unmount` during the `remove()` step. `on_unmount` stops
streaming timers (see `StreamingToolBlock.on_unmount` at
`tool_blocks.py:803`). Timers would not restart on the subsequent
`mount`. The virtual-group design avoids the `remove()` call entirely,
so the question of whether Textual optimizes sibling-only mounts
(which it may or may not) never arises — the spec does not depend on
that optimization. The trade-off — panels are not DOM-children of
`ToolGroup`, so DOM walkers see a flatter tree — is acceptable because
the spec's `ToolGroup` was always a visual grouping, not a semantic
nesting. `copy_group_content()` (§8.1 `C` on focused group) queries
siblings by `group-id-<hex>` class rather than walking group children.

`GroupHeader.on_click` collapses / expands the group by toggling a
`hidden` class on all members with the matching class. Collapsed: each
member `display: none`. Expanded: members render normally. No member
ever moves.

### 7.5.1 Rule 1 (Diff attachment) — walkback instead of immediate-tail

Rule 1's "patch/write_file/create_file followed by a diff-labeled
ToolBlock" extends over intervening reads. Eligibility walk for rule 1
specifically:

- Scan siblings backward from panel N+1 (the diff being mounted).
- Panel M is the attachment target if
  `tool_name in {"patch", "write_file", "create_file"}` **and**
  (`completed_monotonic is None` — still streaming — OR
   `now() - completed_monotonic < 10.0`).
  Streaming tools are always eligible (diffs that arrive during an
  in-flight write_file should attach to it). The 10-second window only
  guards against stale completed panels from earlier turns within the
  same message.
- Reads, searches, terminals, etc. between M and N+1 do not block
  attachment.
- If no such M exists within the walkback window, rule 1 does not fire.

This matches current `_last_file_tool_block` behavior (which tracks the
most-recent file-tool regardless of intervening blocks) while restricting
the pool to the three diff-producing tools. The 10-second window
prevents stale attachment across independent turns within the same
message.

The patch → read → diff example then resolves correctly:

- Mount read: rule 4 (same-path chain) fires against patch → group forms
  around patch + read.
- Mount diff: rule 1 walkback finds patch inside the existing group →
  diff joins the same `group-id`. All three panels now share the group.

T-G3 is updated to assert this sequence explicitly.

### 7.6 Opting out

Grouping is disabled when **either** of:

- `display.tool_grouping: false` in `hermes_config.yaml` (authoritative)
- `HERMES_TOOL_GROUPING=0` env var (override, for one-off debug runs)

Precedence: env > config > default (True). A single boolean
`_grouping_enabled` is resolved once in `HermesApp.__init__` by reading
env first, falling back to config, defaulting to `True`. All three of
`"0"`, `"false"`, `"no"` (case-insensitive) count as disabled for the
env var.

When disabled, `_mount_nonprose_block` skips the rule-evaluation
walkback entirely; no `group-id-*` class is ever added, no GroupHeader
is ever mounted. Useful for debugging or for screen-reader users who
prefer the predictable order.

---

## 8. Keyboard model

### 8.0 Copy contracts

Three clipboard actions; one entry point each:

| Action | Trigger | Contents |
|--------|---------|----------|
| Copy output | `C` on focused panel; context menu "Copy output" | `panel.copy_content()` — the streaming block's plain-text buffer (`_all_plain` for StreamingToolBlock subclasses, or `_plain_lines` for static ToolBlock). Independent of detail level — L0 collapse does not gate clipboard. |
| Copy full invocation | `Shift+C` on focused panel; context menu "Copy as JSON" | `json.dumps(panel._tool_call.as_dict(), indent=2)`. Requires `args_final is not None`; else status bar flash error. |
| Copy group output | `C` on focused GroupHeader; context menu "Copy group" | Concatenation of each member's `copy_content()` with a blank-line separator, in DOM order. |

`ToolCall.as_dict()` returns:

```python
{
    "name": self.name,
    "idx": self.idx,
    "tool_call_id": self.tool_call_id,
    "args_final": self.args_final,        # may be None
    "args_partial": self.args_partial if self.args_final is None else None,
    "started_monotonic": self.started_monotonic,
    "completed_monotonic": self.completed_monotonic,
    "is_error": self.is_error,
    "exit_code": self.exit_code,
    "result_preview": self.result_preview,
}
```

There is no separate "Copy args" action — args appear under the `args_*`
keys in the JSON dump. Tests T-CP1..CP3 and T-K4 / T-K4b verify.

### 8.1 Panel / group focus

Textual focus walk must traverse into `ToolPanel` and `ToolGroup`. Both
set `can_focus = True`. `HermesApp` keybindings (`app.py`):

| Key | Action |
|-----|--------|
| `J` | Focus next ToolPanel/ToolGroup in OutputPanel |
| `K` | Focus prev ToolPanel/ToolGroup |
| `G J` / `G K` | Skip to next/prev group |
| `Enter` | Cycle L1 ↔ L2 on focused panel |
| `D` / `Shift+D` | Cycle detail level forward / reverse |
| `0`/`1`/`2`/`3` | Jump to L0/L1/L2/L3 |
| `C` | Copy output (panel) or copy group output |
| `Shift+C` | Copy full invocation JSON |
| `O` | Open primary path (file tools) / open URL (web) |
| `R` | Retry last tool call (footer hint) — stretch, §14 |

Bindings only fire when focus is in `OutputPanel` subtree, not in the
input box. Matches existing pattern in `app.py` (see browse-mode
keybindings around `_browse_total`).

### 8.2 Discoverability

The status bar gains a context-sensitive hint when a ToolPanel is focused.
The hint renderer reads `focused_widget._category` and
`focused_widget._tool_call` and filters to relevant actions:

| Category | Hint string |
|----------|------------|
| FILE     | `D detail · C copy · O open · J/K nav · Enter toggle` |
| WEB      | `D detail · C copy · O open URL · J/K nav · Enter toggle` |
| SHELL    | `D detail · C copy · J/K nav · Enter toggle` |
| CODE     | `D detail · C copy · J/K nav · Enter toggle` |
| SEARCH   | `D detail · C copy · J/K nav · Enter toggle` |
| AGENT    | `D detail · C copy · J/K nav · Enter toggle` |
| UNKNOWN  | `D detail · C copy · J/K nav · Enter toggle` |

`R` is appended to the hint iff `result_summary.retry_hint is not None`.
`Shift+C` is appended when `args_final is not None` (JSON dump requires
final args).

`O` keybinding is registered globally but is a no-op (returns early,
flashes the header with `flash_error`) on categories where the hint does
not include it. This gives consistent keyboard feedback.

### 8.2.1 Focus styling

Both `ToolPanel` and `GroupHeader` set `can_focus = True`. Each has a
distinct focus style:

- `ToolPanel.tool-panel--focused` — background tint as defined in §10.2
- `GroupHeader.group-header--focused` — background tint plus a bold
  accent chevron in the toggle glyph

TCSS:

```tcss
GroupHeader:focus          { background: $panel-focus-tint 10%; }
GroupHeader.group-header--focused { background: $panel-focus-tint 15%; }
```

When GroupHeader has focus, key bindings target the group as a whole:

- `Enter` / click — toggle group collapse (hide/show members)
- `D` / `Shift+D` — no-op (detail levels are per-panel; flash status
  hint "select a tool inside the group first")
- `C` — copy group output (§8.0)
- `Shift+C` — copy concatenated `as_dict()` of all members as JSON array

### 8.3 Accessibility

- All actions reachable from keyboard
- ToolPanel announces category + status via `Textual.screen.announce()`
  on focus (for screen readers)
- `reduced-motion` CSS variable suppresses pulse + flash (existing) and
  freezes accent shimmer (new, §10.3)

---

## 9. Migration plan

Three phases, each self-contained, each mergeable independently.

### Phase 1 — `ToolPanel` shell, no behavior change

- Add `ToolPanel`, `ToolCategory`, `CategoryDefaults`, registry stub
- `MessagePanel.open_streaming_tool_block` and `open_tool_block` wrap
  the result in `ToolPanel(...)` internally, pass `panel` back-ref to
  `ToolHeader`
- `BodyPane` in this phase just mounts the existing streaming/static block
- `ArgsPane` and `FooterPane` compose but `display: none` everywhere
- `detail_level` reactive exists but is pinned to L2 (full body)
- `add_class("category-...")` is called, but the category-accent TCSS
  rules (§10.2) are **gated behind `display.tool_panel_v2: true`**.
  When the config flag is off, `hermes.tcss` does not import the accent
  ruleset — the gutter remains `┊` exactly as today. Gated import uses
  a sub-stylesheet pattern: `hermes-tool-panel-v2.tcss` is conditionally
  added to `CSS_PATH` in `HermesApp.__init__` based on config. Skin
  authors who `@import` the sub-stylesheet can opt in independently.
- `COMPONENT_CLASSES` on `ToolPanel` / `ArgsPane` / `FooterPane` are
  declared but no default TCSS targets them — a skin that adds rules
  targeting these classes would only see effect when Phase 3 activates
  the slots. This is acceptable: Phase 1 makes the hooks available; no
  shipped skin uses them yet.
- All 1,040 existing tests pass unchanged

Deliverable: the panel shell exists. When
`display.tool_panel_v2: false` (the default), the default render is
visually identical to today — no accent bar, no category classes
affecting visible styling, only the sub-stylesheet's rules are gated.
When the flag is `true`, the accent bar is rendered.

### Phase 2 — `BodyRenderer` consolidation

- Extract `CodeRenderer` from `ExecuteCodeBlock`
- Extract `FileRenderer` (write-file + diff branches) from
  `WriteFileBlock` + `ToolBlock._render_diff_line`
- Introduce `ShellRenderer`, `SearchRenderer`, `WebRenderer`, `TextRenderer`, `AgentRenderer`
- `BodyPane` dispatches to `_renderer = BodyRenderer.for_category(...)`
- Existing `ExecuteCodeBlock`/`WriteFileBlock` subclasses keep their
  streaming state machines (pacer, extractor, cursor) but delegate
  per-line formatting to the renderer
- Add `hermes_cli/tui/finalize_queue.py` module (module-level queue,
  60fps drain, backpressure fallback per §14.1) — required before
  running S2 stress test

**Accent bar gating:** The `display.tool_panel_v2` config flag is
still honored in Phase 2. Phase 2's snapshot-equivalent claim only
holds when the flag remains `false` (the default). Phase 2 does NOT
flip the default; only Phase 3 makes the accent bar always-on. This
keeps Phase 2 a pure refactor — the renderer consolidation ships with
no user-visible change when the flag is off.

Deliverable: four existing render paths collapsed to one dispatch. No
user-visible change at L2 when `display.tool_panel_v2: false`. Tests
pass. Developers running with the flag on see the same accent bar as
in Phase 1 (no regression, no improvement).

### Phase 3 — Detail levels, grouping, keyboard, footer

- `ArgsPane` renders args formatters
- `FooterPane` renders ResultSummary
- `detail_level` watcher hooked up
- `D`/`0`..`3`/`Enter` keybindings active
- `ToolGroup` auto-grouping on by default; `HERMES_TOOL_GROUPING=0` opt-out
- `J`/`K` browse skips at group granularity
- Status bar hints show
- **Flip default:** `display.tool_panel_v2` default changes from `false`
  to `true`. The flag remains available as an escape hatch for one
  release, then is removed in a follow-up cleanup PR.

Deliverable: full v2 UX shipped. Skin authors get per-category accent
hooks. Browse is group-aware.

### 9.1 Why three phases and not one

- Each phase is ~3–5 files touched and ~200 tests to validate
- Phase 1 ships the scaffolding with zero visual risk
- Phase 2 is purely a refactor with snapshot-equivalent output
- Phase 3 is where UX judgement happens — ship it after 1+2 bake

Reverting Phase 3 leaves a perfectly functional system on Phases 1+2.

---

## 10. TCSS, COMPONENT_CLASSES, skin hooks

### 10.1 New CSS variables

Declared in `hermes.tcss`:

```tcss
$tool-file-accent:    $accent;
$tool-shell-accent:   $warning;
$tool-code-accent:    $primary;
$tool-search-accent:  $info;
$tool-web-accent:     $secondary;
$tool-agent-accent:   $text-muted;
$tool-unknown-accent: $text-muted;

$tool-panel-border:   $surface-lighten-1;
$tool-group-gutter:   $text-muted;
$panel-focus-tint:    $accent;

$error-accent:        $error;
```

Skin TOMLs override these to re-theme all tool panels in one place.

### 10.2 `ToolPanel` and children

```tcss
ToolPanel {
    height: auto;
    layout: vertical;
}
ToolPanel.tool-panel--accent { border-left: solid $tool-unknown-accent; }
ToolPanel.category-file.tool-panel--accent   { border-left: solid $tool-file-accent; }
ToolPanel.category-shell.tool-panel--accent  { border-left: solid $tool-shell-accent; }
ToolPanel.category-code.tool-panel--accent   { border-left: solid $tool-code-accent; }
ToolPanel.category-search.tool-panel--accent { border-left: solid $tool-search-accent; }
ToolPanel.category-web.tool-panel--accent    { border-left: solid $tool-web-accent; }
ToolPanel.category-agent.tool-panel--accent  { border-left: solid $tool-agent-accent; }

ToolPanel.tool-panel--error     { border-left: solid $error-accent; }
ToolPanel.tool-panel--focused   { background: $panel-focus-tint 10%; }

ArgsPane  { height: auto; padding: 0 2; display: none; }
BodyPane  { height: auto; }
FooterPane { height: 1; padding: 0 1; display: none; color: $text-muted; }

/* "Group" is virtual — no DOM container. Style GroupHeader and grouped
   panels directly. The shared group gutter is painted by the
   sibling-adjacent CSS combinator from GroupHeader onto following
   panels that carry the matching group-id-* class. */
GroupHeader { height: 1; color: $tool-group-gutter; }
ToolPanel.tool-panel--grouped { padding-left: 2; }
```

Category is applied via class names only — `ToolPanel.category-file`,
`ToolPanel.category-shell`, etc. Textual 8.2.3 CSS does not support
`[attribute="value"]` selectors; there is no `set_attr()` on `Widget`.
`ToolPanel.__init__` calls `self.add_class(f"category-{self._category.value}")`
exactly once. Skin authors target `ToolPanel.category-<cat>` directly.

Example skin rule, file-category header label in monochrome:

```tcss
ToolPanel.category-file ToolHeader.tool-header--label { color: $text; }
```

### 10.3 Accent shimmer

When a panel is streaming, its accent bar shimmers: the border color
lerps between `$tool-<cat>-accent` and `$tool-<cat>-accent 40%` at 2 Hz.

Implementation: `ToolPanel` subscribes to its header's `PulseMixin` via
a shared 60fps timer already owned by the header (no new timer). On
each tick the panel's `_update_accent_color()` method computes

```python
from hermes_cli.tui.animation import lerp_color
color = lerp_color(
    self.app.get_css_variables().get(self._category.accent_var, "#808080"),
    # 40% tint of same color — computed once at mount, cached
    self._accent_peak_color,
    self._header._pulse_t,
)
self.styles.border_left = ("solid", color)
```

`styles.border_left` is set imperatively rather than via CSS animation
because Textual 8.2.3 CSS does not support per-frame color lerping.
Verified: `from textual.css.styles import Styles; 'border_left' in dir(Styles)`
returns `True` on Textual 8.2.3, so `widget.styles.border_left = (edge_type, color)`
is a valid setter. The render callback is wired during Phase 1 but
gated behind `display.tool_panel_v2: true` (Phase 1 config flag). Tests
T-S1 and T-S3 (accent + reduced-motion) pin it.

Reduced-motion disables the subscription at the `_update_accent_color`
entry point (`if self.app.has_class("reduced-motion"): return` before
any `styles.border_left` write). The CSS rule
`HermesApp.reduced-motion ToolPanel { transition: none; animation: none; }`
additionally prevents any CSS-driven fallback animations from firing.

### 10.4 `COMPONENT_CLASSES`

`ToolPanel.COMPONENT_CLASSES` (§3.1) exposes the four externalizable
classes. Skins style them without subclassing.

`ToolHeader.COMPONENT_CLASSES` (new):

```python
COMPONENT_CLASSES = {
    "tool-header--accent-bar",
    "tool-header--label",
    "tool-header--stats",
    "tool-header--status-icon",
}
```

Each section of the header is targetable by skin TCSS, so a skin can
re-color just the stats tail without rewriting the gutter.

`ArgsPane.COMPONENT_CLASSES = {"args-pane--key", "args-pane--value"}` —
key/value columns styled independently.

`FooterPane.COMPONENT_CLASSES = {"footer--exit-chip", "footer--badge",
"footer--retry-hint"}`.

---

## 11. Validation & Proof block

### 11.1 Instrumentation

Every body-write path gets a `time.perf_counter()` probe:

```python
# in BodyPane.write_line (new wrapper around renderer.render_stream_line)
t0 = time.perf_counter()
renderable = self._renderer.render_stream_line(raw, plain)
self._log.write_with_source(renderable, plain)
dt_ms = (time.perf_counter() - t0) * 1000
if dt_ms > 4.0:   # >1 frame @ 240Hz, >1/4 frame @ 60Hz
    perf.record("body_write_slow", dt_ms, tool=self._panel._tool_call.name)
```

`perf.record` already exists in `hermes_cli/tui/perf.py` with `WorkerWatcher`
and `EventLoopProbe`. New metric keys:

- `body_write_slow` — body line render > 4 ms. Populated in
  `BodyPane.write_line` via a `time.perf_counter` probe around the
  `renderer.render_stream_line` + `log.write_with_source` pair. Budget:
  < 1% of writes exceed 4 ms (p99 ≤ 4 ms).
- `renderer_finalize_ms` — `finalize()` wall-clock per tool. Populated
  in the finalize-queue drain worker, measuring just the
  `renderer.finalize(all_plain)` call. Budget: p95 < 50 ms for
  200-line outputs.
- `args_pane_render_ms` — ArgsPane build time at L3 transition.
  Populated in `ArgsPane.refresh_rows()`, which is called exactly
  once per L3 entry. Budget: p95 < 8 ms.
- `group_virtual_form_ms` — time to add a `GroupHeader` + apply
  `group-id-*` class to members. Populated in
  `MessagePanel._maybe_start_group()`. Budget: p95 < 16 ms.
- `finalize_queue_overflow` — counter incremented each time a
  finalize enqueue hits depth 64 and runs inline. Alerting threshold:
  any value > 0 over a 5-minute window.
- `preview_slow` — preview calls exceeding 4 ms. Tagged with
  `tool=<name>` for attribution.

All metrics use the existing `hermes_cli/tui/perf.py` `record(key, dt_ms, **tags)`
entry point. `/perf` overlay reads them via the existing
`EventLoopProbe` + `WorkerWatcher` bucketization.

Metrics surface in `/perf` overlay (existing). Budget:

- body_write_slow: < 1% of writes
- renderer_finalize_ms: < 50 ms (p95) for 200-line outputs
- args_pane_render_ms: < 8 ms
- group_reparent_ms: < 16 ms (one frame at 60 fps)

### 11.2 Devtools checks

Textual console logs to watch while developing:

- `textual console` shows mount/unmount events. Watch for:
  - double-mount of the same ToolPanel (grouping reparent bug)
  - orphan `BodyPane` after `ToolPanel` removal (memory leak)
- `app.show_layout = True` on `/debug` dumps the DOM tree; assert ToolPanel
  child order: Header → Args → Body → Footer, always
- `app.log_timings` (existing TUI diagnostic) gains the four new metrics
  above

### 11.3 Stress tests

S1. **500-line streaming shell output + window resize** — mount a
`ToolPanel` for `terminal`, feed 500 lines in 5 seconds, resize the
terminal 5 times during stream. Target: zero dropped frames, OmissionBar
mounts at line 200, preview mode switch at L1→L2 completes < 50 ms.

S2. **20 parallel execute_code calls** — fire 20 execute_code tool calls
in one turn. Each finalizes with a 50-line code body. Target: ~20 `rich.Syntax`
renders complete within 500 ms total; no main-thread stall > 80 ms.

S3. **Deep group formation** — 8 sibling file tools auto-group into 3
groups. Target: no reparenting (virtual grouping contract), group
formation adds a `GroupHeader` + sets `group-id-<hex>` classes on
members in < 16 ms; DOM order within `MessagePanel` is deterministic:
`GroupHeader[0] ToolPanel ToolPanel GroupHeader[1] ToolPanel ...`.

S4. **Detail-level spam** — hold `D` for 3 seconds (auto-repeat ≈ 30 keys/s).
Target: zero UI lag, no exception; ArgsPane renders only once per L3 entry.

S5. **Skin hot-reload with 50 live panels** — reload skin TCSS while 50
ToolPanels are mounted. Target: every panel picks up the new accent/glyph
within 100 ms; no flicker of Header → Args → Body → Footer order.

### 11.4 Regression markers

- Existing `tests/tui/test_streaming_tool_block.py` (31 tests) — all green
- Existing `tests/tui/test_execute_code_block.py` (16 tests) — all green
- Existing `tests/tui/test_write_file_block.py` (13 tests) — all green
- Existing `tests/tui/test_tool_blocks.py` (T1–T14, T44–T47, per path UX spec) — all green
- Existing `tests/tui/test_turn_lifecycle.py` (20 tests) — all green
- New tests in §12 add to the suite; none subtract

---

## 12. Tests

### 12.1 `tests/tui/test_tool_panel.py` — new file, 55 tests

**Composition (6)**

- T-C1: `ToolPanel(tool_call).compose()` yields Header → Args → Body → Footer at mount
- T-C1b: child order invariant — after group formation (virtual grouping, no reparent), `list(panel.children)` still matches Header → Args → Body → Footer
- T-C2: default `detail_level == category.default_detail`
- T-C3: `_category` classification for known names + UNKNOWN fallback for unseen
- T-C3b: UNKNOWN category tool completes end-to-end without exception; `TextRenderer.render_stream_line` used; no diff regex fires on content
- T-C4: `can_focus` is True; panel participates in focus walk

**Detail level watcher (15)**

- T-D1: L0 hides ArgsPane, BodyPane, FooterPane
- T-D2: L1 hides ArgsPane, shows BodyPane preview, shows FooterPane iff `_should_show_footer` true
- T-D3: L2 hides ArgsPane, shows BodyPane full, shows FooterPane iff `_should_show_footer` true
- T-D4: L3 shows ArgsPane + BodyPane full + FooterPane (always)
- T-D5: `watch_detail_level` calls `_header.update_toggle_glyph(new)`
- T-D6: `Enter` key in focused panel cycles L1 ↔ L2
- T-D7: `D` key cycles L1 → L2 → L3 → L1
- T-D8: `Shift+D` reverses; at L0 stays at L0
- T-D9: `0`/`1`/`2`/`3` jump directly
- T-D10a: `_user_detail_override` set on any manual level change (click or key)
- T-D10b: L0 override + tool errors → auto-promote to L1 (one-time exception)
- T-D10c: L1/L2/L3 override survives error completion unchanged
- T-D10d: with no override, over-threshold completion auto-collapses to L1
- T-D10e: with no override, within-threshold completion sets L2
- T-D11: ExecuteCodeBlock streaming survives L2→L1→L2 toggles; no chars lost, pacer drains cleanly, `finalize_code` still runs at tool_start regardless of level

**Args pane (8)**

- T-A1: L3 reveals ArgsPane; L2 hides
- T-A2: `file_args({"path": "src/a.py"})` emits `[("path", <dim-dir+bold-fname>)]`
- T-A3: `shell_args({"command": "ls -la", "cwd": "/tmp"})` emits two rows
- T-A4: `code_args({"code": "print(1)\nprint(2)"})` emits `[("code", "2 lines")]`
- T-A5: `search_args({"query": "foo"})` emits `[("query", <italic "foo">)]`
- T-A6: missing / None `args_final` → empty list → ArgsPane still mounts (empty)
- T-A7: `ArgsPane.on_resize` with width=60 adds `.narrow` class and switches to single-column layout
- T-A8: `ArgsPane.on_resize` with width=120 adds `.wide` class and uses two-column grid layout

**Body renderer dispatch (7)**

Integration-level — verify that `ToolPanel` routes through
`BodyRenderer.for_category` and the resulting renderable reaches
`BodyPane`'s log. Unit-level renderer tests live in §12.2 and do not
overlap.

- T-B1: FILE ToolPanel → `FileRenderer` returned from `for_category`; `BodyPane._renderer` is that instance
- T-B2: SHELL ToolPanel → `ShellRenderer`; a fed raw line ends up in the streaming block's log as `Text.from_ansi`
- T-B3: CODE ToolPanel → `CodeRenderer`; `render_output_line` routes stdout to `OutputSection`, `render_code_line` routes code to `CodeSection`
- T-B4: SEARCH ToolPanel → `SearchRenderer`; `extract_sidecar` runs post-finalize and populates `tool_call.result_paths`
- T-B5: WEB ToolPanel → `WebRenderer`; JSON payload finalizes to `rich.Syntax("json", ...)`
- T-B6: AGENT ToolPanel → `AgentRenderer`; `finalize is None` branch of `BodyPane.apply_finalize` skips finalize
- T-B7: UNKNOWN ToolPanel → `TextRenderer`; no syntax, no diff intercept, just `Text.from_ansi`

**Footer pane (6)**

- T-F1: exit_code != 0 shows `"exit N"` chip with `$error-accent` color
- T-F2: diff stats appear as `+12 -4` badge with diff colors
- T-F3: stderr_tail truncates to 80 chars of last non-empty stderr line; dim style
- T-F4: retry_hint clickable, posts `RetryRequested(tool_call_id)` message
- T-F5: `FooterPane.on_resize` with width=40 adds `.compact` class and hides stderr
- T-F6: `_should_show_footer` returns True per §6.5 rules (always at L3, conditionally at L1/L2 on exit/clip/retry, never at L0)

**Keyboard (6)**

- T-K1: `J` advances focus across grouped + flat panels (treating a group as one stop)
- T-K2: `G J` skips to next group (ignoring flat siblings in between)
- T-K3: `C` on focused panel puts `copy_content()` on clipboard (tool output)
- T-K4: `Shift+C` puts `json.dumps(tool_call.as_dict())` on clipboard when `args_final is not None`
- T-K4b: `Shift+C` with `args_final is None` shows status-bar flash error, clipboard untouched
- T-K5: `O` on file/web panel triggers `_open_path_action`; on other categories flashes header error (no-op)

**Accent and skin (4)**

- T-S1: Panel gets correct accent color from CSS var based on category
- T-S2: Skin hot-reload picks up new `$tool-file-accent`; all FILE panels repaint
- T-S3: Reduced motion class freezes accent shimmer (no `styles.border_left` writes during pulse tick)
- T-S4: Skin missing `$tool-<cat>-accent` var falls back to `$text-muted`; no crash, no missing-var log

**Copy contracts (3)**

- T-CP1: "copy output" at L0 (body hidden) still returns full `copy_content()` — collapse state does not gate clipboard content
- T-CP2: `ToolCall.as_dict()` includes `name`, `tool_call_id`, `idx`, `args_final`, `args_partial` (when final is None), `exit_code`, `is_error`, timing fields
- T-CP3: "copy group output" (Shift+C on focused GroupHeader) returns concatenated children outputs separated by blank line

### 12.2 `tests/tui/test_body_renderers.py` — new file, 20 tests

Unit tests for each renderer in isolation, without a panel wrapper.
Tests the pure render logic, one renderer per test class.

- T-BR1..T-BR7: `render_stream_line` one per renderer
- T-BR8..T-BR12: `finalize` for the 5 renderers that implement it
  (CodeRenderer, FileRenderer, SearchRenderer, WebRenderer, TextRenderer).
  Shell and Agent have `finalize == None` and get negative assertions
  in their render_stream_line tests instead — not counted here.
- T-BR13..T-BR19: `preview` one per renderer
- T-BR20: preview fallback — >16 ms preview triggers TextRenderer.preview
  replacement + perf log, `_preview_fallback` set True
- Bonus: `stat_badges` validation lives in
  `tests/tui/test_tool_result_parse.py` (separate file, listed in §16).

Total: 20 tests.

### 12.3 `tests/tui/test_tool_group.py` — new file, 18 tests

- T-G1: two consecutive read_file panels on `src/a.py` and `src/b.py` → group
- T-G2: read_file + web_search → no group
- T-G3: patch → read → diff → all three share `group-id-<hex>` class (rule 1 walkback)
- T-G4: two shell panels within 250 ms → group
- T-G5: GroupHeader collapse adds `hidden` class to every member; expand removes it
- T-G6: `HERMES_TOOL_GROUPING=0` disables grouping entirely; no GroupHeader mounted
- T-G6b: `display.tool_grouping: false` in config disables grouping; env overrides
- T-G7: streaming survives grouping — mount panel M, start 500-line stream, mount panel N that triggers grouping, verify lines continue flowing into M without drop or timer reset
- T-G8: browse counter — a group counts as 1 top-level entry; `_browse_total` reflects groups, not members
- T-G9: GroupHeader dot color — green when all succeed, red when any error, amber while any streaming
- T-G10: GroupHeader duration — wall-clock from earliest start to latest complete, not sum of children
- T-G11: GroupHeader diff stats rollup — sums `+N` / `-N` badges only, ignores other badge shapes
- T-G12: cross-message grouping blocked — panel in msg2 with same path as msg1's trailing tool does NOT join msg1's group (§7.1 parent-scope enforcement)
- T-G13: group scope enforced — `_mount_nonprose_block` walkback returns only panels where `self.parent is current_message_panel`
- T-G14: add_class on an already-mounted panel does not invoke `on_unmount` (timer survival)
- T-G15: copy_group_content returns all member outputs joined with blank-line separator
- T-G16: group expand/collapse persists the member's individual `detail_level` on re-show
- T-G17: multiple groups in one message — each gets a distinct `group-id-<hex>`, no class collision

### 12.4 `tests/tui/test_tool_panel_stress.py` — new file, 5 tests

- S1–S5 as described in §11.3. Marked `@pytest.mark.slow`.

### 12.5 Test count summary

| Suite | Count |
|-------|------|
| `test_tool_panel.py` | 55 |
| `test_body_renderers.py` | 20 |
| `test_tool_group.py` | 18 |
| `test_tool_panel_stress.py` | 5 |
| **New total** | **98** |

Regression-covered (existing): 1,040+. Target after Phase 3:
~1,141 passing, 0 skipped (stress suite marked slow, runs nightly).

---

## 13. Impl order + effort

| Step | Scope | Est. sessions |
|------|-------|--------------|
| 0 | Spec review loop → 0 issues | 0.5 |
| 1 | Phase 1: `ToolPanel` shell, `ToolCategory`, registry, TCSS accent bar behind dev flag | 1.5 |
| 2 | Phase 2: Extract `CodeRenderer`, `FileRenderer`, `ShellRenderer`, `SearchRenderer`, `WebRenderer`, `AgentRenderer`, `TextRenderer` | 2.0 |
| 3 | `BodyPane` dispatch + wire existing subclasses to renderer | 1.0 |
| 4 | Phase 3: `ArgsPane` + args formatters | 0.75 |
| 5 | `FooterPane` + result parsers | 0.75 |
| 6 | `detail_level` reactive + watcher + click/keys | 1.0 |
| 7 | `ToolGroup` + auto-grouping heuristic + reparent | 1.25 |
| 8 | Browse-mode `_browse_total` rework for groups | 0.5 |
| 9 | Keyboard bindings + status-bar hint integration | 0.5 |
| 10 | Instrumentation: perf probes + `/perf` entries | 0.25 |
| 11 | Stress tests S1–S5 in `tests/tui/test_tool_panel_stress.py` | 0.5 |
| 12 | Test fill-out for §12 | 1.0 |
| 13 | Skin-team handoff doc (CSS var map, screenshots) | 0.5 |
| | **Total** | **~12 sessions** |

Phase splits cut the risk: Phase 1+2 (~5.5 sessions) ships without UX
change and stabilises the scaffolding. Phase 3 (~6 sessions) is the
user-visible change.

---

## 14. Risks, rejected alternatives, out-of-scope

### 14.1 Risks

- **Migration leaks timers**: reparenting a streaming ToolPanel into a
  ToolGroup could orphan timers if they're attached at mount lineage
  instead of app lineage. Textual 8.2.3 attaches `set_interval` to the
  widget, and `remove()` cleans them — but `mount(panel, before=...)`
  into a new container triggers unmount+mount in some code paths. T-G7
  is the pin; if it fails, defer grouping reparent to `post_message` so
  the block is mounted fresh into the group with fresh timers (current
  plan: pre-empt by starting timers only in `on_mount` which is idempotent).
- **Keyboard binding collisions**: `J`/`K` and `j`/`k` currently drive
  browse mode at the `OutputPanel` level (see `app.py` browse-mode
  bindings referenced in §1.13). Phase 3 takes over these keys but
  preserves their semantics: top-level `J`/`K` still moves between
  top-level entries; the only change is that a `ToolGroup` counts as one
  entry. Inside a group, lowercase `j`/`k` drills. Phase 1 ships without
  touching bindings at all. Phase 2 ships without touching bindings.
  Phase 3 is the only phase that edits the binding table, and it does so
  in a single commit with the matching test updates. Existing browse
  tests will update (not break) — the migration is audited in the
  Phase 3 commit.
- **ArgsPane widths on narrow terminals**: see §5.5.1. Risk noted for
  completeness — narrow-layout is a shipping requirement, not a
  post-ship polish.
- **`rich.Syntax` cost at scale**: 20 parallel finalize calls in S2 could
  blow the frame budget. Mitigation: a module-level async serializer
  `hermes_cli/tui/finalize_queue.py` owns a `deque[Callable]` and
  drains one entry per 16 ms frame via
  `App.set_interval(1/60, _drain_one)`. Each renderer's `finalize(...)`
  enqueues a closure rather than running inline. The drain worker runs
  on the event loop (not a thread) — `rich.Syntax` construction is CPU
  and not latency-sensitive at sub-frame granularity.

  **Backpressure at depth 64**: a warning logs to the Textual console,
  AND subsequent enqueues bypass the queue and run their finalize
  **inline** at enqueue time (synchronous fallback). This ensures no
  finalize is dropped. The synchronous path costs a one-frame stall per
  overflow enqueue — acceptable as a degraded-mode response to
  pathological load. `finalize_queue_overflow` perf metric counts
  overflow events. The queue drains naturally back below 64 as later
  frames process its contents.

  S2 budget: 20 finalize closures drain in ~320 ms wall-clock at 60 fps,
  comfortably under 500 ms. This serializer is added in Phase 2 and
  must exist before §11.3 S2 can be run.

- **Per-line `rich.Syntax` in `WriteFileBlock` is a known cost**: the
  existing per-line approach (one `Syntax` per line) is slow on big
  files — ~1.5 ms per line at 120 cps, so a 1,000-line file costs
  ~1.5 s of CPU spread over the stream. Phase 2 extraction to
  `FileRenderer` keeps the pattern; batching is out of scope for v2.
  Documented in §11.1 instrumentation as `body_write_slow` bucket
  `tool="write_file"`. If dashboards show persistent slowness, a
  follow-up spec adds row batching (accumulate N lines, one Syntax
  call). Not needed for v2 success criteria.

### 14.2 Rejected alternatives

- **Full rewrite of the streaming block**: ruled out. 1,040 passing tests
  is leverage we keep.
- **A single giant ToolBlock with flags instead of subclasses**: the
  existing subclass tree (ExecuteCodeBlock, WriteFileBlock) already
  encapsulates streaming state machines cleanly. Rolling them into one
  class with branches reduces locality and increases test complexity.
- **Client-side JSON schema introspection of every tool**: rejected.
  The category+args-formatter approach covers 95% of tools with ~10
  lines of code each, and unknown tools still render usefully through
  the `UNKNOWN` path. Schema introspection is dependent on the
  agent-tool registry, couples client and server, and offers marginal
  benefit.
- **Separate widget per detail level**: rejected. One panel with four
  layouts is simpler than four panels swapping in and out. Detail-level
  transitions preserve the underlying streaming buffer with no state loss.

### 14.3 Out of scope

- Retry-tool-call action (§14 footer `retry_hint` emits an event; actually
  dispatching the retry to the agent loop is a separate spec)
- Full editor panel inside `ToolPanel` at L3 (opens in external editor via
  `O` key — same as today's context menu)
- Custom user-defined categories (config-driven registration)
- Multi-select across ToolPanels for bulk copy
- A "diff-anywhere" viewer that rewinds a turn's file changes step-by-step

---

## 15. Open questions

| # | Question | Default |
|---|---------|---------|
| Q1 | Should `ToolGroup` scroll-lock to keep children visible when one streams? | No — respect OutputPanel's `_user_scrolled_up` globally. |
| Q2 | Does `Shift+C` (copy full JSON) include `tool_call_id` / `idx`? | Yes — it's a debug dump. |
| Q3 | L3 ArgsPane for `execute_code`: show full `code` arg as syntax-highlighted block, duplicating the BodyPane? | Yes when `args_final is not None`. If a tool errored before `args_final` landed, ArgsPane shows `args_partial` (the accumulated JSON text) as a dim Text renderable with a header row "partial args — tool did not complete". Never silently empty. |
| Q4 | Should grouping ever form across messages (turns)? | No — group scope = one `MessagePanel`. Rationale: cross-message grouping would require retroactive visual re-flow when a new message mounts (the group gutter/indent would appear on panels in an earlier, possibly scrolled-off message, confusing the user). Panels in prior messages also represent completed turns — re-styling them after the fact conflicts with the "history is immutable" principle used by SPEC-B history search. Implementation enforcement: §7.5 walkback explicitly scopes to `self.parent` being the current `MessagePanel`. |
| Q5 | Accent shimmer rate (2 Hz default) adjustable via config? | Yes — `display.tool_accent_shimmer_hz`, default 2. Set 0 to disable. Config key lives under `display:` in `hermes_config.yaml`, validated as int in `config.py::read_raw_config`. Read once in `HermesApp.__init__` and passed to `ToolPanel.__init__`. Not per-skin (skins control colors, not motion rates). |
| Q6 | Does the footer's `retry_hint` render always, or only when last panel in group? | Only when there is actionable retry context (non-zero exit, stderr non-empty). |
| Q7 | When `default_detail = 0` (AGENT category), what happens on click? | L0 → L1 (reveals preview). Matches current ReasoningPanel semantics. |
| Q8 | If a skin omits a `$tool-*-accent` var, should we crash or fall back? | Fall back to `$text-muted` via `get_css_variables().get(..., "$text-muted")` lookup. |

---

## 16. Files touched (final state after all phases)

| File | Change |
|------|--------|
| `hermes_cli/tui/tool_panel.py` | **New.** `ToolPanel`, `ToolCall`, `ArgsPane`, `BodyPane`, `FooterPane` |
| `hermes_cli/tui/tool_category.py` | **New.** `ToolCategory`, registry, `CategoryDefaults`, `classify_tool` |
| `hermes_cli/tui/body_renderers.py` | **New.** All `BodyRenderer` impls |
| `hermes_cli/tui/tool_group.py` | **New.** `GroupHeader` widget class + `_maybe_start_group()` heuristic function. Exports no `ToolGroup` class — grouping is virtual (§7.5). |
| `hermes_cli/tui/tool_args_format.py` | **New.** args formatters (§5.5) |
| `hermes_cli/tui/tool_result_parse.py` | **New.** result parsers + `ResultSummary` (§5.6) |
| `tests/tui/test_tool_result_parse.py` | **New.** parser + stat_badges regex validation tests |
| `tests/tui/test_tool_args_format.py` | **New.** args formatter unit tests (cap + scroll behavior from §5.5.1) |
| `hermes_cli/tui/tool_blocks.py` | `ToolHeader` gains `panel` back-ref, detail-glyph renderer. Diff-render logic extracted to `FileRenderer`. |
| `hermes_cli/tui/execute_code_block.py` | Body-render code deleted — delegates to `CodeRenderer`. State machine (pacer, extractor, cursor) retained. |
| `hermes_cli/tui/write_file_block.py` | Body-render code deleted — delegates to `FileRenderer`. Pacer/extractor retained. |
| `hermes_cli/tui/widgets.py` | `MessagePanel.open_streaming_tool_block` / `open_tool_block` / `mount_tool_block` wrap in `ToolPanel`. Browse counter updates. |
| `hermes_cli/tui/app.py` | `J`/`K`/`D`/`0-3`/`Enter`/`C`/`O` keybindings. Context menu reorg. Status-bar hint integration. |
| `hermes_cli/tui/hermes.tcss` | New CSS vars (§10.1), new panel/group rules (§10.2) |
| `hermes_cli/tui/perf.py` | New metric keys (§11.1), `finalize_queue_overflow`, `preview_slow` |
| `hermes_cli/tui/finalize_queue.py` | **New.** Module-level `deque[Callable]` + `_drain_one` on 60fps timer; backpressure fallback per §14.1 |
| `hermes_cli/tui/animation.py` | `lerp_color` already exists and is reused by `_update_accent_color` (no change — noted for audit) |
| `tests/tui/test_tool_panel.py` | **New.** §12.1 |
| `tests/tui/test_body_renderers.py` | **New.** §12.2 |
| `tests/tui/test_tool_group.py` | **New.** §12.3 |
| `tests/tui/test_tool_panel_stress.py` | **New.** §11.3 |
| `website/docs/developer-guide/tool-display.md` | **New.** user-facing doc with screenshots; skin author guide for CSS vars |

---

## 17. Success criteria

- [ ] Every tool-call display uses `ToolPanel` composition (Header + Args + Body + Footer)
- [ ] A single `BodyRenderer` path serves every category; old four paths are gone
- [ ] `detail_level` L0..L3 works end-to-end with click, `D`, `0..3`, and `Enter`
- [ ] `ArgsPane` renders a key/value view for every category default
- [ ] `FooterPane` shows exit code + badges + stderr tail on error
- [ ] `ToolGroup` auto-forms per §7.1 rules; `G J`/`G K` jump between groups
- [ ] `J`/`K` browse by group; inside focused group, `j`/`k` drills into children
- [ ] Skin authors re-theme categories via `$tool-<cat>-accent` / glyph vars
- [ ] All stress tests S1–S5 meet their budgets
- [ ] All existing TUI tests pass; 80+ new tests added
- [ ] Devtools dump shows stable DOM order (Header → Args → Body → Footer)
- [ ] Screen-reader announces category + status on focus
- [ ] Reduced-motion suppresses shimmer
- [ ] `HERMES_TOOL_GROUPING=0` disables grouping cleanly
