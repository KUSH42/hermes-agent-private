# Tool Call System — Design & UI/UX Audit

**Date:** 2026-04-25
**Scope:** hermes-agent TUI tool call rendering pipeline (ToolBlock, StreamingToolBlock, body renderers, PlanPanel, FooterPane, header signals)
**Method:** Code traversal (explore agent) + 3 live screenshots (`Screenshot from 2026-04-25 05-26-11/05-28-31/05-28-41.png`)
**Branch:** `feat/textual-migration` @ `802a91940`

---

## TL;DR — top 10 issues ranked by user impact

| # | Issue | Severity | Where |
|---|-------|----------|-------|
| 1 | Action chips (`[o] open first  [c] copy body`) break the gutter — they render at column 0, not under the tool indent. Reads as orphan UI, not as part of the tool block above. | **HIGH** | `tool_blocks/_footer.py`, screenshots all 3 |
| 2 | `completed 1m ago` printed on every tool block, even when 5 tools share the same minute. Massive vertical noise. | **HIGH** | `tool_blocks/_block.py` body text |
| 3 | Search/web tools whose body is empty still render a footer with `[c] copy body` — chip refers to nothing. | **HIGH** | screenshot 05-26-11 (search · 1 line · empty body · footer) |
| 4 | Tail right-edge format `✓ 11.8kb · · 1.3s` — the two middle `·` look like a half-rendered spinner / placeholder dots. They are separators, but read as broken state. | **MEDIUM** | `_header.py` chevron+chip placeholders |
| 5 | Reasoning row vs tool row use **completely different visual languages** — Reasoning is a 1-line green bar with chevron; tools are 5-line blocks. No shared frame. | **MEDIUM** | `widgets/reasoning_panel.py` vs `tool_blocks/_block.py` |
| 6 | Each tool block consumes ~6 vertical lines for ~0 content (icon row + args + completed + size + filename + footer). Density is far below what the data warrants. | **HIGH** | `tool_blocks/_block.py` layout |
| 7 | Filename line (orange `__init__.py`) is repeated on every read/write tool but **never linkable** in the screenshot — looks like a label, not an affordance. | **MEDIUM** | body renderers `read.py`, `write.py` |
| 8 | Nameplate scrambled at startup (`‡ Hermes`, `> AS DWAW` instead of `> ASSISTANT`) — visible bug, currently being debugged in this session. | **HIGH** (bug) | `widgets/__init__.py` AssistantNameplate |
| 9 | Streaming indicator (bottom-right `● streaming`) is the only signal a turn is in progress — easily missed; no top-of-pane phase chip. | **MEDIUM** | `widgets/status_bar.py` |
| 10 | `[o] open first` / `[c] copy body` / `[p] copy paths` / `[E] edit cmd` use **inconsistent capitalization** for the bracketed key (lowercase `o/c/p/y` vs uppercase `E`). Breaks scanability. | **LOW** | `_footer.py` action labels |

---

## 1. Visual hierarchy & density

### Observed (screenshot 05-28-41)
A single `read` tool occupies these lines:

```
        📄 read                                    ✓ 11.8kb  · ·  1.3s
offset: 685  limit: 250
completed 1m ago
11.8kb
📄 __init__.py
[o] open first    [c] copy body
```

Six lines for a file read whose entire payload is `(11.8kb at /…/__init__.py)`. The header right-tail already says `✓ 11.8kb · · 1.3s`; line 4 (`11.8kb`) duplicates it; line 3 (`completed 1m ago`) duplicates info implied by `1.3s`; line 5 (`__init__.py`) is the same path the parent tool already labelled.

### Recommendations
- **Collapse args + size + completed into a single sub-line** under the header, or eliminate entirely when the header tail conveys it. Target: 2 lines per completed tool (header + footer), not 6.
- **Drop `completed Nm ago`** — duration is already in the right-tail. If a long-ago timestamp matters, surface it on hover/focus only.
- **Fold the filename row into the header label** when the tool is file-scoped: header becomes `📄 read  __init__.py  offset 685  limit 250` instead of duplicating across 3 lines.

