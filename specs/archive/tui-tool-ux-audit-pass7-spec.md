# Tool UX Audit — Pass 7 Spec

**Draft 7 · 2026-04-21**

---

## Background

This spec captures 25 UX issues across five phases (A–E) discovered in the live Hermes TUI tool-call subsystem (`hermes_cli/tui/`). Each item details a problem statement, proposed fix, and precise touch points in the codebase with exact method/attribute names verified against the live code. Implementation should follow the order (A1→A5, B1→B5, etc.) as later phases may depend on earlier ones.

**Codebase snapshot:**
- `StreamingToolBlock.__init__` initializes `_completed: bool = False` (line 1610)
- `StreamingToolBlock.append_line()` called via event loop (line 1713)
- `ToolHeader._render_v4()` main v4 render path (line 615)
- `ToolPanel.watch_collapsed()` collapse/expand lifecycle (line 480)
- `FooterPane.update_summary_v4()` footer content wiring (line 187)
- `FooterPane._rebuild_artifact_buttons()` artifact chip rendering (line 259)
- `Action.payload_truncated: bool` field exists (tool_result_parse.py line 194)
- `ToolPanel._build_hint_text()` narrow-mode threshold is `width < 50` (line 1061)
- `HermesApp._active_streaming_blocks` dict tracks currently-streaming blocks (app.py line 3044)

---

## Phase A — Live state & streaming feedback (5 items)

### A1 — Suppress action hints while streaming

**Problem:**  
While `StreamingToolBlock._completed` is `False` (still streaming), `FooterPane` renders action hint chips (copy, open, retry, etc.) that are non-functional. Users press them expecting no feedback; binding handlers silently fail.

**Fix:**  
In `FooterPane._render_footer()` (line 197), after building the footer Text parts, check if the parent block is still streaming. If streaming (via `getattr(self.parent, "_block", None)._completed is False`), skip rendering the action row. Show only microcopy row and spinner during streaming, then full footer on completion.

**Touch:**  
- `tool_panel.py` § `FooterPane._render_footer()` — add streaming state guard before action row append

---

### A2 — Tail-follow unavailable feedback

**Problem:**  
Pressing `f` (action_toggle_tail_follow) on a non-streaming or completed tool silently does nothing. No visual feedback that tail-follow is only available during active streaming.

**Fix:**  
In `tool_panel.py` § `ToolPanel.action_toggle_tail_follow()` (line 1157), before toggling, check if the block is streaming via `getattr(self._block, "_completed", True)`. If not streaming, call `self._flash_header("tail-follow N/A", tone="warning")` instead of executing the toggle.

**Touch:**  
- `tool_panel.py` § `ToolPanel.action_toggle_tail_follow()` — add streaming state guard and feedback

---

### A3 — Auto-collapse gives no feedback

**Problem:**  
When `_apply_complete_auto_collapse()` fires (in `ToolPanel.set_result_summary_v4()` or completion path), panel collapses silently with no indication to the user. May appear like a crash or unresponsive UI.

**Fix:**  
In `tool_panel.py`, after setting `self.collapsed = True`, compute line count from the block and call `self._flash_header(f"▾ auto-collapsed ({count} lines)", tone="success")` for 0.8s. Fade the flash before/during collapse animation if collapse duration is > 0.8s.

**Touch:**  
- `tool_panel.py` § `ToolPanel._apply_complete_auto_collapse()` (if exists) or `ToolPanel.set_result_summary_v4()` — add flash feedback on collapse trigger

---

### A4 — Stream stall detection

**Problem:**  
While streaming, if no new output arrives for 5+ seconds, the user has no indication whether the tool is still working or hung. Microcopy continues to show the last count.

**Fix:**  
`StreamingToolBlock` already has `self._last_line_time: float` initialized at line 1614 and updated in `append_line()` at line 1727. Do NOT add a new `_last_append_time` — use the existing `_last_line_time`. In `_update_microcopy()` (or via microcopy_line call), pass `stalled = (time.monotonic() - self._last_line_time) > 5.0 and not self._completed`. In `microcopy_line()` in `streaming_microcopy.py`, when `stalled=True`, append `" ⚠ stalled?"` to the microcopy text.

Note: `_last_line_time` is already read in `_flush_pending()` for 2s slow-flush detection. Using it for stall detection is consistent.

**Touch:**  
- `tool_blocks.py` § `StreamingToolBlock._update_microcopy()` — compute stall flag from `_last_line_time` and pass to `microcopy_line()`
- `streaming_microcopy.py` § `microcopy_line()` — add `stalled: bool = False` param, append stall indicator when True

