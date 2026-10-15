# TUI Tool Call UX Review — Pass 3

**Date:** 2026-04-20  
**Status:** Draft v1  
**Scope:** ToolPanel, ToolBlock, StreamingToolBlock, ExecuteCodeBlock, WriteFileBlock,
OmissionBar, ToolHeader, FooterPane, MCP rendering — everything in the current
tool-call pipeline.  
**Excluded from scope:** Browse mode visual markers, footnotes, citations (known backlog).  
**Previous pass:** `tui-tool-ux-pass2-spec.md`

---

## Summary

15 bugs / gaps identified across three severity tiers. Three are silent failures
(P0): MCP has no registered BodyRenderer, footer recovery actions are wired but
dead, and execute_code's syntax-highlighted label is computed but discarded. The
remaining issues fall into functional regressions (ANSI stripped on OmissionBar
re-render, missing top bar on ECB, stale diff colours after skin refresh, phantom
`N/?` denominators) and polish (MCP's permanently-visible microcopy, dual
collapsed state, missing elapsed time, empty ToolGroup badges, confusing `[↑cap]`
semantics, footer emoji, dead CSS).

---

## P0 — Silent failures

### P0-A: No MCP BodyRenderer → silent KeyError on every MCP tool call

**File:** `hermes_cli/tui/body_renderer.py`

`_build_renderers()` has no `ToolCategory.MCP` entry. `BodyPane.__init__` calls
`BodyRenderer.for_category(category)` wrapped in a bare `except Exception`, so the
`KeyError` is swallowed and `self._renderer = None`. MCP tool bodies never get a
renderer. The streaming path (`Text.from_ansi(raw)`) runs fine because it doesn't
go through the renderer, but any finalize pass, copy-body action, or future
renderer-dependent feature silently does nothing for MCP tools.

**Fix:** Register an `MCP` entry in `_build_renderers()`.  
MCP result format is a content-array JSON object: `{"content": [{"type": "text", "text": "..."}]}`.
A dedicated `MCPBodyRenderer.finalize()` should pretty-print the extracted text
array (joining text items with blank lines). For `render_stream_line()` delegate to
`ANSIBodyRenderer` (pass-through). This is a one-day task.

---

### P0-B: Footer recovery actions wired but permanently hidden

**File:** `hermes_cli/tui/tool_panel.py`, `tool_result_parse.py`

`ResultSummaryV4` defines action kinds: `retry`, `edit_cmd`, `reconnect`,
`copy_json`, `open_url`. `FooterPane.update_summary_v4()` checks against
`_IMPLEMENTED_ACTIONS = frozenset({"copy_body", "open_first", "copy_err", "copy_paths"})`.
Every action outside that set is silently dropped. So `retry` is never rendered —
even for timeout errors where it is the most valuable affordance.

The keyboard binding `r` calls `action_retry()` which is not defined anywhere on
`ToolPanel`. A user focused on an errored block presses `r` expecting retry —
nothing happens, no feedback.

**Fix:** Implement `action_retry()` on `ToolPanel`. It should fire an
`app.post_message(RetryToolCall(tool_call_id=self._tool_call_id))` message. Add
`HermesApp.on_retry_tool_call()` handler that re-queues the tool call via the
agent bridge. Add `retry` to `_IMPLEMENTED_ACTIONS`. Show `[r] retry` chip in
`FooterPane` whenever `result_summary.can_retry`. Scope: medium (2–3 days for full
wiring; the UI side is 1 day).

---

### P0-C: execute_code header syntax highlight built, never rendered

**File:** `hermes_cli/tui/execute_code_block.py`, `hermes_cli/tui/tool_blocks.py`

`ExecuteCodeBlock._emit_code_line()` calls `self._header._label_rich = Text.from_ansi(...)`.
But `ToolHeader._render_v4()` calls `header_label_v4()` which reads only
`self._label` (plain string). `_label_rich` is never consulted. The execute_code
header always renders as plain italic text despite the infrastructure being in
place.

