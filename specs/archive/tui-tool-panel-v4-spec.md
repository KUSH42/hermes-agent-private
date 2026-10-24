# Tool Panel v4 Spec

**Status:** Draft 1 — 2026-04-19
**Basis:** live v2 (currently in `feat/textual-migration`).
**Not-a-basis:** v3 (reverted; archived at `feat/textual-migration-v3-archive`). v3 introduced aggressive visual rewrite (ToolAccent rail, ResultPill chrome, TurnPhase lifecycle) that broke flows and looked worse than v2. **v4 is additive on v2**, not a redesign.

---

## Non-goals (explicitly — avoid v3 failure modes)

- **No ToolAccent left rail.** The ┊/┃ gutter stays. Category color lives in icon + footer chip only.
- **No TurnPhase state machine.** No global reactive that sequences tool lifecycle across the turn.
- **No ResultPill chrome.** Footer stays a single compact line.
- **No visual overhaul of ToolHeader.** Same silhouette: `  ┊ {icon} {label}   {stats} {toggle} {duration}`.
- **No header/body/footer mandatory 3-widget tree.** ArgsPane and FooterPane stay optional and hidden by default.
- **No breaking of v2 snapshot tests.** Defaults must produce byte-identical output to current v2 for tools that do not opt in to v4 features.

**Test of v4 "correctness":** diff the screen between v2 baseline and v4 defaults for `read_file`, `bash`, `write_file`, `grep`, `web_search`, `execute_code`. Must be identical unless a v4 flag is enabled.

---

## Goals (additive)

1. **MCP tool support** — first-class, schema-driven, with server provenance.
2. **Schema-driven classifier** with a plugin registry so MCP / custom tools categorize automatically.
3. **Inline args preview** in header for the "primary arg" of each category (path, command, query, url) — replaces `_hide_duration`/`_bold_label`/`_shell_prompt` hack set.
4. **Rich result summary** — primary hero line + typed chips + artifact links + actions.
5. **Streaming microcopy** — byte/line/match counters under the spinner, per-category.
6. **Real ToolGroup widget** replacing CSS-class-only virtual groups.
7. **Error actions** — `[copy err] [retry] [open cmd]` inline on failure.
8. **Keyboard parity** for OmissionBar and panel actions.
9. **Adaptive flush** for streaming — 60fps→10fps on low activity.
10. **`/tools` timeline overlay** — waterfall of a turn's tool calls.

Everything in this list is behind a config flag that defaults on only for MCP and new features that don't change v2 pixels; the look-changing items ship off-by-default until a user or the hermes team opts in.

---

## 0. Text mockups — the north star

Every component below has at least one mockup. If the implementation diverges from these mockups by more than layout approximation, revisit the spec before landing.

### 0.1 Baseline single panel — collapsed (default, line_count > 3)

**v2 default (master flag off):**
```
  ┊ 󰈙 src/tui/app.py                                 203L  ▸  12ms
```

**v4 enabled (`display.tool_panel_v4 = true`):**
```
  ┊ 󰈙 src/tui/app.py                               4.2kb  ▸  12ms
```

Changes when v4 is on:
- `12ms` printed only when ≥`display.duration_min_ms` (default 50) — otherwise omitted.
- Stats chip becomes `4.2kb` (bytes) for `read_file` since its `primary_result = "bytes"`. Line-count remains the default for write/patch (`primary_result = "lines"` or `"diff"`).
- Toggle chevron `▸`/`▾` is shown iff `_has_affordances = True` (line_count > 3). Unchanged from v2.

### 0.2 Baseline single panel — expanded (line_count ≤ 3 OR user toggled)

```
  ┊ 󰈙 src/tui/app.py                                      12ms
  │  1 │ from __future__ import annotations
  │  2 │
  │  3 │ import asyncio
```

Same gutter glyph continues on body lines (existing behavior in v2). v4 does not change this.

### 0.3 Streaming panel — shell, currently running

```
  ┊ $ ls -la /etc/nginx | grep conf                ⠋  0.8s
  │    ▸ 14 lines · 2.1kb · still running
  │  total 48
  │  -rw-r--r-- 1 root root   1077 Mar  2 12:31 fastcgi.conf
  │  -rw-r--r-- 1 root root    436 Mar  2 12:31 fastcgi_params
  │  -rw-r--r-- 1 root root   5231 Mar  2 12:31 nginx.conf
```

Microcopy line (`▸ 14 lines · 2.1kb · still running`) is **new in v4** and only appears when:
- `display.tool_panel_v4 = true`, AND
- body is currently streaming AND
- elapsed > 0.5s (avoids flicker for fast tools).

Microcopy line is a single dim row; it is cleared on completion.

### 0.4 Streaming panel — file read, with progress

```
  ┊ 󰈙 src/very_big.py                              ⠹  1.4s
  │    ▸ 342/1024 lines · 4.3kb / 12.8kb
```

Only present when the tool reports total-size metadata. Falls back to `▸ 342 lines · 4.3kb` otherwise.

### 0.5 Completed panel — shell, success

```
  ┊ $ ls -la /etc/nginx | grep conf         ✓ 6 lines  0.3s
  │  fastcgi.conf
  │  fastcgi_params
  │  nginx.conf
```

Hero chip `✓ 6 lines` replaces the bare `6L` of v2. Only when `display.result_hero = true`. Fallback = v2 stats chip.

### 0.6 Completed panel — shell, error

```
  ┊ $ pytest tests/failing_one.py           ✗ exit 1  2.1s
  │    FAILED tests/failing_one.py::test_it
  │    assert 1 == 2
  │  [copy err]  [retry]  [edit cmd]
```

Error footer row (`[copy err] [retry] [edit cmd]`) appears when `is_error = true`. Keys: `c` copy stderr, `r` retry, `e` edit command in input. All three are `@click.stop` Static buttons *and* focused-panel key bindings. Only shown when panel is focused OR pointer hovers.

### 0.7 Diff panel (patch / write_file attached diff)

```
  ┊  hermes_cli/tui/app.py                      +12  -3   128ms
  ┊ ╰─ diff                                            +12 -3
  │   @@ -100,3 +100,5 @@ def _on_key(...)
  │  - old_line_here
  │  + new_line_here
  │  + another_new_line
```

Unchanged from v2's `inject_diff`. Attached diffs use `╰─` child gutter. v4 adds: optional right-chip `[view full]` if the diff was truncated at the byte cap.

**Duplicate `+12 -3` is intentional** — parent chip summarizes the whole tool result; child chip summarizes the attached diff specifically. For single-diff tools they happen to match; for multi-diff or partial-diff tools they differ. Do not collapse.