---

## 2. Footer / action chips

### Observed
Action chips render at **column 0**, not aligned to the tool gutter:

```
        📄 read                  …
offset: 685
…
[o] open first    [c] copy body          ← starts at col 0, breaks the column
```

Tool body content (`offset: 685`, `completed 1m ago`) sits at col 0 too, but the icon `📄 read` is indented ~8 cells. The header's left edge and the footer's left edge **don't share a vertical line** — there is no visual frame containing the tool.

Additionally:
- Footer is **always rendered**, even on collapsed/empty tools (search row in 05-26-11 has `[c] copy body` with no body to copy).
- Chip key brackets mix case: `[o]` `[c]` `[p]` `[y]` lowercase, but `[E] edit cmd` uppercase. No semantic reason — `e` and `E` collide with each other.
- 9 possible action kinds compete for one row width; truncation strategy not documented (per audit).

### Recommendations
- **Indent the footer to match the header label** so the tool reads as a single block. Or: draw a left-edge gutter rule from header to footer to physically connect them.
- **Suppress the footer when no actions are interactive** — empty body → no `[c] copy body`. No file → no `[o] open first`.
- **Normalize key case** to lowercase across all chips (`[e] edit cmd`); reserve uppercase for modified keys (`[Y]` = yank with confirm).
- **Show chips only on focus/hover** (already partially implemented for collapsed strip — extend to expanded state). Keeps default density low; affordances appear on demand.

---

## 3. Header right-tail (`✓ 11.8kb  · ·  1.3s`)

### Observed
The right-edge tail uses `·` as a separator between segments. With segments dropped under width pressure, two adjacent separators can appear with nothing between them: `✓ 11.8kb · · 1.3s` — reads as `[done] [11.8kb] [missing] [missing] [1.3s]`.

### Recommendations
- **Collapse adjacent separators** when the segment between them drops. Render `✓ 11.8kb · 1.3s`.
- **Reserve `·` for live signals only** (e.g. spinner placeholder) and use a different glyph (` ` or `›`) for dropped-segment slots.
- The chevron placeholder on non-collapsible tools (`·` in dim) shares this glyph — currently indistinguishable from a separator.

---

## 4. Reasoning widget vs tool widget — language mismatch

### Observed (05-28-41)
```
        📖 Reasoning  1L  ▶                            ← thin green bar, full width
        📄 read                       ✓ 11.8kb · · 1.3s ← 6-line block
```

Reasoning collapses to a **single horizontal bar** with chevron-on-right. Tools collapse to a **header-only row** but never to a bar. Visually they are unrelated despite playing similar roles ("model did a thing").

### Recommendations
- **Pick one collapsed visual** for both — either both are 1-line bars or both are header-rows. Inconsistency forces re-learning.
- If keeping both, reuse the reasoning bar style for `--completing` tools that auto-collapse, so the transition feels intentional.

---

## 5. State legibility

### Observed (05-26-11, mid-stream)
- Bottom-right shows `● streaming` (small, dim).
- Top of pane shows nothing about phase (thinking? tool-running? generating?).
- `^C interrupt · Esc dismiss` line appears above status bar — the only sign that interrupt is available.
- Tool blocks above don't visually distinguish "still running" from "completed 10s ago" except via the spinner glyph.

