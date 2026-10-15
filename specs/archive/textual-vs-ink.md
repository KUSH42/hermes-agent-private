# Textual vs Ink — What We Have That Ink Cannot Reach

> Ink (React for terminals) is fine for forms, menus, and progress bars.
> For a streaming AI agent UI, the gap is structural, not a matter of effort.

---

## 1. O(viewport) virtual rendering

`VirtualCompletionList` renders only the visible rows via `render_line(y)`, returning raw `Strip`/`Segment` arrays. 10 000+ fuzzy candidates at 60 fps, zero React reconciler overhead.

Ink re-renders the full component tree on every state change. Virtualization in Ink is a bolted-on hack that fights the model; it will always carry reconciler cost for every keystroke.

---

## 2. Cell-level animation primitives

`PulseMixin` — 15 Hz sinusoidal single-glyph breathe.  
`shimmer_text()` — traveling color wave across an arbitrary `Rich.Text` span.  
`ThinkingWidget` — full-width block-density sweep (`░▒▓`) via `render_line()`.  
`lerp_color()` — pure RGB interpolation used for countdown bars (`$primary → $warning → $error`).  
All gated behind a `reduced-motion` CSS class with a single selector block.

Ink has no interpolation primitives. You hand-roll `setInterval` + React state updates and pay reconciler cost on every tick. The cell-level `Segment` path (`render_line`) simply does not exist in the React model.

---

## 3. Multi-overlay stacking with deadline-compensated pause/resume

`CountdownMixin.pause_countdown()` stores `_pause_start`; `resume_countdown()` advances the deadline by elapsed pause time. Priority order is enforced in `app.py` watchers:

```
UndoConfirm > Approval > Clarify > Sudo > Secret > HistorySearch > Keymap
```

When an agent overlay activates, `_dismiss_floating_panels()` auto-dismisses `HistorySearch` and `Keymap`. Lower-priority countdowns pause; they resume on dismiss.

Ink has no layer/z-index concept. Multi-widget state machines like this require global state and manual coordination — there is no structural enforcement.

---

## 4. CSS layer system with true z-ordering

`HermesApp.LAYERS = ("default", "overlay")`. `ContextMenu` declares `layer: overlay` in its `DEFAULT_CSS`, painting above every default-layer widget regardless of mount order. Priority `BINDINGS` intercept keys before any lower-layer widget sees them.

Ink has no equivalent. "Overlays" are DOM-order hacks.

---

## 5. Full CSS theming with component variables and hot reload

`ThemeManager` + `skin_loader.py`: JSON/YAML → semantic TCSS variable fan-out, component-scoped variables (`$fps-hud-bg`, `$app-bg`, `$rule-bg-color`), 1 Hz hot-reload poll. The entire visual language — colors, spacing, borders, gradients — changes at runtime without a restart.

Ink styling is inline props + Yoga/Flexbox. No variables, no theming protocol, no hot reload.

---

## 6. StreamingToolBlock render pipeline

`IDLE → STREAMING → COMPLETED` lifecycle with:
- 200-line visible cap (older lines discarded, `[+N lines]` marker)
- 2 kB/line byte cap
- 60 fps word-boundary flush
- Flush suppression inside fenced code blocks (no mid-token line breaks)
- `ToolTail` scroll-lock badge that dismisses when the user scrolls back to the live edge

This is a render pipeline concern, not just state management. The caps and flush gating live inside `append_streaming_line()` which writes directly to a `CopyableRichLog` — no VDOM diff involved.

---

## 7. Thread-safe streaming with CPython fast path

Agent runs on a background thread. `write_output()` / `flush_output()` use `call_from_thread()` + a bounded queue with a CPython GIL fast path for the hot streaming case.

Node.js is single-threaded; Ink's async model serializes all DOM mutations through the React reconciler. You cannot bypass the reconciler for hot streaming paths.

---

## 8. Rich text + syntax highlighting throughout

`CopyableRichLog` (markup=False, wrap=True), `PreviewPanel` with Pygments syntax highlighting and binary sniff, reasoning panel with `▌` gutter, Rich markup in overlay body text. Structured `Text`/`Segment` objects carry style spans; no string-level color escapes anywhere in the output path.

Ink's text is chalk/ANSI strings. No structured equivalent; no syntax highlighting without shelling out.

---

## 9. Fish-style ghost text

`HistorySuggester` via Textual's native `Suggester` protocol: async `get_suggestion()`, ghost text rendered inline at cursor position, respects masking state, zero flicker. Integrated with history search, autocomplete trigger dispatch, and the input widget's own key handler.

Ink's `TextInput` has no suggester protocol.

---

## 10. Fuzzy ranker with in-cell span highlighting

`fuzzy_rank()` returns match spans alongside scores. `VirtualCompletionList.render_line()` uses those spans to colorize only the matched characters within each cell — per-`Segment` styling with no string manipulation. Query changes re-rank and re-render in the same frame.

Ink can run the same ranker, but rendering per-character highlights inside a virtual list cell requires the `render_line()` / `Segment` path that Ink doesn't have.

---

## 11. Built-in perf instrumentation

`WorkerWatcher` tracks background worker count and signals stalls. `EventLoopLatencyProbe` measures event-loop round-trip at 1 Hz. `measure()` context manager wraps any code path. All surface in the live `StatusBar` — no external profiler needed.

Ink apps have no equivalent first-party perf surface.

---

## Summary

| Capability | Hermes / Textual | Ink |
|---|---|---|
| Virtual list (10k items, 60fps) | `render_line()` — O(viewport) | bolted-on, reconciler cost |
| Cell-level animation | `PulseMixin`, `shimmer_text`, `lerp_color` | `setInterval` + state, reconciler per tick |
| Multi-overlay stacking + pause/resume | structural, CSS layers, deadline compensation | manual global state |
| CSS theming + hot reload | component vars, 1 Hz poll | inline props, no vars |
| Streaming render pipeline | caps, flush gating, no VDOM | reconciler on every chunk |
| Thread-safe streaming | bounded queue, CPython fast path | single-threaded, no bypass |
| Rich text + syntax highlight | `Segment`-level throughout | chalk strings |
| Fish-style ghost text | native `Suggester` protocol | not available |
| Fuzzy highlight in virtual cells | span → `Segment` colorize | no `render_line()` path |
| Perf instrumentation | built-in, live StatusBar | none |

Ink wins on familiarity (React mental model) and npm ecosystem reach. For a terminal UI doing real-time streaming, multi-widget state machines, 10k-item fuzzy completion, and live theming — Textual's rendering model wins on every axis that matters at this complexity level.
