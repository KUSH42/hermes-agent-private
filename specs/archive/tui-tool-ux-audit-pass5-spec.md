# Tool Call UX Audit — Pass 5 Spec
Draft 3 · 2026-04-21

## Background

Deep audit of the live tool call display system after v4 graduation.
Branch: `feat/tool-ux-audit-2026-04-21` off `feat/tool-panel-v4`.

44 issues identified across 10 UX categories. This spec addresses the
highest-impact 28 as 5 phases (C4 dropped — already implemented). Each item
is numbered for test traceability.

---

## Phase A — Header Signal Clarity (8 items)

**A1 — Instant visual closure for sub-500ms tools**

_Problem:_ Microcopy only appears after 0.5s. Fast tools complete before
microcopy appears, giving no acknowledgement that the tool ran and succeeded.

_Fix:_ Add `_microcopy_shown: bool = False` to `StreamingToolBlock.__init__`.
Set it to `True` in `_update_microcopy()` the first time it actually populates
the microcopy widget (i.e. when elapsed_s >= 0.5 threshold passes). In
`ToolPanel.set_result_summary_v4()`, after the existing result-rendering, check:
if `self._block._microcopy_shown is False` and `not summary.is_error`, call
`self._block._header._flash_msg = "done"` and set
`self._block._header._flash_expires = time.monotonic() + 0.5` directly
(`time` is already imported in `tool_panel.py` — use `time.monotonic()` not
bare `monotonic()`). This triggers the green flash on the header without
separate logic.

Note: C5 adds `_flash_tone: str = "success"` to `ToolHeader.__init__` and
updates `_render_v4()` to use it. Implement C5's `_flash_tone` attr addition
before A1, or A1 will fall back to the existing hardcoded `"dim green"` path.
A1 does not need tone support beyond the default success green.

_Touch:_ `tool_blocks.py §StreamingToolBlock.__init__/_update_microcopy`,
`tool_panel.py §ToolPanel.set_result_summary_v4`

---

**A2 — "Complete with empty result" state**

_Problem:_ A tool completing with zero output renders identically to an
unopened block. No visual distinction.

_Fix:_ When `complete()` fires with `result_lines=[]` AND `is_error=False`,
call `self._header.add_class("result-empty")` (single-dash prefix — valid
with `add_class()` in Textual 8.x). Also show a dim `"—"` as the hero chip
text segment in the tail slot so the result area is never empty after
completion. This dim dash is a plain `Text` append, not a full `Chip` widget.

TCSS rule: `ToolHeader.result-empty { color: $text-muted; }`

_Touch:_ `tool_blocks.py §StreamingToolBlock.complete/_render_v4`,
`hermes.tcss §ToolHeader.result-empty`

---

**A3 — Header tail order: hero chip first**

_Problem:_ Tail reads `[stat badges] [hero chip] [promoted chips] [duration]`.
On narrow terminals, the hero chip (primary result) is pushed right and
truncated first.

_Fix:_ Reorder tail assembly in `_render_v4()`:
`[hero chip] [promoted chips] [stat badges] [duration]`

Hero renders first. Stats and duration trail. Duration retains lowest priority
(already the case) — extend that so stat badges also trail hero+promoted.

When diff windowing check is needed (C3), reference `self._visible_count`
and `len(self._all_plain)` directly on `StreamingToolBlock` (NOT
`self._body._visible_count` — that field does not exist on `ToolBodyContainer`).

_Touch:_ `tool_blocks.py §ToolHeader._render_v4` (tail assembly section)

---

**A4 — Secondary args visible after completion**

_Problem:_ `update_secondary_args()` populates the secondary-args slot at
tool start. After `complete()`, `clear_microcopy()` removes the microcopy
row. The existing `complete()` already calls `set_args_row(_build_args_row_text(...))`
to repopulate, but this uses the completion-time formatter which differs from
the start-time `_secondary_args_text()` output. The result can differ.

