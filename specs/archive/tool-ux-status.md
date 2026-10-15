# Tool Call UX Status Tracker

**Last updated:** 2026-04-20  
**Branch:** feat/textual-migration

Tracks which tool categories/tools have been visually tested, confirmed working, or still need attention.

---

## Tool Categories

| Category | Classifier | Header | Body | Args Row | Linkify | Result Feed | Status |
|----------|-----------|--------|------|----------|---------|-------------|--------|
| SHELL (`bash`, `terminal`) | ✅ | ✅ `$` prefix, italic cmd | ✅ ANSI output | ✅ env/cwd | ✅ | streams live | ✅ Confirmed |
| FILE (`read_file`, `str_replace_editor`, etc.) | ✅ | ✅ dir/file path rendering | ✅ syntax highlight | ✅ content chars/lines | ✅ | streams live | ✅ Confirmed |
| SEARCH (`web_search`, `Grep`) | ✅ | ✅ bold query, no quotes | ✅ now feeds result lines | ✅ glob/filter | ✅ | ⚠ result fed at complete (not streamed) | ✅ Fixed |
| WEB (`WebFetch`, `web_extract`, `WebSearch`) | ✅ | ✅ dim scheme + bold host | ✅ now feeds result lines | ✅ headers | ✅ | ⚠ result fed at complete (not streamed) | ✅ Fixed |
| CODE (`NotebookEdit`, etc.) | ✅ | ✅ | ✅ | ✅ | ✅ | streams live | ✅ |
| AGENT (`Task`, `Agent`) | ✅ | ✅ italic dim thought | — | ✅ task text | — | — | ✅ |
| MCP (any `mcp__*` tool) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ `server` suffix | ✅ Fixed |
| UNKNOWN (fallback) | ✅ | ✅ | ✅ | — | ✅ | streams live | ✅ |

---

## Feature Completeness

| Feature | Status | Notes |
|---------|--------|-------|
| Click to expand/collapse | ✅ | All ToolPanel-wrapped blocks toggle on click; `_has_affordances` bypassed |
| Args row on expand | ✅ | Non-primary args shown above body at `complete()` |
| Path/URL underline linkify | ✅ | `_linkify_text` in `append_line` + rerender paths |
| In-TUI click → open URL | ✅ | `CopyableRichLog.on_click` → `LinkClicked` → `_open_external_url` |
| OSC8 URL hyperlinks | ✅ | `inject_osc8` extended for `https?://` URLs |
| MCP microcopy " server" suffix | ✅ | `streaming_microcopy.py` fixed |
| Category header bold non-italic | ✅ | Query labels: bold, no italic, no surrounding quotes |
| SEARCH/WEB body not empty | ✅ | `result_lines` fed via `close_streaming_tool_block` in `cli.py` |
| Microcopy line count / kB | ✅ | All categories have live streaming microcopy |
| Adaptive flush (idle drop to 10Hz) | ✅ | §3.4 in tool panel v4 |
| OmissionBar [--][-][+][++] | ✅ | Binary expand cap controls |
| Browse anchor navigation | ✅ | `[`/`]` any, `{`/`}` code, `Alt+↑↓` turns |
| Browse visual markers/pips | ✅ | Gutter pips + turn rule + minimap |
| Diff rendering (++/-- colors) | ✅ | |
| Inline media (audio/video/YouTube) | ✅ | `InlineMediaWidget` + `MpvController` |

---

## Tools Still Needing Manual Testing

These are configured in the classifier/registry but haven't been visually confirmed
with real agent runs:

| Tool | Category | What to check |
|------|----------|---------------|
| `NotebookEdit` | CODE | Body rendering, args row |
| `mcp__linear__*` | MCP | MCP provenance display, args row |
| `mcp__github__*` | MCP | GitHub MCP — provenance, body content |
| `mcp__memory__*` | MCP | Memory tool body |
| `WebFetch` (large doc) | WEB | Body truncation + OmissionBar |
| `web_search` (many results) | SEARCH | Multi-page result feed, OmissionBar |
| `str_replace_editor` (multi-hunk diff) | FILE | Diff rendering correctness |
| `Task` (nested agent) | AGENT | Inline task display |
| Streaming SEARCH (if ever) | SEARCH | Would use live append instead of result_lines |

---

## Known Limitations

- **SEARCH/WEB body**: result fed as batch at `complete()` via `result_lines`, not as live
  streaming lines. This is correct behavior (API returns single result blob), but means
  microcopy shows `0 lines · 0B` during execution then populates on complete.

- **Truncated path links**: `_line_links` fallback covers clicking anywhere on a line with
  a truncated path. Span-level precision requires unwrapped line display.

- **MCP streaming microcopy**: Shows `▸ mcp · <server>` during streaming. No line count
  (MCP tools don't stream output lines). This is correct by design.