This breaks the expected reading experience: users see a plain-text first-line
snippet in the header while the body shows fully syntax-highlighted code. The
contrast is jarring.

**Fix:** Teach `header_label_v4()` (or `ToolHeader._render_v4()`) to check
`self._label_rich is not None` and substitute it for the default formatted label.
The label still needs to be right-truncated to available header width — use
`_label_rich.divide([max_width])` or build a truncated copy. Small, targeted fix.

---

## P1 — Functional regressions and significant gaps

### P1-A: ANSI stripped on OmissionBar re-render

**File:** `hermes_cli/tui/tool_blocks.py` → `rerender_window()`

`rerender_window()` clears `CopyableRichLog` and rewrites from `_all_plain[start:end]`
using `Text(plain)`. Any ANSI markup in the original output (shell colours, syntax
highlights) is gone. The user presses `[↓all]` and their coloured `git diff` output
or pytest run becomes monochrome.

`_all_plain` stores clipboard-safe plain text stripped of ANSI — by design, for
copy operations. For re-render the original rich representation is needed.

**Fix:** Add `_all_rich: list[Text]` alongside `_all_plain: list[str]` in
`StreamingToolBlock`. `_flush_pending()` appends both. `rerender_window()` reads
`_all_rich` for display. Memory impact: `Text` objects are heavier than `str` but
the cap means at most ~200 + overflow are stored; acceptable. `WriteFileBlock` and
`ToolBlock` also need the dual list. `RefreshSkin` path for `StreamingToolBlock`
needs to re-apply the new Pygments theme — this is a harder sub-problem (the raw
ANSI bytes are the source of truth for SHELL output; only Pygments-highlighted
content needs re-theming). Proposed two-tier storage:

```
_all_rich_shell: list[Text]   # Text.from_ansi(raw) — fixed at write time
_all_rich_code:  list[Text]   # re-highlighted from _all_plain on theme change
```

---

### P1-B: ExecuteCodeBlock missing top OmissionBar

**File:** `hermes_cli/tui/execute_code_block.py`

`StreamingToolBlock` mounts both `OmissionBar(position="top")` and
`OmissionBar(position="bottom")` at `on_mount()`. `ExecuteCodeBlock` only lazily
mounts a bottom bar in `OutputSection._flush_pending()` — and never a top bar.
Once `OutputSection` has more than 200 lines and the user presses `[↓all]`, they
cannot scroll back up past line 200. The `[↑all]` / `[↑+50]` affordances don't
exist.

**Fix:** Mount both bars in `OutputSection.on_mount()` (same pattern as
`StreamingToolBlock`). Top bar: `compose()` above `CopyableRichLog`. Wire
`_refresh_omission_bars()` to both.

---

### P1-C: FILE microcopy shows `N/?` — denominators never populated

**File:** `hermes_cli/tui/streaming_microcopy.py`

The FILE microcopy template is `▸ {lines}/{total_lines} lines · {bytes}/{total_bytes}`.
`StreamingState.total_lines` and `total_bytes` default to `None`, rendering as `?`.
No code path calls `state.set_total(lines=…, bytes=…)`. The user always sees
`▸ 47/? lines · 12kB/?` — the denominators suggest progress-to-completion data
that is never populated.

**Fix (A — correct):** Populate totals. For `write_file`, the JSON args contain
`content` whose character count can be used to estimate bytes. For `read_file`,
the tool result `bytes_read` field (from `ResultSummaryV4`) is available at
completion but not during streaming. Best option: at stream start, set
`total_bytes` from `len(args["content"].encode())` and `total_lines` from
`args["content"].count("\n")`. Wire in `WriteFileBlock.set_args()`.

**Fix (B — simpler):** Drop the denominator from the FILE template.
`▸ 47 lines · 12kB` is clean and honest. Remove the `/?` display entirely.

Fix B is the safe path; fix A is the aspirational path. Recommend Fix B first
since the streaming total is only available for write operations anyway.

---

### P1-D: MCP microcopy permanently visible after completion

**File:** `hermes_cli/tui/tool_blocks.py` → `_clear_microcopy_on_complete()`

