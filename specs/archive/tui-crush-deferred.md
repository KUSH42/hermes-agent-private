# TUI — Crush-Inspired Deferred Features

**Date**: 2026-04-20  
**Source**: Audit of `~/Documents/prog/crush`  
**Status**: Not scheduled — parked for future consideration

---

## Medium-Effort (need design work before spec)

### M1 — Nested Agent Tool Tree

**What crush does**: When the agent spawns a sub-agent or agentic-fetch tool, crush renders the parent tool call as a tree root with child tool calls as branches (lipgloss/v2/tree, rounded-corner enumerator). Sub-agent's own tool calls appear indented under the parent and auto-switch to compact (single-line header) mode.

**Porting challenge**: Requires tracking parent-child tool-call ID relationships in the message stream. The Claude API sends `tool_use` blocks with a `tool_call_id` but no explicit parent pointer — need to infer nesting from timing/call stack. Textual widget nesting (a `ToolBlock` mounted inside another `ToolBlock`) works but the collapse affordance becomes ambiguous.

**Effort estimate**: 2 sessions. Needs message-stream analysis + new `ToolGroup` container widget.

---

### M2 — Compact / Responsive Layout

**What crush does**: Auto-switches to compact mode when terminal < 120 cols or < 30 rows. In compact mode: sidebar collapses, tool blocks go to single-line header-only rendering, session details become a tap-to-open overlay. Breakpoints applied on every resize event.

**Porting challenge**: Hermes already has browse mode and a sidebar toggle. A clean compact mode needs a `compact: reactive[bool]` on `HermesApp` + every tool block and panel responding via `COMPONENT_CLASSES`. Risk of interfering with existing browse-mode CSS selectors and the omission bar.

**Effort estimate**: 1–2 sessions. Primarily CSS + reactive propagation, but high regression risk.

---

### M3 — Split / Unified Diff Toggle in Permission Dialog

**What crush does**: The file-edit permission modal renders the full diff inline with toggle (`t` key) between unified and side-by-side layout. Side-by-side auto-selected when terminal ≥ 140 cols. Supports horizontal scroll (`H`/`L`). Fullscreen toggle (`f`).

**Porting challenge**: Hermes doesn't currently have a permission approval dialog (Claude API handles permissions server-side). This feature only makes sense if we add a human-approval step for file writes. The diff rendering itself (hermes already has diff blocks) is easy; the dialog scaffolding and permission intercept is not.

**Effort estimate**: 3+ sessions. Requires permission intercept layer first.

---

### M4 — Per-Tool Gradient Spinner Identity

**What crush does**: Each tool call gets a spinner whose character set is deterministically seeded from an xxh3 hash of the tool-call ID, and whose two gradient colors cycle continuously at 20 fps. The same tool always looks visually distinct from concurrent tools.

**Porting challenge**: Hermes spinners are currently shared via `AnimationClock` and use a single spinner character sequence per category. Adding per-block animated color cycling without burning CPU for many concurrent blocks needs careful batching. The `_pulse_t` pattern in `PulseMixin` could be extended per-block.

**Effort estimate**: 1 session. Moderate — mainly animation plumbing.

---

## Hard (significant architectural work)

### H1 — Mouse Text Selection (Drag / Double-Click / Triple-Click)

**What crush does**: Full GUI-style selection over the chat pane. Single-click starts drag, double-click selects word, triple-click selects line. Mouse-up auto-copies selection to clipboard. Rendered with cell-level `AttrReverse` style over the Ultraviolet screen buffer.

**Porting challenge**: Textual's mouse events are per-widget, not per-cell of a composed layout. Selection that spans multiple `Static`/`RichLog` widgets (e.g., across a code block and prose) requires a virtual coordinate model layered over all output widgets. `RichLog.lines` is accessible but the mapping from Textual `event.x/y` to a character offset in a wrapped, ANSI-styled log line is non-trivial. Would likely need a custom screen-buffer overlay.

**Effort estimate**: 4–6 sessions. High complexity, high regression risk. Defer until Textual exposes lower-level mouse selection APIs.

---

## Rejected / Already Have

| Feature | Reason |
|---------|--------|
| Syntax highlighting | Already have (Pygments per-line + rich.Syntax) |
| Markdown rendering | Already have (ResponseFlowEngine) |
| Inline image display | Already have (kitty + halfblock + sixel) |
| Inline media player | Already have (mpv + InlineMediaWidget) |
| Autocomplete | Already have (fuzzy + ghost text) |
| Context menu | Already have (right-click path context menu) |
| History search | Already have (Ctrl+F overlay) |
| Turn undo/retry | Already have (UndoConfirmOverlay) |
| Browse mode | Already have (anchor nav, gutter pips) |
| Animation overlay | Already have (drawille + 20 engines) |
