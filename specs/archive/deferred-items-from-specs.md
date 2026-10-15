# Deferred Items from TUI Pipeline

Collected 2026-04-18. Filtered against codebase — already-implemented items removed.

---

## 1. Copy Affordance (c-to-copy on ToolBlocks)

**Spec:** `specs/tool-output-streamline.md` §4, §10.5

**What:** Unified `c`-to-copy across all block types (ToolBlock, CodeBlock, OmissionBlock). Each returns its type-appropriate plain content. Header shows `⎘` glyph; pressing `c` copies raw plain text (no ANSI, no gutter, no line numbers) and flashes `✓` for 1.5s via `set_timer()` + CSS class toggle.

**Current state:** `tool_blocks.py` has no copy/clipboard code. ToolBlock has `on_click` toggle but no keyboard copy handler. OSC 52 write path exists in `osc52_probe.py` but isn't wired to blocks.

**Requirements:**
- Add `on_key` handler to `ToolHeader` for `c` key
- Extract plain text from `ToolBodyContainer` children (CopyableRichLog content)
- OSC 52 fire-and-forget via existing probe
- CSS class `--copy-flash` with 1.5s timer to show `✓` → revert to `⎘`

---

## 2. OmissionBlock (Expandable Omissions)

**Spec:** `specs/tool-output-streamline.md` §6, §9.3

**What:** When terminal output exceeds truncation cap, instead of discarding omitted lines, store them in metadata and mount an `OmissionBlock` widget. Collapsed: `╌╌ N lines ╌╌ ▸`. Expanded: 5+5 head/tail preview with `⎘ copy all`. Lazy render on first expand. Tab-focusable in browse mode.

**Current state:** Not found in `tool_blocks.py`, `widgets.py`, or `write_file_block.py`. Truncated lines in `terminal_tool.py` are discarded.

**Requirements:**
- Refactor `terminal_tool.py` truncation to preserve full output with metadata
- Refactor `_summarize_rendered_diff_sections()` to store omitted content
- New `OmissionBlock` widget in `tool_blocks.py`
- Wire into `ToolBodyContainer` between `ToolBodySegment` RichLogs
- Tab focus + copy-all handler

---

~~3. execute_streaming~~ **IMPLEMENTED** — `BaseEnvironment.execute_streaming()` (base.py:533), `LocalEnvironment.execute_streaming()` with Popen+reader thread (local.py:268), wired in `terminal_tool.py:1470`.

---

## 4. Per-Line Byte Cap Expansion

**Spec:** `specs/tui-omission-controls-spec.md` §4

**What:** When a line is truncated by `_LINE_BYTE_CAP` (2000 chars), show inline `[show full]` button. Clicking expands the single line to full content.

**Current state:** `_LINE_BYTE_CAP = 2000` exists in `tool_blocks.py` but truncated lines have no expand mechanism. No `_all_raw` buffer storing untruncated strings.

**Requirements:**
- Add `_all_raw: list[str]` second buffer storing untruncated raw strings
- Inline `[show full]` button in truncated line rendering
- On click: full-clear + re-render of block with expanded line
- Memory consideration: buffer doubles for long outputs

---

## 5. Streaming Typewriter Effect

**Spec:** `specs/tui-text-effects.md`, `specs/tui-streaming-typewriter.md`

**What:** New characters appear at reduced opacity/dim color, then normalize over ~150ms. Pure Textual (not TTE). Hook into `LiveLineWidget.write()` — intercept newly written characters, apply CSS animation or `render_line` color transform. `reactive(int)` watermark + `set_interval` to advance "revealed" position. Config: `display.streaming_typewriter: true` (default off).

**Current state:** Not in `animation.py`, `widgets.py`, or `app.py`. TTE can't do this (pre-computes all frames).

**Requirements:**
- New module or addition to `animation.py`
- Hook into `LiveLineWidget` or `RichLog.write()` streaming path
- CSS animation or render_line color transform for new-char reveal
- Config gate in `display` section
- Not yet specced in detail — needs standalone spec

---

## 6. Workspace Overlay (Git Status Widget)

**Spec:** `workspace-overlay-spec.md`

**What:** Session-scoped file change tracker. Shows `+/-` counts from tool intercepts (session-scoped, not `git diff --stat`). Git status section with branch name and file status chars (`M`, `A`, `D`). Non-repo dirs disable git section. Slow git (>500ms) increases poll to 15s with dim "(git slow)" note.

**Current state:** Not found in `hermes_cli/tui/`.

**Requirements:**
- New `workspace_overlay.py` module
- Track file changes via tool intercepts (write_file, patch, terminal)
- Optional `git status --porcelain` polling with timeout
- Widget showing branch, staged/unstaged counts, changed file list

---