An explicit guard `if spec.category == ToolCategory.MCP: return` prevents
clearing the microcopy line for MCP tools. The rationale is "MCP provenance line
persists." But every completed MCP block therefore shows a dim `▸ mcp · {server}`
line at the top of its body in perpetuity. This reads as "still running" to users
because microcopy elsewhere only appears during active streaming.

The provenance information (which MCP server) is already in the block's
left-border colour (`#9b59b6`) and its `mcp:{server}` chip in the footer.
Repeating it as a body-level microcopy line after completion is redundant noise.

**Fix:** Remove the `ToolCategory.MCP` guard from `_clear_microcopy_on_complete()`.
The provenance is preserved in the footer chip. If the MCP server name must
survive in the body, encode it in the `ToolHeader` label slot
(`microcopy_slot_right`) at completion rather than leaving the streaming-style
microcopy line permanently.

---

### P1-E: No elapsed time on running or completed tool calls

**Gap:** Every tool block shows only its content. There is no indication of
(a) how long a currently-running tool has been executing, or (b) how long a
completed tool took. For a shell command that takes 40 seconds the user has
no feedback other than the spinner continuing to spin.

This is especially bad for AGENT category tools (delegation/orchestration)
which can run for minutes with no progress signal except the shimmer animation
inside the block.

**Fix:** Add a duration display to the `ToolHeader` right-side label slot.

- **Running:** `_elapsed_timer` starts at `tool_gen_start`; updates every 2s via
  `set_interval(2, ...)`. Renders as `12s` (under 60s) or `1m 04s` (60+s).
  Appended to the right of the header label in dim style.
- **Completed:** Duration frozen at completion time. Shown permanently in dim
  style (e.g. `42s`). Very fast calls (<1s) show nothing.

The timer must be cancelled at `watch_agent_running(False)` to avoid orphaned
timers. This does NOT require a new widget — just a `_start_time: float` on the
block and a repeating timer that calls `header.update_elapsed(s)`.

---

### P1-F: ToolGroup shows no child count when collapsed

**File:** `hermes_cli/tui/tool_blocks.py` → `ToolGroup` / `tool_panel.py`

When a `ToolGroup` collapses, it shows the first child tool's header. There is
no visual indicator that the group contains multiple tools. A user looking at a
collapsed group sees what appears to be a single file write, not a batch of 5
file writes. The browse counter (`_browse_total`) knows the total but this
information is not surfaced on the group header.

**Fix:** Add a right-aligned badge to the `ToolGroup` header when `_child_count > 1`:
`… +4`. Format: `[dim]… +{n-1}[/dim]` appended to the right label slot.
Updated when children are added (the group header is refreshed at each child
addition anyway via `_update_group_header()`).

---

### P1-G: Dual collapsed state (ToolHeader vs ToolPanel) — correctness risk

**File:** `hermes_cli/tui/tool_blocks.py` → `ToolHeader`, `tool_panel.py` → `ToolPanel`

`ToolHeader.collapsed: reactive[bool] = reactive(True)` and
`ToolPanel.collapsed: reactive[bool] = reactive(False)` are separate reactives.
`ToolPanel.action_toggle_collapse()` syncs them. But `ToolHeader.on_click()`
calls `parent.toggle()` on the block (not the ToolPanel) — in the current code
that resolves to `ToolPanel.action_toggle_collapse()` if parent is ToolPanel, but
the comment `# v2 flags — kept for parity when tool_panel_v4=False` signals that
this code existed before ToolPanel wrapping and was never fully removed.

There are now two code paths that can set `ToolHeader.collapsed` independently of
`ToolPanel.collapsed`, creating potential state divergence (chevron shows `▸` but
body is visible, or vice versa).

**Fix:** Remove `ToolHeader.collapsed` reactive entirely. Make the chevron purely
a function of `ToolPanel.collapsed` — `ToolHeader.update_from_panel(collapsed: bool)`
called by `ToolPanel.watch_collapsed()`. The header has no state; it reflects the
panel's state. This simplifies the logic and removes the divergence risk.