_Fix:_ At start (`on_mount`), after calling `self._body.update_secondary_args(_sec)`,
store `self._secondary_args_snapshot = _sec` on `StreamingToolBlock`. In
`complete()`, after `clear_microcopy()`, call
`self._body.update_secondary_args(self._secondary_args_snapshot)` when
`self._secondary_args_snapshot` is non-empty. This ensures the user sees the
same secondary args text at completion as they saw at start.
`_secondary_args_snapshot: str = ""` added to `StreamingToolBlock.__init__`.

_Touch:_ `tool_blocks.py §StreamingToolBlock.__init__/on_mount/complete`

---

**A5 — Unified error summary row**

_Problem:_ Error diagnosis requires reading header icon, hero chip, promoted
chips, and footer remediation row — 4 separate locations.

_Fix:_ When `summary.is_error` and `summary.error_kind` is non-None, mount a
`Static(banner_text, classes="error-banner")` (single-dash — valid with
Textual's DOM). DOM position: inside `ToolBlock`/`StreamingToolBlock`, after
the `_header` (which IS a direct child of `StreamingToolBlock`), using:
`self._block.mount(banner, after=self._block._header)`.
This places the banner between the header and the body, visible whether
collapsed or not.

Banner text format: `"  {icon}  {kind_label}  ·  {remediation}"` e.g.
`"  ⏱  Timed out  ·  increase timeout_sec parameter"`

TCSS: `StreamingToolBlock .error-banner { color: $error; padding: 0 1; height: 1; }`
Keybind `x` on `ToolPanel` → `action_dismiss_error_banner()` removes it.

`set_result_summary_v4()` does the mount. If an existing `.error-banner`
child is present (from a re-render), remove it first.

_Touch:_ `tool_panel.py §ToolPanel.set_result_summary_v4/action_dismiss_error_banner/BINDINGS`,
`tool_blocks.py §StreamingToolBlock` (no structural change needed),
`hermes.tcss §StreamingToolBlock .error-banner`

---

**A6 — Turn correlation badge on first tool per turn**

_Problem:_ Tool blocks have no visual anchor to the user request that
triggered them. Multi-turn sessions leave context ambiguous.

_Fix:_ `HermesApp` already resets `_turn_tool_calls = []` inside
`watch_agent_running(value)` when `value is True` (line ~1661). Add
`_current_turn_tool_count: int = 0` reset alongside it. Note: this resets
per agent-running segment, which matches tool-start semantics correctly —
tool calls within a single agent run belong to one turn.

`open_streaming_tool_block()` increments `_current_turn_tool_count` and
passes `is_first_in_turn=(self._current_turn_tool_count == 1)` to
`StreamingToolBlock.__init__` (new bool param, default `False`).

In `StreamingToolBlock.on_mount()`, if `is_first_in_turn`, find the parent
`ToolPanel` via `self.parent.parent` (`StreamingToolBlock` is a direct child
of `BodyPane`, which is itself a child of `ToolPanel` — `self.parent` is
`BodyPane`, `self.parent.parent` is `ToolPanel`). Call
`panel.add_class("first-in-turn")`. ToolPanel is the visual container that
users see at the top level — applying the border there makes it visible when
collapsed too.

TCSS: `ToolPanel.first-in-turn { border-top: solid $accent 30%; }`

_Touch:_ `hermes_cli/tui/app.py §open_streaming_tool_block/watch_agent_running`,
`tool_blocks.py §StreamingToolBlock.__init__/on_mount`,
`hermes.tcss §ToolPanel.first-in-turn`

---

**A7 — Full path accessible on truncated headers**

_Problem:_ `header_label_v4()` truncates long paths. Full path is in
`header._full_path` but not shown.

_Fix:_ `ToolHeader` already has `TooltipMixin` (line ~483). No need to add
it. Only update the tooltip text dynamically in `_render_v4()` when
`_path_clickable is True` and the displayed label differs from `_full_path`:
`self._tooltip_text = self._full_path`. When not truncated, keep the existing
tooltip text.

Also, add `Binding("P", "copy_full_path", show=False)` to `ToolPanel.BINDINGS`.
`action_copy_full_path()` copies `self._block._header._full_path` if non-empty,
else no-ops.

_Touch:_ `tool_blocks.py §ToolHeader._render_v4` (update `_tooltip_text`),
`tool_panel.py §ToolPanel.BINDINGS/action_copy_full_path`

---

**A8 — MCP method middle-truncation**

_Problem:_ MCP labels truncated as `"mcp::..."` hide the method name entirely.

_Fix:_ In `header_label_v4()` MCP branch: when `"server::method()"` must be
truncated to `avail` chars, use middle-truncation: show first
`max(4, avail//2 - 1)` chars of the full label, `"…"`, and last
`avail - max(4, avail//2-1) - 1` chars. Minimum: if `avail < 8`, show `"[MCP]"`.

_Touch:_ `tool_blocks.py §header_label_v4` (MCP branch ~lines 327–335)

---

## Phase B — Pagination & Scroll (6 items)

**B1 — OmissionBar position label**

_Problem:_ OmissionBar shows no positional information.

_Fix:_ `OmissionBar` already has `self._label: Static` (initialized in
`compose()` as `Static("", classes="--ob-label")`). Update `set_counts()`
to populate it with `f"  {visible_start+1}–{visible_end} of {total}  "` (dim
text). When `visible_end - visible_start == total` (all lines showing), set
`_label.update("")` (empty, no position needed). The existing label text
`"▲ N lines above"` / `"▼ N lines below"` is replaced by this format.

_Touch:_ `tool_blocks.py §OmissionBar.set_counts`

---

**B2 — OmissionBar page buttons show actual step size**

_Problem:_ Page buttons always show `[↑+50]` regardless of remaining content.

_Fix:_ In `_refresh_omission_bars()`, after computing `above = visible_start`
and `below = total - visible_end`, pass them into `set_counts()`. Extend
`set_counts(visible_start, visible_end, total)` to also update the page-button
labels:
- Up-page button label: `f"[↑+{min(page_size, visible_start)}]"` (actual lines
  available above, capped at page_size)
- Down-page button label: `f"[↓+{min(page_size, total - visible_end)}]"`

When step is 0, disable the button. Use the module-level constant `_PAGE_SIZE`
from `tool_blocks.py` directly inside `set_counts()` — there is no
`_page_size` instance attr on `StreamingToolBlock` or `OmissionBar`.

_Touch:_ `tool_blocks.py §OmissionBar.set_counts/_refresh_omission_bars`

---

**B3 — Cap indicator when total exceeds visible cap**

_Problem:_ When output > 200 lines, OmissionBar `[↑all]` doesn't show that
"all" is capped.

_Fix:_ In `_refresh_omission_bars()`, when `len(self._all_plain) > self._visible_cap`,
update a `_cap_label: Static` (new, added unconditionally to `OmissionBar.compose()`
before the positional `if/else` branch — present in both top and bottom bars)
with `f"⚠ {len(self._all_plain)} total · cap {self._visible_cap}"`.
Hide `_cap_label` when `len(self._all_plain) <= self._visible_cap`.
CSS: `OmissionBar .--cap-label { color: $warning; display: none; }`
`OmissionBar .--cap-label.--visible { display: block; }`
`_cap_label` toggled via `.add_class("--visible")` / `.remove_class("--visible")`.

_Touch:_ `tool_blocks.py §OmissionBar.compose/set_counts`,
`tool_blocks.py §StreamingToolBlock._refresh_omission_bars`,
`hermes.tcss §OmissionBar .--cap-label`

---

**B4 — WriteFileBlock streaming progress**

_Problem:_ `WriteFileBlock` shows nothing during write of large files.

_Fix:_ `WriteFileBlock` gains `_bytes_written: int = 0` and
`_bytes_total: int = 0` (plain attrs, not reactive — avoids repaint on every
byte). Add `update_progress(written: int, total: int = 0)` method that updates
both attrs and calls `self._progress_label.update(...)`.

**Do NOT use `render()`**: `WriteFileBlock` inherits `compose()` from
`StreamingToolBlock`. Textual does not call `render()` on widgets that have
`compose()` — it would be silently ignored. Instead, add a `Static` child:

In `WriteFileBlock.on_mount()` (already has `_writing_hint = Static("writing…")`),
also mount `self._progress_label = Static("", classes="--wfb-progress")` right
after `_writing_hint`. `update_progress()` calls:
`self._progress_label.update(f"Writing… {_human_size(written)}" + (f" / {_human_size(total)}" if total > 0 else ""))`
and shows/hides it by toggling `display` (`.update("")` when `written == 0`).

`cli.py §_on_tool_gen_start`: for `write_file`/`create_file`/`str_replace_editor`
tools, if the gen chunk contains `"bytes_written"` or `"total_size"` fields in
JSON, call `block.update_progress(...)`. If chunks are raw text (not JSON),
accumulate byte count from chunk length and call `update_progress`.

_Touch:_ `write_file_block.py §WriteFileBlock.__init__/on_mount/update_progress`,
`cli.py §_on_tool_gen_start` (write_file branch)

---

**B5 — Memory cap for long-running tool outputs**

_Problem:_ `_all_plain: list[str]` and `_all_rich: list[Text]` grow unbounded.

_Fix:_ Use manual cap (not deque — deque doesn't support list slicing used
throughout windowing code). When `append_line()` is called and
`len(self._all_plain) >= _MAX_HISTORY_LINES = 10_000`, evict the oldest
`_EVICT_CHUNK = 500` entries from both lists:
```python
if len(self._all_plain) >= _MAX_HISTORY_LINES:
    del self._all_plain[:_EVICT_CHUNK]
    del self._all_rich[:_EVICT_CHUNK]
    self._visible_start = max(0, self._visible_start - _EVICT_CHUNK)
    self._history_capped = True
```
`_history_capped: bool = False` added to `__init__`. When `_history_capped`,
B3's `_cap_label` shows `"⚠ history capped at 10k lines"` instead of the
visible-cap warning (or as an additional line).

All slicing (`_all_plain[start:end]`) continues to work normally.

`_human_size` (used for B3/E2 cap notice text) lives in
`streaming_microcopy.py`. Add import to `tool_blocks.py`:
`from hermes_cli.tui.streaming_microcopy import _human_size` (check for
circular import — `streaming_microcopy.py` must not import from
`tool_blocks.py`; it currently doesn't).

_Touch:_ `tool_blocks.py §StreamingToolBlock.__init__/append_line`

---

**B6 — Scroll position preserved across collapse/expand**

_Problem:_ When collapsed and re-expanded, visible window resets to bottom.

_Fix:_ In `ToolPanel.watch_collapsed(collapsed: bool)` (which already exists
at line ~459), add:
- `if collapsed: self._saved_visible_start = getattr(self._block, "_visible_start", None)`
- `if not collapsed and self._saved_visible_start is not None:`
  `self._block.rerender_window(self._saved_visible_start, min(len(self._block._all_plain), self._saved_visible_start + self._block._visible_cap))`

`_saved_visible_start: int | None = None` added to `ToolPanel.__init__`.
`self._block` is the `StreamingToolBlock` held directly on `ToolPanel` (set
as `self._block = block` in `ToolPanel.__init__`). Do NOT use
`self._body_pane._body_widget` — that attribute does not exist; the live attr
on `BodyPane` is `_block` but `ToolPanel` already holds it directly. Guard
with `if hasattr(self._block, "_visible_start")` to skip plain `ToolBlock`.

_Touch:_ `tool_panel.py §ToolPanel.__init__/watch_collapsed`

---

## Phase C — Error Handling & State (4 items)

*(C4 removed — `action_expand_lines` and `action_collapse_lines` are fully
implemented in live code. No work needed.)*

**C1 — Timeout error kind for shell and code tools**

_Problem:_ Shell/code tools with exit 124 or SIGKILL/SIGTERM are parsed as
generic "exit" errors, missing semantic error_kind.

_Fix:_ In `shell_result_v4()` and `code_result_v4()`, after extracting exit
code:
- `if exit_code == 124 or "timed out" in raw.lower() or "timeout expired" in raw.lower():`
  `error_kind = "timeout"`
- `elif exit_code in (137, 143) or any(s in raw.lower() for s in ("killed", "sigkill", "sigterm")):`
  `error_kind = "signal"`

(Exit 137 = SIGKILL, 143 = SIGTERM. Use `raw.lower()` not `stderr.lower()` —
there is no local `stderr` variable in `shell_result_v4()` or `code_result_v4()`;
`raw` is the full output string and `stderr_tail` is the truncated tail.)

_Touch:_ `tool_result_parse.py §shell_result_v4/code_result_v4`

---

**C2 — Remediation hints extended to shell and code errors**

_Problem:_ Only MCP tools populate `chip.remediation`.

_Fix:_ In `shell_result_v4()`, after determining error_kind, set remediation
on the hero error chip:
```python
_SHELL_REMEDIATIONS = {
    "timeout": "increase timeout_sec parameter",
    "signal":  "process was killed — check memory or resource limits",
    "auth":    "check file permissions or run with sudo",
    "exit":    None,  # generic — no hint
}
# special-case exit-127 (command not found):
if exit_code == 127: remediation = "command not found — check PATH"
elif error_kind in _SHELL_REMEDIATIONS: remediation = _SHELL_REMEDIATIONS[error_kind]
```

In `code_result_v4()`:
```python
_CODE_REMEDIATIONS = {
    "timeout": "increase execution timeout in config",
    "signal":  "script was killed — check for infinite loops or memory use",
}
# detect import error:
if "ModuleNotFoundError" in raw or "ImportError" in raw:
    remediation = "install missing package via pip"
elif error_kind in _CODE_REMEDIATIONS:
    remediation = _CODE_REMEDIATIONS[error_kind]
```

_Touch:_ `tool_result_parse.py §shell_result_v4/code_result_v4`

---

**C3 — Diff stat shows "(partial)" when body is windowed**

_Problem:_ Diff +/- header chips may not match the currently visible body
window, misleading users about actual diff size.

_Fix:_ In `ToolHeader._render_v4()`, when building the diff stat segment,
check whether the parent block's output is windowed. Access via the
back-reference `self._panel._block`: `self._panel` is the `ToolPanel`
back-reference on `ToolHeader` (set at line ~445 in `tool_panel.py`).
Check `self._panel is not None and hasattr(self._panel._block, "_visible_count")`.
If windowed (`self._panel._block._visible_count < len(self._panel._block._all_plain)`),
append `" (partial)"` in dim style to the diff stat chip text.

_Touch:_ `tool_blocks.py §ToolHeader._render_v4` (diff stat section)

---

**C5 — Copy feedback includes format label**

_Problem:_ All copy actions flash `"✓ copied"` with no format indication.
Clipboard fallback to `/tmp` is silent.

_Fix:_ Extend `ToolPanel._flash_header(msg: str)` with a `tone: str = "success"`
param. Add `_flash_tone: str = "success"` attr to `ToolHeader.__init__`. In
`_flash_header()`, also set `self._block._header._flash_tone = tone`. In
`ToolHeader._render_v4()`, the flash segment currently uses hardcoded
`style="dim green"` — replace with:
`style = {"success": "dim green", "warning": "dim yellow", "error": "dim red"}.get(self._flash_tone, "dim green")`

In `FooterPane` copy actions, pass format labels:
- `_flash_header("copied text")` for `copy_body`
- `_flash_header("copied ANSI")` for `copy_ansi`
- `_flash_header("copied HTML")` for `copy_html`
- `_flash_header("copied invocation")` for `copy_invocation`
- `_flash_header("copied paths")` for `copy_paths`
- `_flash_header("copied URLs")` for `copy_urls`

Clipboard fallback: change the `/tmp` flash message from `"copied"` to
`"clipboard unavailable → /tmp/…"` with `tone="warning"`.

_Touch:_ `tool_panel.py §ToolPanel._flash_header/FooterPane.action_copy_*`,
`tool_blocks.py §ToolHeader.__init__/_render_v4` (add `_flash_tone: str = "success"`
attr in `__init__`; update flash style in `_render_v4()` to use it)

---

## Phase D — Navigation & Discoverability (5 items)

**D1 — Context menu hint without ToolHeader compose() change**

_Problem:_ Right-click context menu is undiscoverable. Tooltip is the only
hint and requires hover.

_Fix:_ `ToolHeader` uses `render()` (not `compose()`) and cannot have child
widgets. Do NOT add a `Button` child. Instead:

1. Add `"? menu"` to the hint row in `ToolPanel._build_hint_text()` (always
   shown when focused). This surfaces the right-click menu via keyboard hint.
2. Add `Binding("question_mark", "show_context_menu", show=False)` to
   `ToolPanel.BINDINGS`. `action_show_context_menu()` calls
   `self._block._header._show_context_menu_at_center()` — a new helper on
   `ToolHeader` that calls `self.app._show_context_menu_at(items, cx, cy)`
   using the header's `content_region` center.

This avoids any compose/render conflict and surfaces the menu via keyboard.

_Touch:_ `tool_blocks.py §ToolHeader` (add `_show_context_menu_at_center()`),
`tool_panel.py §ToolPanel.BINDINGS/action_show_context_menu/_build_hint_text`

---

**D2 — Tool block focus indicator more visible**

_Problem:_ Focused ToolPanel is hard to distinguish (subtle `$boost` border).

_Fix:_ Existing rule: `ToolPanel:focus { background: $accent 10%; }`. Change
to add opacity to the existing category `border-left` instead of overriding
it (to avoid clobbering category color coding). Replace the existing focus
rule with:
`ToolPanel:focus { background: $accent 10%; border-left: vkey $accent 60%; }`

The `60%` alpha is higher than the base `30%` on `ToolPanel.tool-panel--accent`
— making it more prominent when focused. This works additively, since
`:focus` has equal or higher specificity than `.class` for the same element.

_Touch:_ `hermes.tcss §ToolPanel:focus`

---

**D3 — Keyboard hint row is state-aware**

_Problem:_ Hint row shows same hints regardless of state.

_Fix:_ `_build_hint_text()` is on `ToolPanel` (not `FooterPane`). Extend it:
- Show `"r retry"` only when `self._result_summary and self._result_summary.is_error`
  (check the live attr name in `ToolPanel` — likely `self._result_summary_v4`)
- Show `"j/k scroll"` only when `not self.collapsed`
- Show `"x dismiss"` only when A5 is implemented and error banner is present:
  `bool(self.query(".error-banner"))` — this queries ToolPanel's subtree
- Show `"e stderr"` only when `self._result_summary_v4 and self._result_summary_v4.stderr_tail`
  (use the already-available attr directly — no new `_has_stderr_chips` needed)
- Show `"O open"` only when `self._block._header._path_clickable`

_Touch:_ `tool_panel.py §ToolPanel._build_hint_text`

---

**D4 — Artifact overflow toggle**

_Problem:_ "+N more" button has no collapse-back affordance.

_Fix:_ In `FooterPane._rebuild_artifact_buttons()`, when `_show_all_artifacts
is True`, add a `Button("↑ fewer", classes="--artifact-collapse")` at the
end of the artifact row. In `on_button_pressed`:
```python
if "--artifact-collapse" in event.button.classes:
    self._show_all_artifacts = False
    self._rebuild_chips()
```
The existing `--artifact-overflow` handler already sets `_show_all_artifacts = True`
and calls `_rebuild_chips()`. These two handlers are complementary.

Also: `_rebuild_artifact_buttons()` cleanup loop currently removes only
`.--artifact-chip` and `.--artifact-overflow` buttons. Add removal of
`.--artifact-collapse` buttons to the cleanup loop so the toggle button
doesn't persist when `_show_all_artifacts` flips back to `False`.

_Touch:_ `tool_panel.py §FooterPane._rebuild_artifact_buttons/on_button_pressed`

---

**D5 — `/tools` overlay filter and sort**

_Problem:_ No text prefix filtering or sort control in the tools timeline.

_Fix:_ The filter input already exists. Extend `_apply_filter()` in
`ToolsScreen`:

1. After the existing substring filter, check for prefixes:
   - `"file:"`, `"shell:"`, `"mcp:"`, `"code:"`, `"web:"`, `"search:"`,
     `"agent:"` → filter by `entry.get("category", "").lower()` matching the
     prefix (entries are `dict` objects — use `entry.get(...)`, not attr access)
   - `"error:"` → filter to calls where `entry.get("is_error")` is truthy
   This supplements (AND-combines) the existing substring filter.

2. Add `_sort_mode: int = 0` to `ToolsScreen.__init__`. Add
   `Binding("s", "cycle_sort", show=True, description="Sort")` to
   `ToolsScreen.BINDINGS`. `action_cycle_sort()` increments `_sort_mode % 3`
   and calls `_apply_filter()`.

   In `_apply_filter()`, after filtering, sort `self._filtered`:
   - mode 0: chronological (default — no sort, preserve insertion order)
   - mode 1: by `elapsed_s` descending (slowest first)
   - mode 2: by `category` ascending (alphabetical grouping)

   Update the overlay title/header to show current sort: `"Tools [sorted by duration]"`.

_Touch:_ `tools_overlay.py §ToolsScreen.__init__/_apply_filter/action_cycle_sort/BINDINGS`

---

## Phase E — Accessibility & Polish (5 items)

**E1 — Color-blind safe icon fallback**

_Problem:_ Green/red icon change is the only completion signal — color-blind
users can't distinguish success from error.

_Fix:_ `_accessible_mode()` already checks `HERMES_ACCESSIBLE` and color
system. Add `HERMES_COLORBLIND=1` env var check (distinct from `NO_COLOR` —
`NO_COLOR` may already map to limited color_system via Textual; `HERMES_COLORBLIND`
is for users with color blindness who still want colors, just not color-only
signals). In `_render_v4()`, when `_accessible_mode()`, append a text suffix
after the icon: ` [>]` (running), ` [✓]` (done), ` [!]` (error). This is in
addition to color, not replacing it.

_Touch:_ `tool_blocks.py §ToolHeader._accessible_mode/_render_v4`

---

**E2 — Line byte cap is disclosed in UI**

_Problem:_ Lines >2KB are truncated silently.

_Fix:_ Add `_truncated_line_count: int = 0` to `StreamingToolBlock.__init__`.
When `append_line()` truncates a line, increment `_truncated_line_count`.
In `_refresh_omission_bars()`, when `_truncated_line_count > 0`, update
`_cap_label` (from B3, same widget) with an additional message:
`f"⚠ {_truncated_line_count} lines truncated ({_human_size(_line_byte_cap)} cap)"`
or combine with B3's cap message using `"\n"` separator if both apply.
(If B3 `_cap_label` is already showing a cap message, append ` · N truncated`.)

_Touch:_ `tool_blocks.py §StreamingToolBlock.__init__/append_line/_refresh_omission_bars`

---

**E3 — Linkified text bold cue**

_Problem:_ Underline alone may not be visible in ANSI-heavy output.

_Fix:_ Apply `bold=True` alongside `underline=True` in `_linkify_text()` for
both URL and file-path segments. This provides a dual visual cue. Do NOT insert
prefix characters (e.g. `📄`) — inserting chars into an offset-based span
system would corrupt all subsequent span offsets.

_Touch:_ `tool_blocks.py §_linkify_text` (lines ~52–87, both URL and path branches)

---

**E4 — Duration formatter extended to minutes/hours**

_Problem:_ `_format_duration_v4` only handles ms and seconds. Long-running
tools (>60s) show e.g. `"324s"` instead of `"5m24s"`.

_Fix:_ The live function is `_format_duration_v4(elapsed_ms: float)` —
parameter is **milliseconds**, not seconds. Extend it:
```
elapsed_ms < 50      → return ""           (too short to show)
elapsed_ms < 5000    → f"{int(elapsed_ms)}ms"            (e.g. "342ms")
elapsed_ms < 60000   → f"{elapsed_ms/1000:.1f}s"         (e.g. "4.2s")
elapsed_ms < 600000  → f"{int(elapsed_ms/1000)}s"        (e.g. "12s", "324s")
elapsed_ms < 3600000 → f"{int(elapsed_ms/60000)}m{int((elapsed_ms%60000)/1000)}s"   (e.g. "5m24s")
else                 → f"{int(elapsed_ms/3600000)}h{int((elapsed_ms%3600000)/60000)}m"  (e.g. "1h2m")
```

The boundary at 60000ms (60s) switches from seconds to `"Nm Ns"` format.

_Touch:_ `tool_blocks.py §_format_duration_v4`

---

**E5 — ExecuteCodeBlock header shows line count**

_Problem:_ ECB header shows first line only, giving no indication of code
complexity.

_Fix:_ Add `_code_line_count: int = 0` to `ExecuteCodeBlock.__init__`.
In `complete()`, compute line count from the already-available list:
`self._code_line_count = len(self._code_lines)` (live attr: `self._code_lines:
list[str]` populated by `_emit_code_line()`). If `_code_line_count > 1` and
`self._label` is set, append `f" (+{_code_line_count - 1} lines)"` in dim
style to the header chip.

_Touch:_ `execute_code_block.py §ExecuteCodeBlock.__init__/complete`

---

## Test targets

| Phase | New tests | File |
|-------|-----------|------|
| A (8 items) | ~20 | tests/tui/test_tool_ux_pass5_a.py |
| B (6 items) | ~15 | tests/tui/test_tool_ux_pass5_b.py |
| C (4 items) | ~12 | tests/tui/test_tool_ux_pass5_c.py |
| D (5 items) | ~12 | tests/tui/test_tool_ux_pass5_d.py |
| E (5 items) | ~10 | tests/tui/test_tool_ux_pass5_e.py |
| **Total** | **~69 tests** | |

---

## Files that change

- `hermes_cli/tui/tool_blocks.py` — A1/A2/A3/A4/A7/A8/B1/B2/B3/B5/C3/C5/D1/E1/E2/E3/E4
- `hermes_cli/tui/tool_panel.py` — A1/A5/A7/B6/C5/D1/D3/D4
- `hermes_cli/tui/tool_result_parse.py` — C1/C2
- `hermes_cli/tui/tools_overlay.py` — D5
- `hermes_cli/tui/write_file_block.py` — B4
- `hermes_cli/tui/execute_code_block.py` — E5
- `hermes_cli/tui/hermes.tcss` — A2/A5/A6/B3/D2
- `hermes_cli/tui/app.py` — A6
- `cli.py` — B4