### 0.8 Grep / search panel — category-aware preview

```
  ┊ ? grep "TODO" src/                      ✓ 17 matches · 4 files  42ms
  │  src/tui/app.py:124: # TODO move this
  │  src/tui/widgets.py:88: # TODO: adopt theme
  │  src/tui/widgets.py:312: # TODO wrap=True
  │   … 14 more
  │  [open first]  [copy paths]
```

`SearchRenderer.preview` in v4 shows top 3 matches with `file:line:content` formatting and styling (dim file, bold line, default content). Truncation shows `… N more` dim. Actions: `[open first]`, `[copy paths]`. File paths in body are clickable (OSC8 hyperlink already available in hermes_cli).

### 0.9 Web panel

```
  ┊ @ GET https://api.github.com/repos/…    ✓ 200 OK · 14.2kb  412ms
  │  { "id": 12345, "full_name": "owner/repo", … }
  │  [open url]  [copy body]
```

Primary chip: `200 OK · 14.2kb`. Actions: `[open url]` (xdg-open / `open`), `[copy body]`. Body is JSON-pretty via existing `WebRenderer.finalize`.

### 0.10 execute_code panel

No visible change from v2 ExecuteCodeBlock. When `streaming_microcopy=true` and streaming >0.5s: microcopy line is **not added** (ExecuteCodeBlock already shows code/output sections; adding microcopy duplicates information). When `result_hero=true`: hero chip always renders `✓ {duration} · stdout {N} lines` on success.

### 0.11 Agent / think / delegate

```
  ┊ ✻ reconsider approach                                   80ms
  │  Reconsider the approach: we should…
```

Label = first 40 cells of `args.thought` / `args.description` / `args.task` (see §16.22). Italic dim via `primary_arg = "thought"|"description"|"task"` mapping.

No chip, no footer. Agent category is intentionally quiet — it is reasoning adjacent, not an action.

### 0.12 MCP tool panel (new in v4)

```
  ┊ 󰡨 github.search_repositories                ✓ 3 results  204ms
  │    ▸ mcp · github server
  │   python-sandbox (⭐ 1.2k) — sandboxed python exec
  │   py-sandbox     (⭐ 340)  — yet another sandbox
  │   sandboxie      (⭐ 88)   — win32 sandbox
  │  [open first]  [copy json]
```

- Label format: `{server}.{tool}` — `github.search_repositories`, never the raw `mcp__github__search_repositories`.
- Dim "provenance" microcopy: `▸ mcp · github server` under the header. Shown always for MCP tools (even on completion) because the server identity is UX-load-bearing — users need to know which MCP served a call.
- Category inferred from arg schema (see §2). If inference fails, category is `MCP` (new) with generic preview.
- Auth/connection errors get their own error state: `✗ mcp · disconnected · github`.

### 0.13 MCP tool panel — generic / uncategorized

```
  ┊ 󰡨 notion.create_page                        ✓ done  380ms
  │    ▸ mcp · notion server
  │    args: parent=workspace, title=Meeting notes
  │  [copy result]
```

For MCP tools whose schema doesn't match a known category, show compact `args:` line with top-3 args (truncated). This is the only v4 case where args are inline in the body; it replaces "click through to L3 to see args" for MCP, which is high-info-density by nature.

### 0.14 Grouped panels — ToolGroup widget

```
  ┊ ▾ edited hermes_cli/tui/app.py               +24 -8   620ms   3 ops
  │ │
  │ │  ┊ 󰈙 src/tui/app.py                               8.1kb   12ms
  │ │  ┊ ✎ src/tui/app.py                        +24 -8         480ms
  │ │  ┊ ╰─ diff                                          +24 -8
  │ │  │   @@ -100,8 +100,24 @@
  │ │  │  … 32 lines …
```

- Group header: `▾` toggle, summary line (e.g. `edited hermes_cli/tui/app.py`), aggregate chips (`+24 -8`), aggregate duration, count (`3 ops`).
- Indented child panels share the continuation gutter `│ │`.
- Click group header: collapse/expand whole group.
- Browse-mode (`]` / `[`): one focus stop for the group; `Enter` enters the group.
- This replaces v2's CSS-class-only grouping.

### 0.15 Groups — collapsed

```
  ┊ ▸ edited hermes_cli/tui/app.py               +24 -8   620ms   3 ops
```

### 0.16 `/tools` overlay (timeline)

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

Keyboard: `/tools` opens. Arrow keys move. Enter jumps to panel + closes overlay. `/` opens filter text box. `x` exports JSON. Esc closes.

### 0.17 Focused panel hint (`?` micro-hint)

When a panel is focused in browse mode, append a dim right-aligned hint on row after header:

```
  ┊ $ ls -la /etc/nginx                        ✓ 6 lines   0.3s
  │                            [enter] expand  [c] copy  [r] rerun  [D] args
```

Hint row `display: none` by default; `display: block` on `:focus`. No layout shift because reserved height = 1 only when focused.

Hotkeys shown in the hint reuse v2's existing ToolPanel bindings where possible: `enter` (v2 L1↔L2 cycle), `D` (v2 reverse-cycle that reaches L3 ArgsPane). New v4 bindings: `c` copy, `r` retry, `e` edit cmd, `o` open artifact. There is no `a` panel-level binding — lowercase `a` is browse-mode only (expand-all browse anchors, pre-existing). `shift+A` is OmissionBar-only (§7) and active only when an OmissionBar exists in the focused panel; no conflict with `A` browse-mode binding because the browse-mode binding fires at the `HermesApp` level before panel-level key routing.

### 0.18 OmissionBar with keyboard visible

```
  │  … 243 lines omitted                        [--]  [-]  [+]  [++]
  │                                              (A)  (-)  (+)  (*)
```

Second line is visible only on panel focus. Keys: `-/+` step one page, `*` expand all, `shift+A` (capital `A`) collapse all. Lowercase `a` is reserved for panel-level "toggle args" (§6). Click bindings unchanged.

### 0.19 Streaming low-activity — adaptive

No visible change. Timer drops from 60fps to 10fps internally after 2s of zero `append_line` calls. Reverts on next append. Spinner tick stays at 0.25s independently.

### 0.20 Header with very long args — SHELL

```
  ┊ $ bash -c 'while read line; do echo "$line" | grep -…   ⠋  3.2s
  │    ▸ 42 lines · 4.1kb
```

Command truncated to fit. Tail `…` dim. Full command always in ArgsPane (L3) and copy buffer.