---

## P2 — Polish and consistency

### P2-A: `[↑cap]` button label is opaque

The bottom OmissionBar button labelled `[↑cap]` means "reset to the default
200-line visible window starting from line 0." The word "cap" is jargon from the
implementation. A user pressing it for the first time doesn't know what it does.

**Fix:** Rename to `[reset]` or `[top 200]`. Tooltip (shown in the focus hint
row when ToolPanel is focused) should read `reset: back to first 200 lines`.

---

### P2-B: WriteFileBlock never mounts OmissionBar — focus hint shows dead bindings

`WriteFileBlock` inherits `ToolBodyContainer` but creates no `OmissionBar`. It
accumulates lines in `_all_plain` and renders all of them. For large files
(>200 lines) the body is unbounded but the focus hint row still shows `+/-/*`
bindings that silently no-op. Users get no feedback when these keys do nothing.

**Fix:** Either (a) cap `WriteFileBlock` output at `_VISIBLE_CAP` and mount dual
OmissionBars (consistent with `StreamingToolBlock`), or (b) hide `+/-/*` in the
focus hint when `_omission_bar_bottom_mounted=False`. Option (b) is 10 lines;
option (a) is correct long-term.

---

### P2-C: Dead `--flash-complete` CSS class

`hermes.tcss` declares `ToolHeader.--flash-complete { background: $success 18%; }`
but `flash_complete()` delegates to `flash_success()` which applies `--flash-success`
(different class). `--flash-complete` is never applied.

**Fix:** Delete the `--flash-complete` rule from `hermes.tcss`. Or unify:
rename `flash_success` to `flash_complete` everywhere and keep only one rule.

---

### P2-D: StreamingToolBlock diff colours stale after skin refresh

`StreamingToolBlock.refresh_skin()` skips body re-render (correct — re-rendering
streaming output is expensive and loses ANSI). But `_diff_bg_colors()` caches
`diff-add-bg` / `diff-del-bg` CSS variable values at render time. After a skin
change the streaming block retains old diff background colours.

Only static `ToolBlock` re-renders on skin refresh and picks up new colours.

**Fix:** In `StreamingToolBlock.refresh_skin()`, call `_diff_bg_colors()` again
to refresh the stored colour values. On next `_flush_pending()` the new colours
are used for any future diff lines. Historical lines in the RichLog retain old
colours (acceptable — same tradeoff as not re-rendering). One line fix.

---

### P2-E: Footer uses mismatching emoji glyphs

`FooterPane` renders `📎` (paperclip), `🔗` (link chain), `🖼` (picture frame)
as artifact type icons. These are multi-codepoint emoji that render as double-width
or placeholders in most terminal fonts. The rest of the UI uses ASCII + nerd-font
glyphs or plain Unicode box-drawing characters.

**Fix:** Replace with single-codepoint Unicode or nerd-font glyphs:
- `📎` → `⊕` (attachment, generic) or `󰈙` (nf-md-file_link)
- `🔗` → `⧉` (two-box link symbol) or `󰈍` (nf-md-link_variant)
- `🖼` → `⊞` or `󰻃` (nf-md-image)

Guard behind `tool_icon_mode` config (already exists): emoji mode gets the emoji,
nerdfont gets nerd glyphs, ascii gets `[A]`/`[L]`/`[I]` brackets.

---

### P2-F: `collapse_lines` binding appears broken at default cap

`action_collapse_lines()` floors the visible window at `max(_VISIBLE_CAP, ve - _PAGE_SIZE)`.
When `ve == _VISIBLE_CAP == 200` and `vs == 0`, the floor is `max(200, 200-50) = 200`
— no change occurs. The user pressing `-` repeatedly sees nothing happen once at
the default window. Looks like a dead key.

**Fix:** When already at the default window (`vs == 0` and `ve == _VISIBLE_CAP`),
`action_collapse_lines()` should provide feedback. Options:
(a) Flash the OmissionBar briefly to indicate "already at minimum."
(b) Only show the focus hint `+/-/*` when the block has more than `_VISIBLE_CAP`
lines (so `-` never appears as an option when already minimal). Option (b) is cleaner.