---

### A5 — Copy flash includes byte size

**Problem:**  
Flash messages "copied text", "copied ANSI", "copied HTML" give no indication of payload size. For large outputs, users cannot verify how much was copied (full or truncated).

**Fix:**  
In `FooterPane.action_copy_body()` and related copy actions (action_copy_ansi, action_copy_html), compute `len(payload)` in bytes. If size > 1 KB, append " (N.N kB)" to the flash message. E.g., `"copied text (42.3 kB)"`. Use `_human_size()` from `streaming_microcopy.py` for consistent formatting.

**Touch:**  
- `tool_panel.py` § `FooterPane.action_copy_body()` (line 726) and related copy actions — compute and append size suffix
- `tool_panel.py` § `FooterPane._flash_header()` — no change (already accepts custom message)

---

## Phase B — Artifacts & footer clarity (5 items)

### B1 — Payload truncation chip hard to notice

**Problem:**  
A "truncated" warning chip is already rendered in the footer (tool_panel.py lines 213-215) when `Action.payload_truncated` is True. However, it uses only dim warning text (` truncated `) and lacks a prefix glyph — easy to overlook among other chips on a busy footer.

**Fix:**  
In `FooterPane._render_footer()` (lines 213-215), change the truncated chip rendering from plain dim text to a more prominent form:
```python
parts.append(" ⚠ payload truncated ", style="bold " + _TONE_STYLES["warning"])
```
This makes the truncation warning visually distinct and harder to miss before pressing copy.

**Touch:**  
- `tool_panel.py` § `FooterPane._render_footer()` lines 213-215 — update truncated chip to bold warning with ⚠ prefix

---

### B2 — Artifact button tooltip missing

**Problem:**  
Artifact buttons show only the basename label. Full path/URL is not accessible via hover or tooltip. Users must open the artifact to know its full path.

**Fix:**  
Button widgets don't expose tooltip via a plain `.tooltip` attribute — use the same `TooltipMixin` subclass pattern the codebase uses for `_CopyBtn`, `ToolHeader`, etc. Create a small subclass in `tool_panel.py`:
```python
class _ArtifactButton(TooltipMixin, Button):
    pass
```
Then in `_rebuild_artifact_buttons()`, create `_ArtifactButton(label, ...)` instead of `Button(label, ...)`, and after creation set `btn._tooltip_text = artifact.path_or_url`.