### 0.21 Header — write_file with primary arg preview

```
  ┊ ✎ src/tui/app.py                            +24 -3   480ms
  │  1 │ from __future__ import annotations
  │  2 │
  │  3 │ import asyncio
```

Primary arg (`path`) inline — replaces v2's separate `_no_underline` / `_bold_label` hack set.

### 0.22 Header — read_file with line range

```
  ┊ 󰈙 src/tui/app.py:12-84                         73L   12ms
```

### 0.23 Header — think

```
  ┊ ✻ reconsider approach                              80ms
```

Label is first ~40 chars of `thought` arg. Italic dim.

---

## 1. Classifier v2

### 1.1 Data model

```python
@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str                       # canonical tool name (e.g. "read_file")
    display_name: str | None        # override for header label (e.g. "github.search_repositories")
    category: ToolCategory
    primary_arg: str | None         # "path" | "command" | "query" | "url" | None
    primary_result: str             # "diff" | "lines" | "matches" | "status" | "bytes" | "none"
    icon_nf: str                    # nerd-font glyph
    icon_ascii: str                 # ASCII fallback
    streaming: bool                 # expects line-by-line output
    provenance: str | None          # e.g. "mcp:github" — non-None means "show microcopy"
```

### 1.2 Categories (extended)

Add one new category to v2's seven:

```python
class ToolCategory(Enum):
    FILE    = "file"
    SHELL   = "shell"
    CODE    = "code"
    SEARCH  = "search"
    WEB     = "web"
    AGENT   = "agent"
    MCP     = "mcp"      # NEW — fallback when MCP tool can't be schema-inferred
    UNKNOWN = "unknown"
```

Default for MCP = category SEARCH or WEB if inferrable; category MCP only as last resort.

### 1.3 Classification pipeline

```
classify(name, args, schema) -> ToolCategory
    1. TOOL_REGISTRY[name]  → if registered explicitly, return it
    2. MCP name pattern     → mcp__{server}__{tool}; recurse on {tool} to infer
    3. Schema inference     → arg-name heuristic:
        - has "path" or "file"           → FILE
        - has "command" or "cmd"          → SHELL
        - has "code" + "language"         → CODE
        - has "query" or "pattern"        → SEARCH
        - has "url"                       → WEB
        - has "thought"|"plan"|"task"     → AGENT
    4. Result shape inference (post-hoc) → if raw result is unified diff, category = FILE/diff
    5. Fallback                           → MCP if name starts with "mcp__", else UNKNOWN
```

### 1.4 Plugin API

```python
# hermes_cli/tui/tool_category.py
def register_tool(spec: ToolSpec) -> None: ...
def register_mcp_server(
    server: str,
    default_category: ToolCategory = ToolCategory.MCP,
    icon_nf: str = "󰡨",
    icon_ascii: str = "#",
) -> None: ...
```

Called by MCP bridge on server connect. Each discovered MCP tool auto-registers as a ToolSpec using the server defaults + per-tool schema inference.

### 1.5 MCP-specific rules

- Display name is `{server}.{tool_short}`. Raw `mcp__{server}__{tool}` is never shown.
- Icon defaults to `󰡨` (nerd-font plug-jack) / `#` ASCII.
- Every MCP call renders a persistent microcopy line: `▸ mcp · {server} server`.
- If MCP server is disconnected mid-call → error with `✗ mcp · disconnected · {server}` chip + `[reconnect]` action (calls orchestrator hook if available).
- Ambiguous MCP tools (no arg match) use TextRenderer + `args: k=v, k=v, …` inline body line (see 0.13).

---

## 2. Header changes

### 2.1 Primary arg in header

The per-tool override soup in v2 (`_no_underline`, `_hide_duration`, `_bold_label`, `_shell_prompt`, `_hidden`) is replaced by one function:

```python
def header_label(spec: ToolSpec, args: dict, full_label: str) -> Text:
    # Returns already-styled Text based on spec.primary_arg.
```

Rules:
- `primary_arg = "path"` → render as styled path (dim dir, bold filename; existing `_render_path_label`). Adds range `:{start}-{end}` if `args.line_range` present.
- `primary_arg = "command"` → italic label, truncated to `term_w - FIXED_PREFIX_W - tail_w - _TRUNCATION_MARGIN`, tail `…`. `_TRUNCATION_MARGIN = 3` (one cell for `…`, two cells of breathing room before the tail chips; matches v2 `_render_path_label` behavior).
- `primary_arg = "query"` → `bold italic` query in quotes.
- `primary_arg = "url"` → dim scheme + bold host + dim path; existing path truncation.
- `primary_arg = "thought"` / `"description"` / `"task"` (AGENT) → italic dim, truncated to 40 cells, tail `…`.
- `primary_arg = None` → plain label (fallback).

The `$`/icon prefix for SHELL stays; the bold/underline choice comes from `primary_arg`, not from per-tool flag.

### 2.2 Duration rule

One rule, everywhere:
- Sub-50ms durations: omit entirely.
- 50ms–5s: `NNNms` (`dim`).
- >5s: `N.Ns` (`dim`).
- Streaming: `N.Ns` (`dim`) ticking at 10Hz.

Kills all `_hide_duration` / `_compact_tail` special cases.

### 2.3 Hidden-header tools (`terminal`)

Replace the `_hidden = True` hack with a new rule: tools whose spec has `primary_arg = "command"` **and** `display.terminal_inline = true` render in a zero-height wrapper — v2 parity — only for `terminal`. Spec hook, not tool-name hardcoding.

---

## 3. Streaming microcopy

### 3.1 Contract

```python
class StreamingMicrocopy(Protocol):
    def line(self, spec: ToolSpec, state: StreamingState) -> str: ...

@dataclass
class StreamingState:
    lines_received: int
    bytes_received: int
    elapsed_s: float
    # optional, filled by tool if available
    total_lines: int | None = None
    total_bytes: int | None = None
    last_status: str | None = None          # "200 OK", "still running"
    matches_so_far: int | None = None
```

### 3.2 Default implementations

- SHELL: `▸ {lines_received} lines · {kb}`
- FILE read: `▸ {lines_received}/{total_lines or '?'} lines · {kb}/{total_kb or '?'}`
- FILE write: `▸ {lines_received} lines written`
- SEARCH: `▸ {matches_so_far or lines_received} matches so far…`
- WEB: `▸ {last_status or 'connecting'} · {kb}`
- CODE: reuse ExecuteCodeBlock stream; no microcopy line (it already has sections).
- MCP: `▸ mcp · {server} server` (persistent, also shown after completion).
- AGENT: no microcopy.