## 7. Bottom Bar Phase 3–4 (Shimmer + Polish)

**Spec:** `bottom-bar-design-spec.md` §6

**What:**
- **Phase 3:** `shimmer_text()` function in `animation.py` — gradient color oscillation on text. `_build_streaming_hint()` in `widgets.py`. `PulseMixin` integration into `TitledRule.render_line()`. StatusBar "running" word shimmer via `_pulse_tick`. HintBar shimmer on streaming at 8Hz. All gated on `_animations_enabled()`.
- **Phase 4:** ImageBar one-pass shimmer on attach. TTE config keys (all default OFF). Skin keys for light-theme validation. `_hint_cache` invalidation on skin-change events.

**Current state:** `PulseMixin` exists in `animation.py:190`. `_animations_enabled_check()` exists. `HintBar` and `ImageBar` exist as widgets. But `shimmer_text()` is not defined, streaming hint builder not found, PulseMixin not wired to TitledRule.

**Requirements:**
- `shimmer_text(text, color_a, color_b, speed)` in `animation.py`
- `_build_streaming_hint()` near `HintBar` in `widgets.py`
- Wire `PulseMixin` to `TitledRule` render_line
- Wire StatusBar "running" word shimmer
- ImageBar one-pass shimmer on attach
- TTE config keys + skin validation

---

## 8. Nested Delegation Streaming

**Spec:** `specs/tool-output-streamline.md` §8.6

**What:** When `delegate_task` spawns sub-agents, their tool output streams into a nested `StreamingToolBlock` with doubled gutter (`┊   ┊`). Outer agent's streaming works; sub-agent output currently accumulates and collapses as before.

**Current state:** `StreamingToolBlock` exists but no nested gutter or sub-agent streaming bridge. `delegate_tool.py` doesn't stream child output.

**Requirements:**
- `_nested_stream_prefix` for delegate_task callbacks
- Nested gutter rendering in StreamingToolBlock
- Integration test: delegate 2 tasks, verify per-task collapse with doubled gutter

---

## 9. Completion P2: Directory Expansion

**Spec:** `completion-ui-design-spec.md` P2-B

**What:** Tab on a `/` directory candidate starts a new path walk rooted at that directory rather than splicing results. Currently typing `@src/` walks from cwd; pressing Tab on a `src/` candidate should re-root the walker at `src/`.

**Current state:** `PathSearchProvider` exists in `path_search.py` but directory expansion (Tab re-root) is not implemented.

**Requirements:**
- Detect Tab on directory candidate in `PathSearchProvider`
- Cancel current walker, start new walker rooted at selected directory
- Update completion overlay with new results

---

## 10. Context Menu Keyboard Navigation

**Spec:** `specs/tui-context-menu.md`

**What:** Up/Down item selection within context menu, Enter to confirm. Currently context menu is mouse-only. Existing keybindings (`c` for copy, `e` for edit, `o` for open) cover all actions but menu navigation itself lacks keyboard support.

**Current state:** `ContextMenu` exists in `context_menu.py` but no `on_key` for Up/Down/Enter navigation.

**Requirements:**
- Add `on_key` handler for ArrowUp/ArrowDown to cycle focus
- Add Enter to activate focused item
- Visual focus indicator on menu items
- Lower priority — existing bindings cover all actions

---

## 11. ClarifyWidget Multi-Select

**Spec:** `overlay-design-spec.md` P2-A

**What:** Allow selecting multiple choices in clarify prompts (e.g., "Which files should I edit?" with `[x]`/`[ ]` checkboxes). Currently clarify supports single-choice only.

**Current state:** ClarifyWidget in `widgets.py` supports single-choice selection only.

**Requirements:**
- Checkbox mode for ClarifyWidget
- Multi-select state tracking
- Submit collects all checked items

---

## 12. ContextMenu Sub-Menus

**Spec:** `overlay-design-spec.md` P2-C

**What:** `▶` indicator for items that expand into a nested ContextMenu (e.g., "Copy as" → `raw`, `markdown`, `plain`). Needs menu positioning logic for nested popups.

**Current state:** `ContextMenu` in `context_menu.py` is flat — no sub-menu support.

**Requirements:**
- Nested menu rendering with `▶` indicator
- Positioning logic for sub-menu popup
- Keyboard/mouse activation of sub-menu

---

## 13. Streaming Typewriter — Auto-Play on Agent Events

**Spec:** `specs/tui-text-effects.md`

**What:** Brief `print` or `slide` effect when session starts. `sweep` or `wipe` after long agent turn completes. Config gate, "turn complete" hook, short-text target.

**Current state:** Not found. Could be jarring if not done carefully.

**Requirements:**
- Config gate in `display` section
- Hook into agent loop turn-complete event
- Short-text target (session title, turn summary)
- User testing to validate not annoying