### Recommendations
- **Surface the streaming/thinking phase at the top of the response area** (already addressed in audit1 phase legibility spec — verify it's wired to the visible pane).
- **Pending vs. running state** needs a per-tool affordance — currently the only difference is `completed Ns ago` vs spinner. Add a left-gutter color band that's distinct for pending (dim) / running (accent pulse) / done (success) / error (red).

---

## 6. Bidirectional nav: PlanPanel ↔ ToolPanel

### Observed
Plan entries can scroll-to-tool on click. Reverse direction (focus a tool → highlight its plan entry) does not exist. With many tools, user loses orientation.

### Recommendations
- Mirror the focus signal — when a ToolBlock receives focus, send `plan_panel.highlight(tool_id)`.

---

## 7. Empty-body tools

### Observed (05-26-11)
```
        🔍 search                            ✓ 1 line · · 6.0s
query: nameplate scrambled startup
completed 10s ago

[c] copy body                                ← copy what?
```

Search returned 1 line. The body is empty (or so dim it's invisible). Footer offers `[c] copy body`.

### Recommendations
- **Render the 1 line inline** (one of the existing fallback patterns) instead of suppressing it entirely.
- **Hide `[c] copy body`** when body is empty.
- For search specifically, hoist the result count into the label: `🔍 search · 1 result` (or 0).

---

## 8. Nameplate startup scramble (visible bug)

### Observed (all 3 screenshots)
- Title bar: `‡ Hermes` (`‡` is fallback for missing glyph).
- Bottom-left input nameplate: `> AS DWAW` (should be `> ASSISTANT` or similar).

This is the bug under investigation in the captured session. Not a design issue per se, but the `_init_decrypt` scramble animation is leaking final-frame characters and/or the decrypt sequence isn't completing on first paint.

Pointer: `hermes_cli/tui/widgets/__init__.py` AssistantNameplate, `_NP_POOL` and `_NPState` enum (line ~646 per the user's grep). Likely the decrypt timer is started before the widget is mounted, so the first tick reads scrambled state as final.

---

## 9. Color & tone consistency

### Observed
- Filename rows: orange (`__init__.py`).
- Header label: white/bold.
- Tail glyphs: green (`✓`), gray (`·`), white (size/duration).
- Action chip brackets: cyan (`[o]`), text white.
- Reasoning bar: green tint.
- Footer separator dots: gray.

Five distinct color roles, but no palette legend. The orange filename in the body is the **only** orange in the pane, so it draws the eye to the wrong thing — the user reads "filename" before "tool ran successfully."

### Recommendations
- **Reserve orange for warnings**, not for filenames. Use it for slow tools, retries, partial failures.
- **Make filenames link-blue (cyan)** — matches the chip key style and signals "clickable."

---

## 10. Specs / decisions to preserve

These were deliberate per the merged audits — don't undo:

- Binary collapse model (no `detail_level`).
- Drop-order priority (exit code > chevron > hero > diff > duration > linecount > chip > stderr > remediation > flash).
- Category-specific action filtering (shell→retry+stderr, file→open, web→open+copy).
- `SkinColors` resolved at mount via `from_app(app)`.
- OmissionBar 80% warn threshold.

---

## Suggested next-spec candidates (priority order)

1. **Tool block density pass** — collapse the 6-line block to 2 lines (header + optional footer). Target: `completed Nm ago`, redundant size, redundant filename all gone.
2. **Footer alignment + suppression** — gutter-align actions to header indent; hide footer when no actions are interactive.
3. **Tail separator collapse** — drop adjacent `·` when segment between them drops.
4. **Reasoning ↔ tool collapsed-state unification** — pick one visual for "collapsed thing the model did."
5. **Filename color reassignment** — cyan for files/links, orange for warnings only.
6. **Nameplate scramble fix** — current bug, not a design issue.
7. **Bidirectional Plan ↔ Tool focus** — mirror highlight from tool focus to plan entry.

---

## Appendix — file pointers

- Header: `hermes_cli/tui/tool_blocks/_header.py:195-400` (chip composition, drop order)
- Block: `hermes_cli/tui/tool_blocks/_block.py` (collapse threshold, body display)
- Footer: `hermes_cli/tui/tool_blocks/_footer.py:89-100` (action strip)
- Streaming: `hermes_cli/tui/tool_blocks/_streaming.py` (OmissionBar, ToolTail)
- Grammar: `hermes_cli/tui/body_renderers/_grammar.py:40-100` (SkinColors)
- Plan panel: `hermes_cli/tui/widgets/plan_panel.py:1-150`
- Reasoning panel: `hermes_cli/tui/widgets/reasoning_panel.py`
- Nameplate (bug): `hermes_cli/tui/widgets/__init__.py:685` (AssistantNameplate)