### 3.3 Render

One `Static` row inside `ToolBodyContainer`, placed **above** the RichLog. Hidden when `elapsed_s < 0.5` (avoids flash). Cleared on `complete()` except for MCP provenance line which stays.

### 3.4 Adaptive flush

Existing 60fps flush keeps ticking. New rule: if no new lines for 2 consecutive seconds, timer interval becomes `1/10`; on next `append_line`, restored to `1/60`. Spinner tick remains at 0.25s (visual continuity).

---

## 4. Result summary v2

### 4.1 Schema

```python
@dataclass
class ResultSummary:
    primary: Text | None            # hero chip text, e.g. "✓ 6 lines"
    exit_code: int | None
    chips: list[Chip]               # typed chips
    stderr_tail: str
    actions: list[Action]           # (label, hotkey, callable)
    artifacts: list[Artifact]       # produced paths/urls for linkified chips
    is_error: bool

@dataclass
class Chip:
    text: str
    kind: str                       # "diff+" | "diff-" | "bytes" | "count" | "status" | "exit"

@dataclass
class Action:
    label: str                      # "copy err"
    hotkey: str                     # "c"
    callback: Callable[[], None]

@dataclass
class Artifact:
    label: str
    path_or_url: str
    kind: str                       # "file" | "url" | "image"
```

### 4.2 Header chip rules

- If `primary` non-None and `display.result_hero = true` → header right-tail uses `primary` instead of stats chips.
- Otherwise fall back to v2 stats chips (`+N -N` or `NL`).
- Exit-code chip is already handled by `primary` when present (e.g. `✓ exit 0`, `✗ exit 1`).

### 4.3 Actions

Rendered as inline dim `[label]` pill row **below body** only when:
- panel is focused, OR
- pointer hovers panel, OR
- `is_error = true` (always visible for errors).

Click or hotkey triggers callback.

### 4.4 Artifacts

Below action row (or replacing it if no actions). Clickable chips:

```
  │  [src/app.py]  [src/widgets.py]  [📷 plot_1.png]
```

Used for:
- grep/glob → matched file paths (top 5, `+N more`).
- web → response URL link back.
- execute_code → produced images / MEDIA: paths.

---

## 5. ToolGroup — real widget

### 5.1 Why replace virtual grouping

v2 grouping adds `tool-panel--grouped` and `group-id-{hex}` CSS classes but no actual visual or behavioral grouping — tests pass, users see nothing. v4 replaces it with a real widget.

### 5.2 Tree

```
ToolGroup(Widget)
    ├── GroupHeader(Widget)        # ▾/▸ toggle, aggregate chips, duration, count
    └── GroupBody(Widget)          # indented container
        ├── ToolPanel
        ├── ToolPanel
        └── ToolPanel
```

### 5.3 Grouping rules (same as v2; widget-ified)

Rules 1–3b from `tool_group.py` carry over. Rule 4 (same-path chain) is **dropped** in v4 — it produced noise for minor file reads.

On `_maybe_start_group`:
- If no group exists yet: wrap `existing` + `new` in a freshly-mounted `ToolGroup`.
- If `existing` is already inside a `ToolGroup`: append `new` to the same group.
- Mounting is done by reparenting the existing panel into the group. This is the one place v4 accepts reparenting, because it's a one-time lift.

### 5.4 Aggregate summary

`GroupHeader` recomputes on each child completion:
- `+N -N` = sum of all diff chips in children.
- `{N.Ns}` = max end-time − min start-time of children (wall-clock).
- `{count} ops` = child count.
- summary line (content) per rule:
  - Rule 1 diff attach → `edited {path}` (path from diff target).
  - Rule 2 search+open → `searched and opened {filename}`.
  - Rule 3 shell pipeline → `shell pipeline · {first_cmd}`.
  - Rule 3b search batch → `searched · {N patterns}`.

### 5.5 Browse mode

`[` / `]` jumps group-by-group first; on focused group, `Enter` descends into children; `Esc` exits back to group level.

### 5.6 Config

`display.tool_group_widget: true` default **off** for first release (parity with v2 until tested); users opt in.

---

## 6. Error affordances

All covered in §4. Keys bound on focused panel:
- `c` — copy stderr (or full result if no stderr).
- `r` — retry tool (orchestrator hook; no-op with toast if not wired).
- `e` — populate input with last tool args serialized as retry text (user can edit + send).
- `o` — open first artifact.

Hotkeys visible in focused-panel hint row (§0.17).

---

## 7. OmissionBar keyboard

On focused panel with visible OmissionBar:
- `-` / `+` — one page step.
- `shift+A` — collapse all. (`a` lowercase is reserved for panel-level "toggle args" in §6.)
- `*` (shift+8) — expand all.

Click bindings unchanged. Hint row shows these when focused (§0.18).

---

## 8. `/tools` timeline overlay

### 8.1 Activation

- `/tools` typed in input.
- `T` in browse mode.

### 8.2 Layout

Mockup in §0.16. Implemented as a full-screen `Screen` (not an overlay widget) for keyboard focus capture.

### 8.3 Data

Built from live `ToolPanel` instances in the current `MessagePanel` of the focused turn. Each timeline row is a **rendered Rich `Text` line** (not a real mounted `ToolPanel`) inside a single `RichLog`; icons and labels are snapshots of the source panel's state at overlay-open time. `Enter` on a row resolves back to the source panel via its `id` attribute. Updates during overlay lifetime are not live — close + reopen to refresh. No persistent history store.

### 8.4 Export

`x` key exports JSON:
```json
{
  "turn_id": "…",
  "calls": [
    {"name": "read_file", "category": "file", "start_s": 0.0, "dur_ms": 12, "is_error": false, "args": {…}, "primary_result": "…"}
  ]
}
```

Written to `./.hermes/tools_{timestamp}.json` and path echoed in status bar.

### 8.5 Filter

`/` inside overlay opens a filter text box. Categories are pills (click to toggle). Errors-only is a dedicated pill. Filter applies to visible rows only.

### 8.6 Out of scope v4

- Cross-turn timeline.
- Trace merging across sessions.
- Persistent DB of tool calls.

---

## 9. MCP integration — end-to-end

### 9.1 Discovery

MCP bridge (outside TUI scope) enumerates `mcp__{server}__{tool}` tools at connect. On connect, bridge calls:

```python
register_mcp_server("github", icon_nf="", icon_ascii="G")
for tool_meta in discovered_tools:
    register_tool(ToolSpec.from_mcp_meta(tool_meta))
```