---

### P2-G: ThinkingWidget vs AGENT shimmer — two competing "thinking" visuals

`ThinkingWidget` (global between-turn spinner) and `AGENT` category
`_thinking_shimmer()` microcopy are independent systems. When an orchestration
agent calls `delegate_task` or `think`, both can be visible at the same time:
the global spinner at the top of the output and a shimmer animation inside the
AGENT tool block. They use different animations (lerp_color wave vs
`AnimationClock` pulse) with no shared vocabulary.

**Fix:** When an AGENT tool block is streaming, suppress the global
`ThinkingWidget` (or replace it with "↳ delegating…" microcopy). Wire via a
`HermesApp._thinking_suppressed_by_tool: str | None` attribute: set on
`tool_gen_start` for AGENT category tools, cleared on `tool_complete`. In
`watch_agent_running(True)`, skip showing `ThinkingWidget` when suppressed.

---

## Summary Table

| ID | Severity | File(s) | Description | Est. |
|----|----------|---------|-------------|------|
| P0-A | Silent failure | body_renderer.py | No MCP BodyRenderer → KeyError swallowed | 0.5d |
| P0-B | Silent failure | tool_panel.py, cli.py | Footer retry/reconnect actions dead | 2d |
| P0-C | Silent failure | execute_code_block.py, tool_blocks.py | `_label_rich` built, never rendered | 0.5d |
| P1-A | Regression | tool_blocks.py | ANSI lost on OmissionBar rerender | 1.5d |
| P1-B | Functional gap | execute_code_block.py | ECB missing top OmissionBar | 0.5d |
| P1-C | Misleading | streaming_microcopy.py | FILE microcopy `N/?` denominators | 0.5d |
| P1-D | Stale state | tool_blocks.py | MCP microcopy permanently visible | 0.25d |
| P1-E | Missing feature | tool_blocks.py, tool_panel.py | No elapsed time on running/completed calls | 1d |
| P1-F | Missing info | tool_blocks.py | ToolGroup no child count badge when collapsed | 0.5d |
| P1-G | Correctness | tool_blocks.py, tool_panel.py | Dual ToolHeader/ToolPanel collapsed state | 0.5d |
| P2-A | UX clarity | tool_blocks.py | `[↑cap]` label opaque | 0.25d |
| P2-B | Inconsistency | write_file_block.py | WriteFileBlock missing OmissionBar / dead hints | 0.5d |
| P2-C | Dead code | hermes.tcss | `--flash-complete` CSS never applied | 0.1d |
| P2-D | Visual bug | tool_blocks.py | Streaming diff colours stale after skin refresh | 0.1d |
| P2-E | Inconsistency | tool_panel.py | Footer emoji break alignment in many terminals | 0.25d |
| P2-F | Dead key | tool_blocks.py | `collapse_lines` appears broken at default cap | 0.25d |
| P2-G | Confusion | app.py, tool_blocks.py | ThinkingWidget vs AGENT shimmer conflict | 0.5d |

---

## Recommended implementation order

1. P0-A (register MCP renderer) — isolated, low risk, unblocks MCP UX
2. P0-C (use `_label_rich` in header) — isolated, high-visibility improvement
3. P1-C (drop `/?` denominators from FILE microcopy) — 10-line fix, immediate polish
4. P1-D (MCP microcopy clear on complete) — 3-line fix
5. P2-C, P2-D — dead CSS + diff colour refresh — trivial cleanup
6. P1-B (ECB top OmissionBar) — contained, extends existing pattern
7. P1-E (elapsed time) — new feature, medium scope, high user value
8. P1-F (ToolGroup child count badge) — cosmetic, contained
9. P1-G (unify collapsed state) — refactor risk; needs targeted tests
10. P0-B (retry action) — largest scope; depends on agent bridge wiring
11. P1-A (ANSI preservation on rerender) — requires dual-list storage refactor
12. P2-A/B/E/F/G — remaining polish items