Import `TooltipMixin` from `hermes_cli.tui.tooltip` at the top of `tool_panel.py` (verify it's already imported elsewhere in the file — if not, add the import).

**Touch:**  
- `tool_panel.py` — add `_ArtifactButton(TooltipMixin, Button)` class
- `tool_panel.py` § `FooterPane._rebuild_artifact_buttons()` — use `_ArtifactButton` instead of `Button`, set `._tooltip_text`

---

### B3 — Artifact expand state persists across collapse/expand

**Problem:**  
When user expands "+N more" artifacts in footer (sets `_show_all_artifacts = True`), then collapses the ToolPanel and re-expands it, artifacts remain in expanded state. Surprising and inconsistent with binary-collapse semantics.

**Fix:**  
In `ToolPanel.watch_collapsed()` (line 480), when `new: bool = True` (collapsing), also reset the footer's artifact expansion state: `if self._footer_pane is not None: self._footer_pane._show_all_artifacts = False` and call `self._footer_pane._rebuild_chips()` to re-render truncated view.

**Touch:**  
- `tool_panel.py` § `ToolPanel.watch_collapsed()` — add artifact reset on collapse transition

---

### B4 — MCP remediation includes server name

**Problem:**  
Remediation hints (e.g., "re-authenticate with /mcp auth") don't specify which MCP server. User runs the command blindly without knowing which server connection failed.

**Fix:**  
In `tool_result_parse.py` where MCP error chips are built (likely in `mcp_result_v4()` or similar parser), access the MCP server name from the context or tool metadata. Interpolate into the remediation hint: `"re-authenticate with /mcp auth {server}"`. If server name is not available in the parse context, mark as `"VERIFY in live code"` — check ParseContext structure.

**Touch:**  
- `tool_result_parse.py` § MCP error parser function — verify ParseContext fields and interpolate server name into remediation hints

---

### B5 — HTTP 3xx status chips should use warning tone

**Problem:**  
In `web_result_v4()` or equivalent WEB-category parser, HTTP 3xx redirects are rendered with the same tone as 2xx success. 3xx is a redirect (semantically different) and should be visually distinguished.

**Fix:**  
After reading live `tool_result_parse.py` to locate HTTP status chip building logic, add a branch: if status code ∈ [300–399], set `tone="warning"` instead of `tone="success"` on the Chip. Keep 2xx as success, 4xx/5xx as error.

**Touch:**  
- `tool_result_parse.py` § `web_result_v4()` (or equivalent HTTP result parser) — check status code and set tone accordingly

---

## Phase C — Header & tail polish (5 items)

### C1 — AGENT task label missing "…" on truncation

**Problem:**  
AGENT category header label truncates thought/task text to ~60 chars. On ASCII-mode terminals, truncation indicator "…" is not always visible or relies on glyph availability.

**Fix:**  
In `tool_blocks.py` § `header_label_v4()` (line 323), in the AGENT branch where truncation occurs, always append "…" to the truncated string regardless of icon mode or glyph availability. Update both icon-aware and ASCII-fallback paths.

**Touch:**  
- `tool_blocks.py` § `header_label_v4()` — ensure "…" is always appended on truncation

---

### C2 — Browse badge not protected from tail truncation

**Problem:**  
Browse badge (e.g., "± diff") is appended at the END of the tail in `ToolHeader._render_v4()`. On narrow terminals, the badge is truncated first due to space constraints, losing the indicator.

**Fix:**  
The browse badge is currently appended in `ToolHeader.render()` AFTER `_render_v4()` returns — making it the last segment, first to be truncated. Move the badge injection into `_render_v4()` itself, as the FIRST item appended to the tail (before hero chip, stat badges, and duration). In `render()`, remove the post-`_render_v4()` badge append.

Concretely: At the start of the tail-assembly section in `_render_v4()`, before the hero chip block:
```python
if self._browse_badge:
    tail.append(f" {self._browse_badge} ", style="bold dim")
```
Then remove the equivalent append in `render()`.

**Touch:**  
- `tool_blocks.py` § `ToolHeader._render_v4()` — prepend badge as first tail element
- `tool_blocks.py` § `ToolHeader.render()` — remove post-`_render_v4()` badge append (now handled inside `_render_v4()`)

---

### C3 — Narrow-mode hint row drops critical actions first

**Problem:**  
In `ToolPanel._build_hint_text()` (line 1056), when `width < 50`, hints are capped at 3. The cap is applied in list order, not by priority. Error-related actions (r, x) may be dropped before less-critical copy actions.

**Fix:**  
Before applying the `max_hints = 3` cap (line 1113), sort the hints list by priority: error actions (r, x) first, then copy/open actions, then navigation. Re-order the hints list accordingly before the slice and render loop.

**Touch:**  
- `tool_panel.py` § `ToolPanel._build_hint_text()` — sort hints by priority before cap

---

### C4 — "Enter to toggle" hint only appears when focused

**Problem:**  
Users don't discover the Enter key binding to expand/collapse because the hint only appears in `_build_hint_text()` when ToolPanel is focused. First-time users never focus a panel before they want to toggle.

**Fix:**  
In `ToolPanel.__init__()`, add `_toggle_hint_shown: bool = False`. In `ToolPanel.on_focus()`, on first focus, flash a one-shot hint "(Enter) toggle" via `self._flash_header("(Enter) toggle", tone="accent")` for 1.5s. Set `_toggle_hint_shown = True` to prevent repeat flashes in the same session.

**Touch:**  
- `tool_panel.py` § `ToolPanel.__init__()` — add `_toggle_hint_shown` field
- `tool_panel.py` § `ToolPanel.on_focus()` — add one-shot hint flash on first focus

---

### C5 — Footer action hints show on streaming tools

**Problem:**  
This is a duplicate/clarification of A1. During streaming, footer action hints are rendered but non-functional. Consolidate A1 fix to also cover footer action row display.

**Fix:**  
**No separate fix required — A1 already covers this.** Ensure A1 implementation hides the entire action row in the footer during streaming.

**Touch:**  
- *Covered by A1 fix*

---

## Phase D — Navigation & discovery (5 items)

### D1 — ToolGroup peek-focused binding undiscoverable

**Problem:**  
Shift+Enter triggers peek-focused (expand focused panel, collapse siblings) in ToolGroup, but this keybinding is never shown in any hint row. Users don't discover the feature.

**Fix:**  
`tool_group.py` already exports `_get_tool_group(panel)` helper (lines 473-480) that checks `panel.parent` is `GroupBody` and grandparent is `ToolGroup`, returning the ToolGroup instance or None. Use it in `_build_hint_text()`:
```python
from hermes_cli.tui.tool_group import _get_tool_group
if _get_tool_group(self) is not None:
    hints.append(("⇧↵", " ", "peek"))
```
Import `_get_tool_group` inside `_build_hint_text()` (deferred import to avoid circular dependency). Parent chain: `ToolPanel.parent = GroupBody`, `GroupBody.parent = ToolGroup`.

**Touch:**  
- `tool_panel.py` § `ToolPanel._build_hint_text()` — add `_get_tool_group` import and peek hint when grouped

---

### D2 — /tools filter has no placeholder

**Problem:**  
The filter Input widget in `ToolsScreen` has no placeholder text. Users don't know it supports prefix filters like "shell:", "error:", "file:".

**Fix:**  
In `tools_overlay.py` § `ToolsScreen.compose()`, locate the filter Input widget and set `placeholder="filter… (prefix: file: shell: error:)"` (or similar).

**Touch:**  
- `tools_overlay.py` § `ToolsScreen.compose()` — add placeholder to filter Input

---

### D3 — Secondary args row mounted even when empty

**Problem:**  
`ToolBodyContainer` always composes and mounts the `--args-row` Static widget. When secondary args are never set, this renders an empty line wasting vertical space on small terminals.

**Fix:**  
Remove the `--args-row` from `ToolBodyContainer.compose()`. Instead, in `ToolBodyContainer.update_secondary_args()`, lazily mount the row on first non-empty call. Store a mounted flag to avoid re-mounting.

**Touch:**  
- `tool_blocks.py` § `ToolBodyContainer.compose()` — remove `--args-row` yield
- `tool_blocks.py` § `ToolBodyContainer.update_secondary_args()` — lazy-mount row on first call

---

### D4 — Collapsed error panels don't show stderr hint

**Problem:**  
When a tool errors and auto-collapses (A3), user can't easily discover that stderr is available. The 'e' hint only appears in the footer, which is collapsed.

**Fix:**  
In `ToolPanel.watch_collapsed()` (line 480), when `new: bool = True` AND `self._result_summary_v4.is_error` AND `self._result_summary_v4.stderr_tail` is non-empty, add a dim suffix to the header tail in the block's `_render_v4()` like `"⚠ stderr available (e)"`. Coordinate with the header to inject this suffix.

**Touch:**  
- `tool_blocks.py` § `ToolHeader._render_v4()` — check for error + stderr in collapsed state and append dim suffix
- `tool_panel.py` § `ToolPanel.watch_collapsed()` — signal header to show stderr hint on collapse

---

### D5 — Active streaming tool count in status bar

**Problem:**  
During multi-tool turns with 5+ parallel tools, status bar shows no aggregate indicator of how many tools are running. User must scroll through the panel to count.

**Fix:**  
In `HermesApp`, add a reactive field `_streaming_tool_count: reactive[int] = 0` (similar to other reactive fields around line 356). In `open_streaming_tool_block()` (app.py), increment the count. In completion handlers (`_on_stream_closed()`), decrement. Update `StatusBar.render()` to show a badge like "5 tools" when `_streaming_tool_count > 1` and agent is running.

**Touch:**  
- `app.py` § `HermesApp` class definition — add `_streaming_tool_count: reactive[int]` field
- `app.py` § `open_streaming_tool_block()` — increment counter
- `app.py` § Stream completion handler(s) — decrement counter
- `widgets.py` § `StatusBar.render()` — display count in status bar

---

## Phase E — Error state polish (5 items)

### E1 — Remediation shown as separate row vs inline

**Problem:**  
Remediation hints are rendered in a separate footer-remediation row. On narrow terminals, this adds a full extra line below already-visible chips, compounding space issues.

**Fix:**  
Move remediation hint inline into the error chip text as a dim suffix. In `FooterPane._render_footer()` (line 197), when building the chips row, check if a chip has `remediation` field. If so, append the remediation as `" · hint: {remediation}"` inline in the chip style, dim. Drop the separate `_remediation_row` rendering or hide it (mark as `display: none` in CSS).

**Touch:**  
- `tool_panel.py` § `FooterPane._render_footer()` — move remediation inline in chip text
- `tool_panel.py` or `hermes.tcss` — hide or remove separate remediation row

---

### E2 — action_open_primary silently fails without feedback

**Problem:**  
In `ToolPanel.action_open_primary()`, if `subprocess.Popen()` fails (file not found, no opener), the error is swallowed silently with no user feedback.

**Fix:**  
Wrap the `Popen()` call in try/except. On exception, call `self._flash_header(f"could not open: {err}", tone="error")` with a brief error message. Example: `"could not open: file not found"` or `"could not open: no app"`.

**Touch:**  
- `tool_panel.py` § `ToolPanel.action_open_primary()` — add try/except and error flash

---

### E3 — /tools overlay sort mode not shown in sort button

**Problem:**  
`ToolsScreen` has multiple sort modes (from pass 5) but the current mode isn't displayed. The 's' key hint doesn't show which sort mode is active.

**Fix:**  
In `tools_overlay.py` § `ToolsScreen.action_cycle_sort()`, after cycling the sort mode, update the binding description or add a label showing the current mode name. Either update `Binding("s", "cycle_sort", description=f"Sort: {current_mode}")` dynamically or display the mode as a chip near the filter input.

**Touch:**  
- `tools_overlay.py` § `ToolsScreen.action_cycle_sort()` and/or `ToolsScreen.compose()` — display current sort mode

---

### E4 — ToolGroup header shows no aggregate error state

**Problem:**  
When 2+ tools in a ToolGroup fail, the `GroupHeader` shows no visual indicator. User must expand the group to see individual errors.

**Fix:**  
The method is `ToolGroup.recompute_aggregate()` (line 310, no underscore prefix) on `ToolGroup`, not `GroupHeader`. It already loops over child `ToolPanel` instances and accesses `_result_summary_v4`. Add `error_count` accumulation to the loop:
```python
if rs_v4 is not None and getattr(rs_v4, "is_error", False):
    error_count += 1
```
After the loop, set/clear the CSS class on `self._header`:
```python
self._header.set_class(error_count > 0, "--group-has-error")
```
In `hermes.tcss`, add a rule:
```css
GroupHeader.--group-has-error {
    color: $error;
    background: $error 10%;
}
```

**Touch:**  
- `tool_group.py` § `ToolGroup.recompute_aggregate()` — add error_count accumulation and `--group-has-error` class toggle on `self._header`
- `hermes.tcss` — add `GroupHeader.--group-has-error` rule with error styling

---

### E5 — No way to dismiss individual error banners for all blocks at once

**Problem:**  
In multi-tool sessions with 5+ errors, user must press 'x' 5 times to dismiss all error banners. No batch dismiss option.

**Fix:**  
In `HermesApp`, add `action_dismiss_all_error_banners()`. Bind to Shift+X in `HermesApp.on_key()` (non-input context). The action queries all `.error-banner` widgets in the screen and calls `.remove()` on each. Use `self.app.screen.query(".error-banner")` to find all banners.

**Touch:**  
- `app.py` § `HermesApp.on_key()` — add Shift+X binding
- `app.py` § `HermesApp.action_dismiss_all_error_banners()` — new action to query and remove all banners
- `tool_panel.py` — verify `action_dismiss_error_banner()` calls `widget.remove()` on error banner

---

## Test targets

| Phase | Item | Category | Files affected | Verification |
|-------|------|----------|-----------------|---------------|
| A | A1 | Streaming state | tool_panel.py | FooterPane renders conditionally during streaming |
| A | A2 | Feedback | tool_panel.py | F key press flashes "N/A" when not streaming |
| A | A3 | Feedback | tool_panel.py | Auto-collapse flashes brief message |
| A | A4 | Monitoring | tool_blocks.py, streaming_microcopy.py | Stall detected after 5s no append |
| A | A5 | Copy feedback | tool_panel.py | Copy flash includes byte size (kB suffix) |
| B | B1 | Label clarity | tool_panel.py | Truncated action labels show "(truncated)" |
| B | B2 | Artifact UX | tool_panel.py | Artifact buttons have tooltip with full path |
| B | B3 | State persistence | tool_panel.py | Artifact expand state resets on collapse |
| B | B4 | Remediation | tool_result_parse.py | MCP errors show server name in hint |
| B | B5 | HTTP codes | tool_result_parse.py | HTTP 3xx shown in warning tone |
| C | C1 | Truncation | tool_blocks.py | AGENT labels always end with "…" |
| C | C2 | Badge priority | tool_blocks.py | Browse badge prepended in tail |
| C | C3 | Narrow mode | tool_panel.py | Critical hints (r, x) prioritized in narrow mode |
| C | C4 | Discoverability | tool_panel.py | Enter key hint flashes on first focus |
| D | D1 | ToolGroup | tool_panel.py | Shift+Enter peek hint shown when in group |
| D | D2 | Filter UX | tools_overlay.py | Filter input has placeholder text |
| D | D3 | Layout | tool_blocks.py | Secondary args row lazy-mounted |
| D | D4 | Error UX | tool_blocks.py, tool_panel.py | Collapsed error shows stderr hint |
| D | D5 | Status bar | app.py, widgets.py | Streaming count shown in status bar |
| E | E1 | Footer layout | tool_panel.py | Remediation inline in error chip |
| E | E2 | Error handling | tool_panel.py | Open failure flashes error message |
| E | E3 | Sort mode | tools_overlay.py | Current sort mode shown in UI |
| E | E4 | Aggregate errors | tool_group.py, hermes.tcss | ToolGroup header highlights on errors |
| E | E5 | Batch dismiss | app.py | Shift+X dismisses all error banners |

---

## Files that change

1. **hermes_cli/tui/tool_blocks.py**
   - `StreamingToolBlock.__init__()` — add `_last_append_time`
   - `StreamingToolBlock.append_line()` — update append timestamp
   - `ToolHeader._render_v4()` — reorder tail, add stderr hint on collapse
   - `header_label_v4()` — always append "…" on truncation
   - `ToolBodyContainer.compose()` — remove `--args-row`
   - `ToolBodyContainer.update_secondary_args()` — lazy-mount args row

2. **hermes_cli/tui/tool_panel.py**
   - `ToolPanel.__init__()` — add `_toggle_hint_shown`
   - `ToolPanel.on_focus()` — one-shot Enter hint flash
   - `ToolPanel._build_hint_text()` — sort hints, detect ToolGroup, show peek hint
   - `ToolPanel.watch_collapsed()` — reset artifact state, signal stderr hint
   - `ToolPanel.action_toggle_tail_follow()` — check streaming state, flash if N/A
   - `ToolPanel.action_open_primary()` — catch exception and flash error
   - `FooterPane._render_footer()` — check streaming, inline remediation, check truncated action labels
   - `FooterPane.update_summary_v4()` — no direct change
   - `FooterPane._rebuild_artifact_buttons()` — set tooltip on artifact buttons
   - `FooterPane.action_copy_*()` — append byte size to flash message
   - `FooterPane._flash_header()` — no change

3. **hermes_cli/tui/streaming_microcopy.py**
   - `microcopy_line()` or `_elapsed_suffix()` — check for stall condition and append indicator

4. **hermes_cli/tui/tool_result_parse.py**
   - `web_result_v4()` (or HTTP status parser) — set tone based on status code (3xx → warning)
   - MCP error parser — interpolate server name into remediation hint
   - *Verify in live code*: ParseContext structure for MCP server name

5. **hermes_cli/tui/tools_overlay.py**
   - `ToolsScreen.compose()` — set filter Input placeholder
   - `ToolsScreen.action_cycle_sort()` — display current sort mode

6. **hermes_cli/tui/tool_group.py**
   - `GroupHeader._recompute_aggregate()` — compute error count and add CSS class

7. **hermes_cli/tui/app.py**
   - `HermesApp` class — add `_streaming_tool_count: reactive[int]` field
   - `HermesApp.open_streaming_tool_block()` — increment counter
   - Stream completion handlers — decrement counter
   - `HermesApp.on_key()` — add Shift+X binding
   - `HermesApp.action_dismiss_all_error_banners()` — new action

8. **hermes_cli/tui/widgets.py**
   - `StatusBar.render()` — display streaming tool count

9. **hermes_cli/tui/hermes.tcss**
   - `GroupHeader.--group-has-error` — add rule with error styling

---

## Implementation Notes

1. **Verify in live code:**
   - `ParseContext` structure in tool_result_parse.py to confirm MCP server name field availability (B4)
   - Exact signature of `_apply_complete_auto_collapse()` or completion path in ToolPanel (A3)
   - HTTP status parser function name and signature in tool_result_parse.py (B5)
   - ToolGroup parent detection via Textual widget tree walking (D1)
   - Stream completion handler names in app.py (D5)

2. **Phase ordering:** Implement in order (A→B→C→D→E) within each phase. Cross-phase dependencies are minimal.

3. **Testing strategy:** Each item should include a smoke test (e.g., "verify footer hides during streaming") and an integration test (e.g., "stream a tool, press F, observe flash").