`ToolSpec.from_mcp_meta` uses §1.3 classification pipeline on the tool's JSON schema.

### 9.2 Display

- Label: `{server}.{tool_short}` (e.g. `github.search_repositories`).
- Icon: server icon if registered, else `󰡨`.
- Persistent microcopy: `▸ mcp · {server} server` (both during and after streaming).
- Category + renderer: whatever was inferred. Fall back to TextRenderer + compact args line (§0.13).
- Result parser: `mcp_result` (new) — best-effort: exit-code via `isError` JSON field, artifacts from result `uri` arrays, primary from `content` text.

### 9.3 Errors

MCP-specific error modes:
- Timeout → `✗ mcp · timeout · {server}`.
- Auth fail → `✗ mcp · auth · {server}` + `[reconnect]` action.
- Disconnect → `✗ mcp · disconnected · {server}` + `[reconnect]`.
- Tool exception → normal `✗ {exit_code or "error"}`.

### 9.4 Provenance chip

Always-visible chip at end of completion tail for MCP: `mcp:{server}` in `tool-mcp-accent` color (new TCSS var).

### 9.5 Server disconnect between calls

Panels from a now-disconnected server show a dim `· offline` tail suffix once the disconnect event fires. Does not change on-screen position.

### 9.6 Non-goals for MCP in v4

- No MCP-specific expanded views (schema browsers, etc.).
- No mid-call streaming for MCP tools that don't emit SSE/stream (standard request/response only).
- No MCP resource browser (it's a reference doc target, not a tool display concern).

---

## 10. Config surface

All new fields under `display:`, each with a **safe default**:

```yaml
display:
  tool_panel_v4: false          # master flag for visual changes (microcopy, hero chips, hint rows)
  result_hero: true             # show "✓ 6 lines" primary chips (requires tool_panel_v4)
  streaming_microcopy: true     # ▸ … line under spinner (requires tool_panel_v4)
  result_actions: true          # [copy err] [retry] [edit cmd] — errors always show; non-error hover/focus actions require master (see §16.1)
  mcp_microcopy: true           # persistent ▸ mcp · {server} line (independent of v4)
  tool_group_widget: false      # real ToolGroup widget (opt-in until battle-tested)
  adaptive_flush: true          # 60→10fps when idle
  omission_keys: true           # -/+/a/* bindings on focused panel
  tools_overlay: true           # /tools + T binding
  terminal_inline: true         # keep v2 hidden-header behavior for terminal
  duration_min_ms: 50           # sub-50ms durations hidden
```

Defaults chosen so that with `tool_panel_v4: false` (master flag), v4 is a no-op except for MCP microcopy, tools overlay, omission keys, adaptive flush, and duration-min-ms — all of which are behavior add-ons that don't alter pre-existing pixels.

---

## 11. Non-changes (things v2 does that v4 keeps)

- ┊/┃ gutter. Stays.
- 2kB per-line byte cap. Stays.
- 200-line visible cap → OmissionBar. Stays.
- `CopyableRichLog` as body renderer. Stays.
- Diff attachment via `inject_diff`. Stays.
- Spinner frames, pulse, success/error flash. Stays.
- ToolBlock vs StreamingToolBlock split. Stays.
- Context menu on right-click. Stays.
- OSC52 copy. Stays.
- OSC8 hyperlinks. Stays.
- `_try_mount_media` (image / audio / video / YouTube). Stays.
- Existing TCSS variables `tool-{category}-accent`. Stays — now used by MCP chip and nothing else visibly changes.

---

## 12. Test plan (outline — detailed counts come with phase specs)

- `tests/tui/test_tool_spec.py` — classifier pipeline, MCP name parse, schema inference.
- `tests/tui/test_tool_registry.py` — register_tool, register_mcp_server, lookup precedence.
- `tests/tui/test_streaming_microcopy.py` — per-category microcopy, 0.5s delay, clear on complete.
- `tests/tui/test_result_summary_v2.py` — chips, actions, artifacts, error row visibility.
- `tests/tui/test_tool_group_widget.py` — grouping widget mount, reparenting, aggregate chips, browse mode stops.
- `tests/tui/test_adaptive_flush.py` — 60→10 transition, restore on new line.
- `tests/tui/test_omission_keys.py` — `-/+/a/*`.
- `tests/tui/test_tools_overlay.py` — open/close, filter, export, `T` binding.
- `tests/tui/test_mcp_display.py` — label format, microcopy persistence, auth/disconnect states.
- `tests/tui/test_v2_parity.py` — snapshot identity with `tool_panel_v4=false` for 6 canonical tools.

Rough total: ~180 tests.

---

## 13. Rollout

### 13.0 Model / workflow

- **Opus** wrote this spec and all sub-specs in §13.2. No impl by opus.
- **Sonnet** runs the spec-review loops on each sub-spec (same 0-issues-in-≤3-iterations pattern this spec went through).
- **Sonnet** implements each phase once its sub-spec is at 0 issues (or phase requires no sub-spec).
- **User** reviews after each phase lands; next phase does not start without a go.

Rationale: opus context is expensive; sonnet handles spec-review + impl at ~3–5× cheaper with acceptable quality *given* the v3 post-mortem in §13.5 is attached to every review prompt.

### 13.1 Sub-specs (must exist + pass review before their phase starts)

| # | Sub-spec                              | Blocks phase | Status         |
|---|---------------------------------------|--------------|----------------|
| A | Orchestrator hooks contract            | P3, P4, P7   | **GATE PASSED** (iter 2, 2026-04-19) — `tui-tool-panel-v4-A-orchestrator-hooks.md` |
| B | Classifier + TOOL_REGISTRY + MCP       | P1           | **GATE PASSED** (iter 4, 2026-04-19) — `tui-tool-panel-v4-B-classifier-mcp.md` |
| C | ResultSummary parsers (8 categories)   | P4           | **GATE PASSED** (iter 2, 2026-04-19) — `tui-tool-panel-v4-C-result-parsers.md` |
| D | ToolGroup widget + reparenting spike   | P5           | **GATE PASSED** (iter 4, 2026-04-19) — `tui-tool-panel-v4-D-toolgroup.md` |
| E | `/tools` timeline overlay              | P7           | **GATE PASSED** (iter 4, 2026-04-19) — `tui-tool-panel-v4-E-tools-overlay.md` |

P2 and P6 do **not** require a sub-spec — v4 §2 and §7 are concrete enough.

### 13.2 Phases

1. **P1 — Classifier v2 + MCP display** (~2 sessions, ~40 tests) — blocks on sub-specs A, B.
2. **P2 — Duration rule + primary-arg header** (~2 sessions, ~25 tests) — no sub-spec needed.
3. **P3 — Streaming microcopy + adaptive flush** (~2 sessions, ~30 tests) — blocks on sub-spec A.
4. **P4 — ResultSummary v2 (chips, actions, artifacts)** (~2 sessions, ~40 tests) — blocks on sub-specs A, C.
5. **P5 — ToolGroup widget** (~2 sessions, ~30 tests) — blocks on sub-spec D + passing reparenting spike.
6. **P6 — OmissionBar keys + focused-panel hint row** (~1 session, ~10 tests) — no sub-spec needed.
7. **P7 — `/tools` timeline overlay** (~2 sessions, ~25 tests) — blocks on sub-specs A, E.
8. **P8 — v4 graduation** (1 session) — after P7 ships and passes user review:
   1. Commit P7 implementation (tests green, skill notes updated).
   2. Flip v4 as default: set `display.tool_panel_v4: true` in `DEFAULT_CONFIG` in `config.py`.
   3. Remove all `_tool_panel_v4_enabled()` / `_tool_panel_v2_enabled()` / `_group_widget_enabled()` / `_tool_gutter_enabled()` / `result_hero` guards — inline the True branch, delete the False branch.
   4. Delete v2 render paths made dead by step 3: `_render_v2()` in ToolHeader, v2 `render()` fallback path, v2 `update_summary()` footer path (keep `update_summary_v4()`), v2 `_find_rule_match_css` Rule 4 path if widget path is now default.
   5. Delete `_tool_panel_v4_enabled`, `_tool_panel_v2_enabled`, `_group_widget_enabled`, `_tool_gutter_enabled` helper functions from `tool_panel.py`, `tool_blocks.py`, `tool_group.py`.
   6. Remove `display.tool_panel_v4`, `display.tool_panel_v2`, `display.tool_group_widget`, `display.result_hero` keys from `DEFAULT_CONFIG` (they are now permanent behaviour).
   7. Update `test_v2_parity.py` → rename to `test_v4_baseline.py`; snapshots now reflect v4-on output.
   8. Final commit: `feat(tui): graduate tool panel v4 — remove feature guards`.
   9. User smoke-test on real session before merging to main.

**Parallelism opportunity:** while sonnet is spec-reviewing sub-specs A–E, another sonnet worktree can land P2 and P6 (which need no sub-spec). Two worktrees, one track each.

### 13.3 Gate criteria

- Each phase blocks on a passing `test_v2_parity` run with new code path off.
- Each phase asks for one user review (the user) before the next starts — v3 failure was partly from landing a large visual shift in one drop.
- Every phase writes a mockup comparison screenshot to `docs/tool_panel_v4/phase_{N}.md`.
- Sub-spec review must complete with 0 issues in ≤3 iterations before the blocked phase starts. If the loop doesn't converge, surface to the user; do not start the phase.

### 13.4 Revert plan

Every phase is behind a config flag. Single-line disable in `config.yaml` reverts to v2 visual behavior. `feat/textual-migration-v3-archive` is kept as reference, not a revert target.

### 13.5 v3 post-mortem — mandatory review criterion

Attach this to every sub-spec review prompt and every phase-impl prompt. A sub-spec or PR that drifts toward any of these patterns must be rejected, not patched.

**What v3 got wrong (why it was reverted):**

1. **ToolAccent left rail.** A permanent 2-cell colored rail to the left of every tool panel. Looked noisy in dense turns, stole horizontal budget, duplicated information already in the icon. v4 bans rails; category color lives in icon + optional MCP chip only.
2. **TurnPhase state machine.** A global reactive sequencing tool lifecycle across the turn (PREPARING → TOOLS → RESPONDING → DONE). Produced cascading re-renders, scroll jank, and coupling between unrelated widgets. v4 bans global phase reactives; every tool panel owns its own lifecycle.
3. **ResultPill chrome.** A large pill widget under each tool summarizing the result with icon + chip + actions — dominated the visual weight of the panel more than the actual output. v4 keeps a single compact line (hero chip + actions row) and hides everything behind focus/hover.
4. **Mandatory Header/Body/Footer three-widget tree.** Every tool always mounted three children even when the body was 1 line. Inflated layout cost and broke snapshot parity. v4 mounts optional widgets lazily on first use.
5. **Reparenting tool panels mid-turn.** v3's grouping moved panels between containers during streaming. Produced layout thrash, focus loss, scroll jumps. v4 only permits reparenting in one place (ToolGroup creation at the moment of grouping, never mid-stream), and only behind a spike gate (§16.9).
6. **Big-bang landing.** v3 shipped all visual changes together; regressions were hard to isolate. v4 ships one behavior change per phase behind an independent config flag.

**Reviewer heuristic:** if a sub-spec proposes a new persistent chrome widget, a turn-level reactive, a cross-panel coupling, or a reparenting path that isn't §16.9 — reject it.

### 13.6 Sub-spec authorship

Opus writes. Sonnet reviews. Filenames:

- `tui-tool-panel-v4-A-orchestrator-hooks.md`
- `tui-tool-panel-v4-B-classifier-mcp.md`
- `tui-tool-panel-v4-C-result-parsers.md`
- `tui-tool-panel-v4-D-toolgroup.md`
- `tui-tool-panel-v4-E-tools-overlay.md`

All under `/home/xush/.hermes/`. Each sub-spec must:
- Cross-reference the specific v4 §§ it elaborates.
- State which phase(s) it blocks.
- Quote the §13.5 review criteria at the top as a non-negotiable.
- End with an open-questions section; reviewer answers or surfaces to user.

---

## 14. Known open questions

- **Artifact chips wrapping.** If a panel produces 12 artifacts, wrapping vs truncation? — proposed: show top 5, then `[+7 more]` chip opens artifacts overlay.
- **MCP server icon source.** Hardcode a small map (github, notion, slack, linear, …) or leave to registration? — proposed: hardcode top-10 common, otherwise default to `󰡨`.
- **ToolGroup reparenting vs mount-in-place.** v3 tried tree surgery and regretted it. Proposed safer alternative: on second tool of a group, remove first panel's prior mount and remount inside a freshly-created ToolGroup. Needs spike before P5 starts.
- **Retry action wiring.** Orchestrator must expose a per-tool retry hook. If not available at P4, ship `[retry]` as a toast-only no-op with a TODO.
- **Timeline gantt width.** Should the bar widths be absolute (time) or log? — proposed: linear, floor 1 cell, ceiling 60 cells, relative to turn max.

---

## 16. Clarifications (draft 2 — 2026-04-19)

Addresses issues from iter-1 self-review.

### 16.1 Master-flag gating table

Single authoritative table. Columns: flag, default, requires master (`tool_panel_v4`), no-op when required master is off.

| Flag                     | Default | Requires master? | Behavior when master off |
|--------------------------|---------|------------------|--------------------------|
| `tool_panel_v4`          | `false` | —                | All v4 visuals hidden.   |
| `result_hero`            | `true`  | **yes**          | Ignored.                 |
| `streaming_microcopy`    | `true`  | **yes**          | Ignored.                 |
| `result_actions`         | `true`  | **yes** (non-error); independent for error row | Error-only action row still shown when `is_error=true`, regardless of master. Non-error hover/focus actions hidden. |
| `mcp_microcopy`          | `true`  | no               | Active.                  |
| `tool_group_widget`      | `false` | no               | n/a (opt-in).            |
| `adaptive_flush`         | `true`  | no               | Active.                  |
| `omission_keys`          | `true`  | no               | Active (no visual change). |
| `tools_overlay`          | `true`  | no               | Active (`T`/`/tools` bind). |
| `terminal_inline`        | `true`  | no               | Active (v2 parity behavior). |
| `duration_min_ms`        | `50`    | **yes**          | Ignored — v2 always-show behavior. |

`test_v2_parity` runs with master off **and** all default-true sub-flags at their defaults; only the exceptions above are active, and none alter pre-existing pixels.

### 16.2 Duration & stats placement

One rule: `{stats} {toggle?} {duration}` right-aligned, in that order.
- If `primary` hero chip is rendered (`result_hero=true`), it **replaces** `{stats}`. `{toggle}` + `{duration}` keep their positions.
- While streaming, duration always shown (even <50ms) — the `duration_min_ms` rule applies only to the completed-state cell.

### 16.3 Icon precedence (FILE/SHELL/SEARCH/WEB/AGENT/CODE/MCP)

Resolved in order, first non-empty wins:
1. `spec.icon_nf` if terminal has nerd-font capability (`HERMES_NERD_FONT=1` or detected).
2. `spec.icon_ascii` if registered.
3. Category-default glyph from `CategoryDefaults.glyph_var` (nerd-font) or `CategoryDefaults.ascii_fallback`.
4. MCP fallback: server-registered icon > `󰡨` > `#`.

Empty string = "not set, fall through to next step", not "render blank". Registration validator rejects empty strings explicitly (`register_mcp_server` raises `ValueError` for empty `icon_nf` — must be non-empty or call site omits).

### 16.4 `streaming_microcopy` — render placement & state plumbing

Placement: lazy-mounted `MicrocopyLine(Static)` widget. On first microcopy activation, mounted with `self._body.mount(MicrocopyLine(), before=self._body.query_one(CopyableRichLog))` — ensures index 0 position above the RichLog. Not mounted when microcopy never activates → zero parity impact.

State source plumbing:
```python
# StreamingToolBlock._flush_pending()
state = StreamingState(
    lines_received = self._total_received,
    bytes_received = sum(len(p) for p in self._all_plain),
    elapsed_s      = time.monotonic() - self._stream_started_at,
    total_lines    = getattr(self, "_declared_total_lines", None),
    total_bytes    = getattr(self, "_declared_total_bytes", None),
    last_status    = getattr(self, "_declared_status", None),
    matches_so_far = None,  # orchestrator-set for search tools (see P3 plumbing)
)
```
`_declared_*` fields are set via public setters called by the orchestrator (`stb.declare_total_lines(n)`, etc.) when known. Missing fields render `"?"` in the format string.

### 16.5 `provenance` format

`ToolSpec.provenance` is either `None` (no microcopy) or a string `"<kind>:<source>"`:
- `"mcp:<server>"` — MCP tool; microcopy shows `▸ mcp · {server} server`.
- Future values reserved for non-MCP provenance (e.g. `"plugin:<name>"`).
Parser uses `kind, _, source = provenance.partition(":")`. Empty source → microcopy hidden.

### 16.6 Error row placement (final)

Single authoritative placement. When `is_error=true`, an `ErrorActionRow(Widget)` mounts as the **last child of `ToolPanel`** (after body, after footer). Height = 1. It contains `[copy err] [retry] [edit cmd]` chips. Visible whenever `is_error=true` — no hover/focus gating on errors. Non-error action rows (focus/hover only) use the same widget class but `display` toggles on focus/hover events. Layout: height always reserved when present; hover/focus variant uses `display: none` pre-focus so no reservation.

### 16.7 Hero chip format & composition

`primary` Text is authored as a single right-aligned string by the per-category `*_result` parser. Format examples:
- shell success: `"✓ {N} lines"` (where `N = len(stdout_nonempty)`).
- shell error: `"✗ exit {code}"`.
- grep: `"✓ {matches} matches · {files} files"` — `files` computed by `search_result` parser from first-colon prefix of each match line (distinct set count).
- web: `"✓ {status} · {size}"`.
- file read: `"✓ {bytes}"`.
- file write/patch: `"✓ +{add} -{del}"`.
- execute_code: `"✓ {duration} · stdout {lines} lines"` (always rendered when `result_hero=true`).
- MCP default: `"✓ {N} results"` (SEARCH-like), `"✓ done"` (others).

### 16.8 ToolGroup gutter budget

Indent = 2 cells; continuation gutter = `│ │` (2 cells × runs of ambient space). Child panel's own `┊` follows after 1 space. Total fixed prefix before child header icon: `"  │ │  ┊ "` = 9 cells. Terminal <80 cols: group auto-collapses (`▸`) on resize and never renders children expanded, avoiding horizontal crunch. User expansion state is preserved across resizes — the DOM honor of expansion depends on current width, not the stored reactive.

### 16.9 ToolGroup reparenting — fallback path

Primary approach: `group = ToolGroup(); message_panel.mount(group, before=first_panel); first_panel.remove(); group.mount(first_panel); group.mount(new_panel)`. Textual 8.2.3 supports this pattern (same APIs as `move_child`). **Spike required at P5 kickoff.** If spike reveals layout/focus/scroll regressions beyond 2 working days of fix time → abandon reparenting, keep v2 CSS-class-only virtual grouping as permanent fallback, and treat §0.14/0.15 mockups as non-binding. `tool_group_widget` flag is not exposed until either path ships.

### 16.10 MCP error-mode detection — source of truth

MCP bridge (outside TUI) emits typed error events that the orchestrator forwards to the TUI with `error_kind` ∈ `{timeout, auth, disconnect, exception}`. TUI never infers error kind from text. If `error_kind` is missing, default is `exception` (normal `✗` with message tail). `isError: true` from MCP response maps to `exit_code = 1`, `is_error = true`, `error_kind = "exception"`.

### 16.11 `terminal_inline` mechanism

Tool spec for `terminal` sets `render_header = False` (new ToolSpec bool). In ToolPanel.compose, when `render_header=False`, ToolHeader is still mounted but `styles.height = 0` and `styles.display = "none"`. Body renders normally. This replaces v2's `_hidden = True` attr with a declarative spec field; behavior is byte-identical. §11 non-changes claim holds.

### 16.12 Partial-args handling

`primary_arg` rendering happens after `tool_start` is finalized (full args parsed). During the pre-finalize window (streaming JSON args), the header shows the raw tool name + `⠋` spinner only, with no primary-arg preview. Finalize event triggers a single `self._header.refresh()`. This matches v2 behavior for `partial_json.py`-driven streams — no regression.

### 16.13 Retry action scope (P4)

`[retry]` action is wired only for categories where a retry is unambiguous: SHELL, CODE, SEARCH, WEB, MCP. For FILE (read/write/patch), retry is not wired — button hidden — because re-running destructive file ops is dangerous. AGENT has no retry (non-actionable).

Retry implementation requires a new orchestrator hook `agent.retry_last_tool_call(panel_id)`. If unavailable at P4 landing, button renders as visible-but-inert and shows a toast `"retry not available"` on click. No silent no-op.

### 16.14 `edit cmd` action format

`[edit cmd]` populates the input widget with a category-specific retry string:
- SHELL/CODE: raw `args.command` / `args.code`.
- SEARCH: `args.query` as bare text.
- WEB: `args.url` as bare text.
- MCP: not wired (button hidden). User edits via original tool invocation.
Other categories: button hidden. Never serializes full JSON.

### 16.15 Artifacts vs actions — distinction

- **Actions** are verbs: `[copy err]`, `[retry]`, `[edit cmd]`, `[open first]`, `[copy paths]`, `[open url]`, `[copy body]`, `[copy json]`, `[reconnect]`.
- **Artifacts** are nouns (things produced): `[src/app.py]`, `[https://…]`, `[📷 plot.png]`. Clicking = open.
Rendering: when both present, actions first (row 1), artifacts second (row 2). When only one present, it takes row 1.
§0.8 `[open first]` + `[copy paths]` are actions; the underlying file list is an artifact set accessible via `[copy paths]` (clipboard) — no inline artifact row for SEARCH unless `display.search_artifacts_inline = true` (not in v4 config surface; deferred).

### 16.16 `_TOOL_CATEGORY` migration

Existing `_TOOL_CATEGORY` dict in `tool_category.py` becomes the seed for `TOOL_REGISTRY` at module load:
```python
for name, category in _TOOL_CATEGORY.items():
    TOOL_REGISTRY.setdefault(name, ToolSpec(name=name, category=category, ...))
```
Seed specs use per-category defaults (icon, primary_arg nullable) and are overridable by later `register_tool()` calls. Deprecation of `_TOOL_CATEGORY` deferred to a post-v4 cleanup.

### 16.17 Timeline gantt scale — authoritative rule

- Horizontal axis: linear time, `0s` to `max(end_time) - min(start_time)` of the turn's tool calls.
- Bar width in cells: `max(1, round(duration_s / turn_total_s * 60))`.
- Minimum cell = 1 (sub-second calls still visible).
- Terminal width <80: cap axis to 40 cells; <60: overlay refuses to open, shows toast `"terminal too narrow"`.

### 16.18 Export path

`./.hermes/tools_{YYYYmmdd_HHMMSS_μs}.json` relative to the hermes project root (same dir as `.hermes/wdo.txt`). Microseconds included to prevent clobber. Falls back to `$PWD/.hermes/` if project root not detected.

### 16.19 Accessibility / motion

v4 introduces no new animations. Spinner + pulse from v2 honor existing `theme_manager`'s `reduced-motion` class. Microcopy line has no animation (static text, re-rendered on flush). Hint row + error actions respect `high-contrast` class (inherit `--error` / `--accent` variable fallback chain). `test_v4_high_contrast.py` = 4 tests added to P2/P4.

### 16.20 `T` browse-mode binding conflict check

Current browse bindings (from `project_browse_nav_markers`): `]/[/{/}/Alt+Up/Alt+Down/a/A/m/M`. `t/T` is currently unused in browse mode. Reserved for `/tools` overlay activation. Added to `_BROWSE_BINDINGS_GUARD` list in P7. Panel-focus `shift+A` OmissionBar binding does not conflict with browse-mode `A` because panel focus is entered via browse `Enter` which swaps the active key router; browse-mode bindings are disabled once a ToolPanel has focus.

### 16.21 Test impact estimate

- `test_v2_parity.py` (new) — 6 snapshot-equivalent tests.
- Expected existing-test adjustments: ~12 tests across `test_tool_blocks.py`, `test_streaming_tool_block.py`, `test_omission_bar.py` (hint row mount, microcopy widget presence, `a` key remap).
- New test files per §12: ~180 added tests.
- Total projected: ~1714 + 180 − 0 + 12 adjustments = ~1894 TUI tests.

### 16.22 AGENT `primary_arg`

`primary_arg = "thought"` for `think`. `"description"` for `plan`. `"task"` for `delegate`. Header label = first 40 cells of that arg; italic dim; truncation via §2.1 AGENT rule (tail `…`). §0.11 mockup updated to show `reconsider approach` (from `args.thought`), not bare `"think"` — matches §0.23.

### 16.23 Tool-name category override for MCP-wrapped categories

When MCP tool classifies into SEARCH/FILE/WEB via §1.3, icon precedence still uses MCP's server icon (§16.3 step 4 runs before category step 3) **only for the header icon**. The persistent `▸ mcp · {server}` microcopy is orthogonal to category and always renders for MCP.

---

## 15. TL;DR

v4 = v2 + MCP + classifier + microcopy + rich results + real groups + timeline + keys + adaptive flush.
No rail, no TurnPhase, no ResultPill, no rewrite. Every visual change gated by config, defaults off until shown to work.

If any phase starts to look like "v3 again," stop the phase and revisit this spec.
